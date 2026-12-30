import os
import sqlite3
import tempfile
import time
import threading
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server, WSGIRequestHandler


def isolated_environment():
    return {key: value for key, value in os.environ.items()
            if not key.upper().startswith(("OPENAI_", "JIRA_", "OUTLOOK_", "AEROTEST_"))}


# Importing db normally loads .env; these tests must never load operator credentials.
with patch.dict(os.environ, isolated_environment(), clear=True), patch("dotenv.load_dotenv", return_value=False):
    from backend import center, api as backend_api, db
    with patch.object(backend_api, "initialize"):
        from app import app


class Quiet(WSGIRequestHandler):
    def log(self, *args):
        pass


class IntegrationCenter(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, isolated_environment(), clear=True))
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=db.ROOT, prefix=".center-test-")))
        self.root = root
        self.enterContext(patch.dict(os.environ, TEMP=str(root), TMP=str(root)))
        self.enterContext(patch.object(db, "DB", root / "test.db"))
        self.enterContext(patch.object(db, "FILES", root / "files"))
        db.initialize()
        self.c = app.test_client()
        self.headers = {"X-CSRF-Token": self.c.get("/api/session").json["csrf"]}
        self.enterContext(patch.object(center, "_LOCK", threading.Lock()))
        self.enterContext(patch.object(center, "_LAST", {}))
        self.enterContext(patch("requests.sessions.Session.request", side_effect=AssertionError("External HTTP disabled")))
        self.enterContext(patch("httpx.Client.send", side_effect=AssertionError("External HTTP disabled")))

    path = "/api/integration-center"

    def test_consolidated_inventory(self):
        data = self.c.get(self.path).json["items"]
        self.assertEqual(len(data), 16)
        self.assertEqual({i["id"] for i in data}, set("vault jira_mcp diagnostics jira openai outlook android sqlite junit java maven playwright selenium allure extent log4j".split()))
        for item in data:
            self.assertTrue(item["next_action"])
            self.assertIsNone(item["last_success"])
            self.assertNotIn(item["status"], ("Verified", "Connected"))
        with patch.dict(os.environ, AEROTEST_ALLOW_INTERACTIVE_TERMINAL="false"), patch.object(center, "probe") as probe:
            self.assertEqual(self.post("diagnostics")["status"], "Unavailable")
            probe.assert_not_called()

    def test_permissions_and_redaction(self):
        self.enterContext(patch.dict(center._LAST,clear=True))
        self.enterContext(patch.dict(os.environ,OPENAI_API_KEY="private-sentinel"))
        self.assertEqual(app.test_client().get(self.path).status_code,403)
        self.assertEqual(self.c.post(self.path+"/openai").status_code,403)
        self.assertEqual(self.c.post(self.path+"/unknown",headers=self.headers).status_code,404)
        with patch.object(center.intelligence,"client",side_effect=PermissionError("private-sentinel")) as client:
            data=self.c.get(self.path)
            self.assertNotIn(b"private-sentinel",data.data)
            client.assert_not_called()
            self.assertEqual(next(i for i in data.json["items"] if i["id"]=="openai")["status"],"Configured")
            response=self.c.post(self.path+"/openai",headers=self.headers)
            self.assertEqual(response.status_code,200)
            self.assertNotIn(b"private-sentinel",response.data)
            self.assertEqual(response.json["status"],"Failed")
            self.assertIn("denied",response.json["permissions"])
            self.assertIsNone(response.json["verified"])
        with center._LOCK:
            self.assertEqual(self.c.post(self.path+"/java",headers=self.headers).status_code,409)

    def test_files_and_unconfigured(self):
        self.enterContext(patch.dict(center._LAST,clear=True))
        with tempfile.TemporaryDirectory(dir=self.root) as temp:
            path=Path(temp)/"data.db"
            with closing(sqlite3.connect(path)) as conn:
                conn.execute("CREATE TABLE outcomes(attempt,test,status)")
            with patch.dict(os.environ,AEROTEST_VALIDATION_DB=str(path),AEROTEST_JUNIT_DIR=temp,OPENAI_API_KEY=""):
                def status(key):
                    return self.c.post(self.path+"/"+key,headers=self.headers).json["status"]
                self.assertEqual(status("openai"),"Unconfigured")
                self.assertEqual(status("sqlite"),"Connected")
                self.assertEqual(status("junit"),"Unavailable")
                (Path(temp)/"report.xml").write_text('<testsuite><testcase name="T"/></testsuite>')
                self.assertEqual(status("junit"),"Connected")

    def post(self, key):
        response = self.c.post(self.path + "/" + key, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        return response.json

    def test_settings_and_network_are_isolated(self):
        self.assertFalse(any(key.startswith(("OPENAI_", "JIRA_", "OUTLOOK_", "AEROTEST_")) for key in os.environ))
        with patch.object(center, "probe") as probe:
            for key in ("openai", "jira", "outlook", "android", "sqlite", "junit"):
                self.assertEqual(self.post(key)["status"], "Unconfigured")
            probe.assert_not_called()

    def test_failed_retest_clears_verification(self):
        with patch.object(center.shutil, "which", return_value="local-tool"), patch.object(center, "probe", return_value=("Verified", "Local test")):
            passed = self.post("java")
            self.assertIsNotNone(passed["verified"])
        with patch.object(center.shutil, "which", return_value="local-tool"), patch.object(center, "probe", side_effect=RuntimeError("private-sentinel")):
            failed = self.post("java")
        self.assertEqual(failed["status"], "Failed")
        self.assertIsNone(failed["verified"])
        self.assertNotIn("private-sentinel", str(failed))
        self.assertGreaterEqual(failed["checked"], passed["checked"])

    def test_changed_configuration_invalidates_cached_result(self):
        with patch.dict(os.environ, OPENAI_API_KEY="synthetic-test-key"), patch.object(center, "probe", return_value=("Connected", "Metadata only")):
            self.post("openai")
            with patch.dict(os.environ, OPENAI_MODEL_PRIMARY="different-model"):
                info = center.describe("openai")
                self.assertEqual(info["status"], "Configured")
                self.assertIsNone(info["checked"])
                self.assertIsNone(info["verified"])
                self.assertEqual(info["permissions"], "Not checked")
                self.assertEqual(info["cache_state"], "stale")
        info = center.describe("openai")
        self.assertEqual(info["status"], "Unconfigured")
        self.assertIsNone(info["checked"])
        self.assertEqual(info["permissions"], "Not checked")

    def test_missing_dependency_invalidates_verification(self):
        with patch.object(center.shutil, "which", return_value="local-tool"), patch.object(center, "probe", return_value=("Verified", "Local test")):
            self.post("java")
        with patch.object(center.shutil, "which", return_value=None):
            info = center.describe("java")
        self.assertEqual(info["status"], "Unavailable")
        self.assertIsNone(info["verified"])
        self.assertEqual(info["permissions"], "Not checked")

    def test_provider_reads_do_not_verify_actions(self):
        with patch.dict(os.environ, OPENAI_API_KEY="synthetic-test-key", OPENAI_MODEL_PRIMARY="test-model"), patch.object(center.intelligence, "client") as client:
            client.return_value.models.retrieve.return_value.id = "test-model"
            info = self.post("openai")
            self.assertEqual(info["status"], "Connected")
            self.assertIsNone(info["verified"])
            self.assertIn("Generation still needs a live run", info["detail"])
            client.return_value.models.retrieve.assert_called_once_with("test-model")
            client.return_value.responses.create.assert_not_called()
            client.return_value.chat.completions.create.assert_not_called()
        with patch.dict(os.environ, JIRA_BASE_URL="https://jira.invalid", JIRA_EMAIL="test@example.invalid", JIRA_API_TOKEN="synthetic-test-key", JIRA_PROJECT="QA"), patch.object(center.intelligence, "jira", side_effect=[{}, {"key": "QA"}]) as jira:
            info = self.post("jira")
            self.assertEqual(info["status"], "Connected")
            self.assertIsNone(info["verified"])
            self.assertIn("Write access untested", info["detail"])
            self.assertEqual([call.args for call in jira.call_args_list], [("myself",), ("project/QA",)])
            self.assertTrue(all(not call.kwargs for call in jira.call_args_list))

    def test_cached_timestamps_are_observations_not_refresh_times(self):
        with patch.object(center.shutil, "which", return_value="local-tool"), patch.object(center, "probe", return_value=("Verified", "Local test")), patch.object(center, "time", SimpleNamespace(time=lambda: 1234)):
            passed = self.post("java")
            self.assertEqual(passed["verified"], 1234)
            self.assertEqual(passed["checked"], 1234)
            self.assertEqual(passed["cache_state"], "cached")
            self.assertNotIn("_configuration", passed)
            with patch.object(center.time, "time", return_value=2345):
                self.assertEqual(center.describe("java"), passed)
            with patch.object(center.shutil, "which", return_value=None):
                self.assertEqual(center.describe("java")["cache_state"], "stale")
            self.assertIsNone(center.describe("java")["verified"])

    def test_unavailable_module_and_timeout_are_not_failed(self):
        for error in (ModuleNotFoundError("synthetic-module"), TimeoutError("unavailable"),
                      center.RequestTimeout("private-sentinel"), center.RequestConnectionError("private-sentinel"),
                      center.db.Problem("private-sentinel", 503)): 
            with self.subTest(error=type(error).__name__), patch.object(center.shutil, "which", return_value="local-tool"), patch.object(center, "probe", side_effect=error):
                self.assertEqual(self.post("java")["status"], "Unavailable")

    def test_local_tools_and_layout(self):
        self.enterContext(patch.dict(center._LAST,clear=True))
        # The pipeline is rendered only after a run exists in this isolated database.
        created = self.c.post("/api/runs", headers=self.headers, json={"name": "Integration Center local checks"})
        self.assertEqual(created.status_code, 201)
        server=make_server("127.0.0.1",0,app,threaded=True,request_handler=Quiet)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(env=center.safe_env())
            page=browser.new_page(viewport={"width":1366,"height":768})
            errors=[]
            page.on("pageerror",lambda e:errors.append(type(e).__name__))
            start=time.perf_counter()
            page.goto(f"http://127.0.0.1:{server.server_port}/live")
            page.wait_for_selector("#pipeline")
            ready=time.perf_counter()
            page.click('[data-side-nav="center"]')
            page.wait_for_selector("[data-test-service]")
            print("Live load and Integration Center navigation ms",round((ready-start)*1000),round((time.perf_counter()-ready)*1000))
            self.assertEqual(page.locator("[data-test-service]").count(),16)
            self.assertEqual(page.get_by_text("Next action",exact=True).count(),16)
            page.click("#reload-center")
            for key in ("java","maven","allure","extent","log4j","playwright","selenium"):
                button=page.locator('[data-test-service="'+key+'"]')
                button.click()
                card=page.locator("section").filter(has=button).last
                card.get_by_text("Verified",exact=True).wait_for(timeout=45000)
                print("Verified capability",key)
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.locator('[data-test-service="extent"]').scroll_into_view_if_needed()
            page.screenshot(path=str(self.root / "integration-center.png"))
            self.assertFalse(errors)
            browser.close()
