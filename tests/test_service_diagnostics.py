"""Supporting-service diagnostics never echo provider payloads or mutate runs."""
import json
import unittest
from unittest.mock import patch

import test_live as fixtures
from backend import agentlog, db, records


class ServiceDiagnostics(unittest.TestCase):
    setUp = fixtures.Live.setUp
    call = fixtures.Live.call

    def test_unexpected_service_failure_has_safe_correlation_and_source(self):
        before = db.read(self.r["run_id"])
        with patch.object(records, "search", side_effect=RuntimeError("private-provider-payload")), \
                patch.object(agentlog, "emit", return_value=True) as emit:
            response = self.c.post("/api/records", json={"kind":"Runs"}, headers=self.headers)
        self.assertEqual(response.status_code, 500)
        detail = response.json["diagnostic"]
        self.assertEqual(detail["exception_class"], "RuntimeError")
        for name in ("correlation", "timestamp", "source", "stack", "suggested_recovery"):
            self.assertTrue(detail[name])
        self.assertIn(detail["correlation"], response.json["message"])
        self.assertNotIn("private-provider-payload", json.dumps(response.json))
        self.assertNotIn("private-provider-payload", emit.call_args.args[0])
        self.assertEqual(db.read(self.r["run_id"]), before)

    def test_upstream_invalidation_clears_current_diagnostic_but_preserves_history(self):
        self.r.update(error="Previous failure", error_details={"code": "previous"},
                      incidents=[{"error": "Previous failure"}])
        db.invalidate(self.r, 1)
        self.assertNotIn("error", self.r)
        self.assertNotIn("error_details", self.r)
        self.assertEqual(len(self.r["incidents"]), 1)
