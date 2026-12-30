"""Isolated diagnostics tests: memory checkpoints, fake persistence and no providers/Log4j."""
import copy
import json
import os
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

from langgraph.types import Command
from pydantic import BaseModel, ValidationError

from backend import agentlog, db, diagnostics, pipeline


PRIVATE = "synthetic confidential patient narrative"
SECRET = "synthetic-credential-do-not-disclose"
RUN = "a" * 32
ATTEMPT = "b" * 32


def captured(exc):
    try:
        raise exc
    except Exception as caught:
        return diagnostics.capture(caught, {"run_id":RUN, "attempts":[{"id":ATTEMPT}]}, "agent01")


class DiagnosticSchema(unittest.TestCase):
    def assert_private(self, value):
        rendered = json.dumps(value)
        for marker in (PRIVATE, SECRET, str(db.ROOT), "password=", "__cause__", "locals", "source_code"):
            self.assertFalse(marker in rendered)

    def test_key_error_zero_has_actionable_metadata(self):
        detail = captured(KeyError(0))
        self.assertEqual(detail["missing_key"], 0)
        self.assertEqual(detail["exception_class"], "KeyError")
        self.assertEqual(detail["run"], RUN)
        self.assertEqual(detail["attempt"], ATTEMPT)
        self.assertEqual(detail["agent"], "agent01")
        self.assertEqual(detail["source"]["file"], "tests/test_diagnostics.py")
        self.assertGreater(detail["source"]["line"], 0)
        self.assertRegex(detail["correlation"], r"^[a-f0-9]{32}$")
        self.assertTrue(detail["timestamp"].endswith("+00:00"))
        self.assertIn("data shape", detail["suggested_recovery"])
        self.assertIn("Missing key: 0", diagnostics.summary(detail))
        self.assert_private(detail)

    def test_unknown_text_keys_args_and_chains_never_escape(self):
        class Unprintable(Exception):
            def __str__(self):
                raise AssertionError("Exception text must not be formatted")
        for exc in (KeyError(PRIVATE), KeyError(SECRET), RuntimeError(PRIVATE, SECRET),
                    db.Problem(PRIVATE + " password=" + SECRET),
                    Unprintable(PRIVATE), AttributeError(PRIVATE, name=SECRET)):
            with self.subTest(kind=type(exc).__name__):
                exc.__cause__ = RuntimeError(SECRET)
                detail = captured(exc)
                self.assertIsNone(detail["missing_key"])
                self.assertIsNone(detail["missing_field"])
                self.assert_private([detail, diagnostics.summary(detail)])
                for frame in detail["stack"]:
                    self.assertEqual(set(frame), {"file", "line"})

    def test_only_known_fields_and_classes_are_preserved(self):
        self.assertEqual(captured(KeyError("input"))["missing_key"], "input")
        self.assertEqual(captured(AttributeError(PRIVATE, name="usage"))["missing_field"], "usage")
        self.assertEqual(captured(type(SECRET, (Exception,), {})(PRIVATE))["exception_class"], "Exception")
        self.assertIsNone(captured(KeyError(12345678901))["missing_key"])

    def test_validation_error_input_and_message_are_not_captured(self):
        class Payload(BaseModel):
            count: int
        try:
            Payload(count=PRIVATE + SECRET)
        except ValidationError as exc:
            detail = captured(exc)
        self.assertEqual(detail["code"], "invalid_data")
        self.assert_private(detail)

    def test_external_traceback_paths_are_not_exposed(self):
        try:
            exec(compile("raise RuntimeError()", "C:\\" + SECRET + "\\private.py", "exec"), {})
        except Exception as exc:
            detail = captured(exc)
        self.assertEqual(detail["stack"][-1]["file"], "<external>")
        self.assert_private(detail)

    def test_problem_catalog_and_unknown_text(self):
        self.assertEqual(captured(db.Problem("Approve current automation revision first"))["code"], "approval")
        self.assertEqual(captured(db.Problem("No matching tests or invalid selection"))["code"], "selection")
        self.assertEqual(captured(db.Problem(PRIVATE))["code"], "precondition")

    def test_provider_recovery_retains_usage_reconciliation_guidance(self):
        detail = captured(db.Problem("Provider omitted usage. Reconcile provider usage before retrying."))
        self.assertEqual(detail["code"], "provider_usage")
        self.assertIn("Reconcile", detail["suggested_recovery"])
        detail = captured(db.Problem("Provider returned invalid structured output. Usage was recorded; review the schema and retry deliberately."))
        self.assertEqual(detail["code"], "provider_output")
        self.assertIn("Usage was recorded", detail["suggested_recovery"])

    def test_malformed_or_forged_diagnostics_are_rebuilt_safely(self):
        for raw in (None, {"stack":None}, {"stack":[{"file":"backend/private_narrative.py", "line":SECRET}],
                                         "run":SECRET, "attempt":PRIVATE, "correlation":SECRET,
                                         "exception_class":PRIVATE, "missing_key":PRIVATE}):
            detail = diagnostics.sanitize(raw)
            self.assert_private(detail)
            self.assertIsNone(detail["run"])
            self.assertIsNone(detail["attempt"])
            self.assertNotIn("private_narrative", json.dumps(detail))

    def test_log_boundary_rebuilds_catalog_and_preserves_pipe_routing(self):
        detail = captured(KeyError(0))
        detail.update(message=PRIVATE, suggested_recovery=SECRET, unexpected=PRIVATE)
        run = {"run_id":RUN, "attempts":[]}
        with patch.object(agentlog, "emit", return_value=True) as emit:
            agentlog.record(run, "agent01", "failed", diagnostic=detail)
        line, directory = emit.call_args.args
        prefix, payload = line.split(" ", 1)
        event = json.loads(payload)
        self.assertEqual(prefix, "agent01")
        self.assertEqual(directory, db.AGENT_LOGS)
        self.assertEqual(event["level"], "ERROR")
        self.assertEqual(event["correlation"], detail["correlation"])
        self.assertEqual(event["diagnostic"]["missing_key"], 0)
        self.assertEqual(len(run["agent_logs"]), 1)
        self.assert_private(event)


class PipelineDiagnostics(unittest.TestCase):
    assert_private = DiagnosticSchema.assert_private

    def setUp(self):
        self.run = dict(run_id=RUN, status="running", inputs={}, attempts=[],
                        agents={f"agent0{i}":dict(status="idle", durationMs=0) for i in range(1,7)},
                        approvals={"documents":{"status":"pending"}, "automation":{"status":"pending"}},
                        story={"revision":0}, documents={"revision":0}, automation={"revision":0})
        self.events = []
        self.lines = []
        self.enterContext(patch.object(db, "connection", side_effect=AssertionError("Host database must not be accessed")))
        self.enterContext(patch.object(pipeline, "read", side_effect=lambda rid: copy.deepcopy(self.run)))
        self.persist = self.enterContext(patch.object(pipeline, "save", side_effect=self.save))
        self.enterContext(patch.object(agentlog, "emit", side_effect=lambda line, directory: self.lines.append(line) or True))
        self.enterContext(patch.object(Path, "write_text", side_effect=AssertionError("No artifact writes permitted")))
        factory = pipeline.SanitizedSqliteSaver.from_conn_string
        self.enterContext(patch.object(pipeline.SanitizedSqliteSaver, "from_conn_string", side_effect=lambda path: factory(":memory:")))
        self.enterContext(patch.dict(os.environ, LANGCHAIN_TRACING_V2="false", LANGSMITH_TRACING="false"))
        self.perform = self.enterContext(patch.object(pipeline, "perform"))
        self.addCleanup(pipeline.stops.pop, RUN, None)
        self.addCleanup(pipeline.pauses.pop, RUN, None)
        self.addCleanup(pipeline.locks.pop, RUN, None)

    def save(self, run, kind, payload=None):
        self.run = copy.deepcopy(run)
        self.events.append((kind, copy.deepcopy(payload)))

    def invoke(self, stage=1, initial=None, cancelled=False):
        pipeline.stops[RUN] = threading.Event()
        if cancelled:
            pipeline.stops[RUN].set()
        pipeline.pauses[RUN] = threading.Event()
        pipeline.locks[RUN] = threading.Lock()
        pipeline.locks[RUN].acquire()
        state = dict(run_id=RUN, stage=stage, single=True, scope={}) if initial is None else initial
        result = pipeline.worker(RUN, state, "c" * 32)
        self.assertFalse(pipeline.locks[RUN].locked())
        self.assertNotIn(RUN, pipeline.stops)
        self.assertNotIn(RUN, pipeline.pauses)
        return result

    def failures(self):
        return [json.loads(line.split(" ",1)[1]) for line in self.lines
                if json.loads(line.split(" ",1)[1])["level"] == "ERROR"]

    def test_node_failure_shared_once_across_incident_event_and_agent_log(self):
        self.perform.side_effect = KeyError(0)
        self.run["attempts"] = [{"id":ATTEMPT}]
        detail = self.invoke()
        self.assertEqual(self.run["status"], "failed")
        self.assertEqual(self.run["agents"]["agent01"]["status"], "failed")
        self.assertNotIn("startedAt", self.run["agents"]["agent01"])
        self.assertEqual(self.run["error_details"], detail)
        self.assertEqual(len(self.run["incidents"]), 1)
        self.assertEqual(self.run["incidents"][0]["diagnostic"], detail)
        self.assertEqual(len(self.failures()), 1)
        self.assertEqual(self.failures()[0]["diagnostic"], detail)
        self.assertEqual(self.events[-1][0], "run.failed")
        self.assertEqual(self.events[-1][1]["diagnostic"], detail)
        self.assertEqual(detail["attempt"], ATTEMPT)
        self.assertEqual(self.run["approvals"]["documents"]["status"], "outdated")

    def test_every_agent_failure_has_exactly_one_error_log(self):
        for stage in range(1, 7):
            with self.subTest(stage=stage):
                self.events.clear()
                self.lines.clear()
                self.run["incidents"] = []
                for index in range(1, 7):
                    self.run["agents"][f"agent0{index}"]["status"] = "completed" if index < stage else "idle"
                for kind in ("documents", "automation"):
                    obj = self.run[kind] = dict(revision=1, body={})
                    obj["hash"] = db.digest([1, {}, self.run["inputs"]])
                    self.run["approvals"][kind] = dict(status="approved", revision=1, hash=obj["hash"])
                self.perform.side_effect = RuntimeError(PRIVATE + SECRET)
                detail = self.invoke(stage=stage)
                self.assertEqual(detail["agent"], f"agent0{stage}")
                self.assertEqual(len(self.failures()), 1)
                self.assertEqual(len(self.run["incidents"]), 1)
                self.assert_private([self.run, self.events, self.lines])

    def test_private_exceptions_are_safe_in_all_persisted_outputs(self):
        for exc in (RuntimeError(PRIVATE + SECRET), db.Problem(PRIVATE + SECRET), KeyError(SECRET)):
            with self.subTest(kind=type(exc).__name__):
                self.perform.side_effect = exc
                self.invoke()
                self.assert_private([self.run, self.events, self.lines])

    def test_pre_node_failure_is_agent_attributed_without_bypassing_approvals(self):
        detail = self.invoke(stage=2)
        self.assertEqual(detail["agent"], "agent02")
        self.assertEqual(detail["code"], "precondition")
        self.perform.assert_not_called()
        self.assertEqual(len(self.failures()), 1)
        self.assertEqual(self.run["approvals"]["documents"]["status"], "pending")

    def test_missing_resume_checkpoint_is_actionable(self):
        detail = self.invoke(initial=Command(resume=True))
        self.assertEqual(detail["code"], "graph_state")
        self.assertIn("explicitly", detail["suggested_recovery"])
        self.assertEqual(len(self.failures()), 1)
        self.perform.assert_not_called()

    def test_invalid_initial_state_is_actionable(self):
        detail = self.invoke(initial={"run_id":RUN})
        self.assertEqual(detail["code"], "graph_state")
        self.assertEqual(self.run["status"], "failed")
        self.perform.assert_not_called()

    def test_worker_setup_failure_is_safe_and_unlocks(self):
        with patch.object(pipeline, "graph", side_effect=RuntimeError(PRIVATE + SECRET)):
            detail = self.invoke()
        self.assertEqual(detail["agent"], "pipeline")
        self.assertEqual(self.run["status"], "failed")
        self.assertEqual(len(self.failures()), 1)
        self.assert_private([self.run, self.events, self.lines])

    def test_read_unavailable_does_not_overwrite_run_or_escape(self):
        with patch.object(pipeline, "read", side_effect=OSError(PRIVATE + SECRET)):
            detail = self.invoke()
        self.assertEqual(detail["code"], "storage")
        self.assertEqual(len(self.failures()), 1)
        self.persist.assert_not_called()
        self.assert_private(self.lines)

    def test_failure_persistence_unavailable_still_logs_and_unlocks(self):
        self.perform.side_effect = KeyError(0)
        with patch.object(pipeline, "save", side_effect=OSError(PRIVATE + SECRET)):
            detail = self.invoke()
        self.assertEqual(detail["code"], "storage")
        self.assertEqual(len(self.failures()), 1)
        self.assert_private(self.lines)

    def test_checkpoint_error_channel_does_not_persist_exception_payload(self):
        self.perform.side_effect = RuntimeError(PRIVATE + SECRET)
        with pipeline.SanitizedSqliteSaver.from_conn_string(":memory:") as saver:
            flow = pipeline.graph(saver, threading.Event(), threading.Event())
            config = {"configurable":{"thread_id":"d" * 32}}
            with self.assertRaises(RuntimeError):
                flow.invoke(dict(run_id=RUN, stage=1, single=True, scope={}), config)
            writes = saver.conn.execute("SELECT channel,value FROM writes").fetchall()
            self.assertTrue(any(channel == "__error__" for channel, _ in writes))
            for _, value in writes:
                for marker in (PRIVATE, SECRET):
                    self.assertFalse(marker.encode() in value)

    def test_missing_worker_controls_still_release_the_lock(self):
        pipeline.locks[RUN] = threading.Lock()
        pipeline.locks[RUN].acquire()
        detail = pipeline.worker(RUN, {}, "c" * 32)
        self.assertEqual(detail["exception_class"], "KeyError")
        self.assertEqual(detail["agent"], "pipeline")
        self.assertFalse(pipeline.locks[RUN].locked())
        self.assertEqual(len(self.failures()), 1)

    def test_logging_failure_does_not_prevent_incident_persistence(self):
        self.perform.side_effect = KeyError(0)
        with patch.object(agentlog, "emit", return_value=False):
            self.invoke()
        self.assertEqual(len(self.run["incidents"]), 1)
        errors = [json.loads(line) for line in self.run["agent_logs"] if json.loads(line)["level"] == "ERROR"]
        self.assertEqual(len(errors), 1)
        self.assertIn("Log4j unavailable", self.run["logging_error"])

    def test_cancellation_has_no_failure_incident_or_error_log(self):
        self.invoke(cancelled=True)
        self.assertEqual(self.run["status"], "cancelled")
        self.assertEqual(self.run["error_details"]["code"], "cancelled")
        self.assertNotIn("incidents", self.run)
        self.assertEqual(self.failures(), [])
        self.perform.assert_not_called()

    def test_gate_wait_preserves_human_approval(self):
        self.run["agents"]["agent01"]["status"] = "completed"
        self.run["agents"]["agent02"]["status"] = "completed"
        self.invoke(stage=3)
        self.assertEqual(self.run["status"], "awaiting_approval")
        self.assertEqual(self.run["approvals"]["documents"]["status"], "pending")
        self.assertNotIn("error", self.run)
        self.assertEqual(self.failures(), [])
        self.perform.assert_not_called()

    def test_resume_without_current_approval_does_not_execute(self):
        self.run["agents"]["agent01"]["status"] = "completed"
        self.run["agents"]["agent02"]["status"] = "completed"
        with pipeline.SanitizedSqliteSaver.from_conn_string(":memory:") as saver:
            flow = pipeline.graph(saver, threading.Event(), threading.Event())
            config = {"configurable":{"thread_id":"e" * 32}}
            result = flow.invoke(dict(run_id=RUN, stage=3, single=True, scope={}), config)
            self.assertTrue(result["__interrupt__"])
            with self.assertRaises(db.Problem):
                flow.invoke(Command(resume=True), config)
        self.perform.assert_not_called()
        self.assertEqual(self.run["approvals"]["documents"]["status"], "pending")

    def test_success_preserves_completion_and_has_no_diagnostic(self):
        self.invoke()
        self.assertEqual(self.run["status"], "ready")
        self.assertEqual(self.run["agents"]["agent01"]["status"], "completed")
        self.assertNotIn("error_details", self.run)
        self.assertEqual(self.failures(), [])

    def test_retry_clears_active_diagnostic_but_preserves_history(self):
        self.perform.side_effect = KeyError(0)
        self.invoke()
        with patch.object(pipeline.threading, "Thread") as thread:
            pipeline.start(self.run, stage=1)
        self.assertNotIn("error", self.run)
        self.assertNotIn("error_details", self.run)
        self.assertEqual(len(self.run["incidents"]), 1)
        thread.return_value.start.assert_called_once()


if __name__ == "__main__":
    unittest.main()
