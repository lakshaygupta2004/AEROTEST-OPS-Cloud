"""Outlook contract tests; no filesystem credentials, database or network calls."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import time
import unittest
import zipfile
from unittest.mock import MagicMock, patch

with patch("dotenv.load_dotenv", return_value=False):
    from backend import db, integrations, report_evidence


class OutlookEvidence(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"OUTLOOK_MCP_URL":"https://mcp.invalid/fixture",
                              "OUTLOOK_REPORT_TO":"qa@example.invalid"}, clear=True))
        self.saved = self.enterContext(patch.object(integrations, "save"))
        self.enterContext(patch.object(db, "connection", side_effect=AssertionError("Unexpected DB access")))
        self.post = self.enterContext(patch.object(integrations.requests, "post", side_effect=self.rpc))
        self.run = dict(run_id="a"*32, defects=[], agents={}, attempts=[dict(id="b"*32,
                        reports={"log":"execution.log", "extent":"extent.html", "allure":"allure/index.html"},
                        results={"Positive":{"status":"passed"}}, metrics={"counts":{"passed":1}},
                        validation={"at":time.time(), "status":"Partial"})])
        self.files = {name: name.encode() for name in integrations._EXTENT_MEMBERS}
        self.files.update({"extent.html": b"<html>Positive: passed</html>", "execution.log":b"private detail",
                           "private.txt":b"private detail", "config.json":b"private detail"})
        root = Path.cwd() / (".outlook-fixture-" + db.uid())
        root.mkdir()
        self.addCleanup(shutil.rmtree, root)
        self.enterContext(patch.object(db, "FILES", root))
        a = self.run["attempts"][0]
        self.folder = root / self.run["run_id"] / a["id"]
        self.files.update({"outcomes.tsv":b"Positive\tPASS", "allure/index.html":b"fixture",
                           "allure-results/private-result.json":b"private detail"})
        for name, data in self.files.items():
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        a["validation"]["checks"] = {k:"match" for k in ("Execution log", "Allure results", "ExtentReports results", "Metrics")}
        def event(agent, status):
            return json.dumps(dict(run=self.run["run_id"], attempt=a["id"], correlation=db.uid(), agent=agent, event=status))

        lines = self.run["agent_logs"] = [event("agent05", "started")]
        report_evidence.stage_members(self.run, a, self.folder)
        lines.extend((event("agent05", "completed"), event("agent06", "started"), event("agent06", "completed")))
        report_evidence.seal(self.run, a, self.folder, lines)
        a['checksums'] = {k: report_evidence.checksum(self.folder / path) for k, path in a['reports'].items()}
        a['manifest'] = db.digest({k:a.get(k) for k in ('id', 'hash', 'config', 'results', 'datasets', 'bindings',
                                                        'evidence_hashes', 'checksums')})
        a['validation']['checks'].update({k:'match' for k in ('Finalized evidence', 'Attempt manifest',
                                                             'extent integrity', 'allure integrity', 'log integrity')})
        a['validation']['checks']['SQLite'] = 'not configured'
        self.action("probe")
        self.post.reset_mock()

    def rpc(self, url, **options):
        self.assertEqual(url, "https://mcp.invalid/fixture")
        msg = options["json"]
        result = {"protocolVersion":"2025-06-18", "tools":[dict(name=name,inputSchema={"type":"object"})
                  for name in ("send_mail", "create_draft", "schedule_mail")],
                  "structuredContent":{"sent":True, "drafted":True, "scheduled":True}}
        response = MagicMock(status_code=200, headers={})
        response.__enter__.return_value = response
        response.json.return_value = {"id":msg.get("id"), "result":result}
        return response

    def action(self, op, **data):
        integrations.connect(self.run, op, data)

    def preview(self, attachment="extent"):
        self.action("preview", kind="Report", attachment=attachment, action='mail')
        return self.run["mail_preview"]

    def approve(self, preview, **extra):
        self.action("mail", **dict({"kind":"Report", "id":preview["id"], "confirmed":True}, **extra))

    def outgoing(self, preview):
        self.post.assert_not_called()
        self.approve(preview)
        message = self.post.call_args.kwargs["json"]["params"]["arguments"]
        attachment, = message["attachments"]
        data = base64.b64decode(attachment["contentBytes"], validate=True)
        self.assertEqual(attachment["name"], preview["attachment"]["name"])
        self.assertEqual(len(data), preview["attachment"]["size"])
        self.assertEqual(hashlib.sha256(data).hexdigest(), preview["attachment"]["sha256"])
        self.assertNotIn("contentBytes", json.dumps(self.run))
        return data

    def test_only_reviewed_native_files_sent(self):
        preview = self.preview()
        self.assertEqual(preview["attachment"]["attempt"], "b"*32)
        self.assertEqual(preview["attachment"]["name"], "extent-" + "b"*32 + ".zip")
        self.assertNotIn("qa@example.invalid", json.dumps(preview))
        with zipfile.ZipFile(io.BytesIO(self.outgoing(preview))) as archive:
            self.assertEqual(archive.namelist(), list(integrations._EXTENT_MEMBERS))
            for name in archive.namelist():
                self.assertEqual(archive.read(name), self.files[name])
        self.post.reset_mock()
        with self.assertRaises(db.Problem):
            self.approve(preview)
        self.post.assert_not_called()

    def test_validation_json_compatible_and_only_scoped_fields(self):
        preview = self.preview(True)
        self.assertEqual(preview["attachment"]["name"], "validation.json")
        content = json.loads(self.outgoing(preview))
        a = self.run["attempts"][0]
        self.assertEqual(content, preview['validationPreview'])
        self.assertEqual(content, dict(run=self.run['run_id'], attempt=a['id'], seal=a['evidence_seal'],
                                      validatedAt=a['validation']['at'], snapshot=db.digest(a['validation']),
                                      manifest=a['manifest'], scope='Sealed local evidence; external checks as recorded',
                                      validation=a['validation'], checksums=a['checksums']))

    def test_expiry_changed_recipient_and_attempt_do_not_write(self):
        preview = self.preview()
        preview["at"] -= 901
        with self.assertRaises(db.Problem):
            self.approve(preview)
        preview = self.preview()
        for changed in ({"OUTLOOK_REPORT_TO":"other@example.invalid"}, {"OUTLOOK_MCP_URL":"https://other.invalid"}):
            with patch.dict(os.environ, changed), self.assertRaises(db.Problem):
                self.approve(preview)
        self.run["attempts"].append(dict(self.run["attempts"][-1], id="e"*32))
        with self.assertRaises(db.Problem):
            self.approve(preview)
        self.saved.assert_not_called()
        self.post.assert_not_called()

    def test_changed_bytes_or_checksums_require_new_preview(self):
        preview = self.preview()
        (self.folder / "spark/logo.png").write_bytes(b"different bytes")
        with self.assertRaises(db.Problem):
            self.approve(preview)
        (self.folder / 'spark/logo.png').write_bytes(self.files['spark/logo.png'])
        preview = self.preview("validation")
        self.run["attempts"][0]["checksums"]["extent"] = "f"*64
        with self.assertRaises(db.Problem):
            self.approve(preview)
        self.saved.assert_not_called()
        self.post.assert_not_called()

    def test_each_attachment_requires_current_files_before_and_after_review(self):
        path = self.folder / 'outcomes.tsv'
        for kind in ('validation', 'extent'):
            with self.subTest(kind=kind):
                preview = self.preview(kind)
                path.write_bytes(b'replacement fixture revision')
                with self.assertRaises(db.Problem) as send:
                    self.approve(preview)
                with self.assertRaises(db.Problem) as review:
                    self.preview(kind)
                self.assertEqual((send.exception.status, review.exception.status), (409, 409))
                path.write_bytes(self.files['outcomes.tsv'])
        self.saved.assert_not_called()
        self.post.assert_not_called()

    def test_changed_manifest_inputs_and_replaced_validation_snapshot(self):
        a = self.run['attempts'][0]
        for kind in ('validation', 'extent'):
            with self.subTest(kind=kind):
                preview = self.preview(kind)
                with patch.dict(a, config={'selection':'changed'}):
                    with self.assertRaisesRegex(db.Problem, 'stale'):
                        self.approve(preview)
                    with self.assertRaisesRegex(db.Problem, 'stale'):
                        self.preview(kind)
                with patch.dict(a['validation'], at=a['validation']['at'] - 1):
                    with self.assertRaisesRegex(db.Problem, 'changed'):
                        self.approve(preview)
        self.saved.assert_not_called()
        self.post.assert_not_called()

    def test_queue_is_future_summary_only_and_single_use(self):
        args = dict(kind='Summary', action='queue', sendAt='2099-01-01T09:00:00Z')
        for change in ({'sendAt':''}, {'action':'draft'}, {'kind':'Report'}):
            with self.subTest(change=change), self.assertRaises(db.Problem):
                self.action('preview', **dict(args, **change))
        self.action('preview', **args)
        p = self.run['mail_preview']
        confirm = dict(id=p['id'], kind='Summary', confirmed=True)
        with self.assertRaises(db.Problem):
            self.action('mail', **confirm)
        self.post.assert_not_called()
        self.action('queue', **confirm)
        call = self.post.call_args.kwargs['json']['params']
        self.assertEqual((call['name'], call['arguments']['sendAt']), ('schedule_mail', args['sendAt']))
        self.assertEqual(self.run['mail_history'][-1]['status'], 'scheduled')
        self.post.reset_mock()
        with self.assertRaises(db.Problem):
            self.action('queue', **confirm)
        self.post.assert_not_called()

    def test_http_operation_revision_expiry_and_scoped_delivery(self):
        from copy import deepcopy
        from flask import Flask
        from backend import api, features

        # Exercise real HTTP guards, dispatch and locking with an in-memory run store.
        state = deepcopy(self.run)
        def persist(run, *args):
            state.update(deepcopy(run))
            if 'mail_preview' not in run:
                state.pop('mail_preview', None)
        self.enterContext(patch.object(api, 'initialize'))
        self.enterContext(patch.object(api, 'read', side_effect=lambda rid: deepcopy(state)))
        self.enterContext(patch.object(api, 'save', side_effect=persist))
        self.enterContext(patch.object(features, 'record'))
        self.saved.side_effect = persist
        app = Flask(__name__)
        api.install(app)
        client = app.test_client()
        csrf = client.get('/api/session').get_json()['csrf']
        def call(op, status, **data):
            response = client.post(f"/api/runs/{state['run_id']}/tools/{op}", json=data, headers={'X-CSRF-Token':csrf})
            self.assertEqual(response.status_code, status, response.get_json().get('message'))
            return response.get_json()

        request = dict(kind='Report', attachment='validation')
        call('preview', 400, **request)
        draft = call('preview', 200, **request, action='draft')['mail_preview']
        confirm = dict(kind='Report', confirmed=True, id=draft['id'])
        call('mail', 409, **confirm)
        with patch.dict(state, documents={'revision':1}):
            call('draft', 409, **confirm)
        with patch.object(integrations.time, 'time', return_value=draft['at'] + 900):
            call('draft', 409, **confirm)
        self.post.assert_not_called()
        self.assertEqual(call('draft', 200, **confirm)['mail_history'][-1]['status'], 'drafted')
        self.assertEqual(self.post.call_args.kwargs['json']['params']['name'], 'create_draft')
        self.post.reset_mock()
        call('draft', 409, **confirm)
        fresh = call('preview', 200, **request, action='mail')['mail_preview']
        (self.folder / 'outcomes.tsv').unlink()
        call('mail', 409, **dict(confirm, id=fresh['id']))
        call('preview', 409, **request, action='mail')
        self.post.assert_not_called()

    def test_no_confirmation_no_probe_or_overrides_never_write(self):
        preview = self.preview()
        for extra in ({"confirmed":False}, {"id":"obsolete"}, {"attachment":"extent"}, {"to":"other@example.invalid"}):
            with self.assertRaises(db.Problem):
                self.approve(preview, **extra)
        self.run.pop("outlook_capabilities")
        with self.assertRaises(db.Problem):
            self.approve(preview)
        self.saved.assert_not_called()
        self.post.assert_not_called()

    def test_refuse_unsealed_oversize_and_arbitrary_attachments(self):
        with self.assertRaises(db.Problem):
            self.preview("../config.json")
        with patch.object(integrations, "_MAIL_LIMIT", 64), self.assertRaisesRegex(db.Problem, "2 MiB"):
            self.preview()
        self.run["attempts"][0].pop("evidence_manifest")
        with self.assertRaisesRegex(db.Problem, "finalized"): 
            self.preview()
        self.assertNotIn("mail_preview", self.run)
        self.saved.assert_not_called()
        self.post.assert_not_called()
