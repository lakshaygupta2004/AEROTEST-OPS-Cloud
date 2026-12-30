"""AEROTEST OPS — Automated Python Playwright E2E & Visual Verification Suite.

Runs real Chromium browser tests against a temporary loopback server by default,
verifies zero console/network errors, tests every V1/V2/V3 interactive workflow,
checks 5 responsive viewports + Light/Dark themes, and captures all 15 verification
screenshots into verification/screenshots/.
"""
from __future__ import annotations

import os
import unittest
import threading
import tempfile
from pathlib import Path
from unittest.mock import patch
from werkzeug.serving import make_server, WSGIRequestHandler
from isolated_host import app
from backend import db
from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get("AEROTEST_BASE_URL", "http://127.0.0.1:5050")
SHOT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "verification", "screenshots")


class AeroTestPlaywrightE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global BASE_URL
        if not os.getenv("AEROTEST_BASE_URL"):
            tmp=tempfile.TemporaryDirectory()
            cls.addClassCleanup(tmp.cleanup)
            cls.enterClassContext(patch.object(db,"DB",Path(tmp.name)/"e2e.db"))
            db.initialize()
            class Quiet(WSGIRequestHandler):
                def log(self,*args):
                    pass
            server=make_server("127.0.0.1",0,app,threaded=True,request_handler=Quiet)
            cls.addClassCleanup(server.server_close)
            cls.addClassCleanup(server.shutdown)
            threading.Thread(target=server.serve_forever,daemon=True).start()
            BASE_URL=f"http://127.0.0.1:{server.server_port}"
        os.makedirs(SHOT_DIR, exist_ok=True)
        cls._pw = sync_playwright().start()
        cls.browser = cls._pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pw.stop()

    def _new_page(self, width=1920, height=1080):
        ctx = self.browser.new_context(viewport={"width": width, "height": height})
        page = ctx.new_page()
        console_errors = []
        failed_requests = []
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: console_errors.append(str(err)))
        page.on("response", lambda res: failed_requests.append(f"{res.status} {res.url}") if res.status >= 400 and "/api/helpdesk" not in res.url else None)
        return ctx, page, console_errors, failed_requests

    def test_01_full_e2e_workflows_and_15_screenshots_1920x1080(self):
        ctx, page, console_errors, failed_requests = self._new_page(1920, 1080)
        try:
            # 1. Launch Gate (3D interactive stages)
            page.goto(BASE_URL, wait_until="networkidle")
            page.wait_for_selector("#launch-lattice-canvas")
            page.click('[data-launch-stage="1"]')
            page.wait_for_timeout(150)
            page.screenshot(path=os.path.join(SHOT_DIR, "01_launch_gate_dark_1920x1080.png"))

            # Enter Studio Workspace
            page.click("#launch-enter-advanced")
            page.wait_for_selector("#orchestrator-stage")
            page.wait_for_timeout(450)
            page.screenshot(path=os.path.join(SHOT_DIR, "02_overview_orchestrator_dark_1920x1080.png"))

            # Verify Fullscreen Orchestrator toggle works cleanly
            page.click("#ov-toggle-fs")
            self.assertTrue(page.locator(".orchestrator-fullscreen").is_visible())
            page.click("#ov-toggle-fs")

            # 2. Agent 01 — Story Intelligence + Prompt Validator redaction
            page.click('[data-side-nav="agent01"]')
            page.wait_for_selector("#a01-prompt-textarea")
            page.screenshot(path=os.path.join(SHOT_DIR, "03_agent01_story_1920x1080.png"))
            page.click('[data-prompt-example="ex-secret-demo"]')
            self.assertTrue(page.locator(".prompt-validator-bar.is-critical").is_visible())
            self.assertTrue(page.locator("#a01-run-btn").is_disabled())
            page.click('[data-pv-action="redact"]')
            self.assertFalse(page.locator(".prompt-validator-bar.is-critical").is_visible())
            self.assertTrue(page.locator("#a01-run-btn").is_enabled())
            # Regenerate Story Intelligence so Agent 01 is fresh before downstream Agent 02
            page.click("#a01-run-btn")
            page.wait_for_timeout(1350)

            # 3. Agent 02 — Test Design + Prompt Validator deactivated + Regenerate & Approve Gate 1
            page.click('[data-side-nav="agent02"]')
            page.wait_for_selector("#a02-search")
            self.assertEqual(page.locator(".prompt-validator-bar").count(), 0)
            page.screenshot(path=os.path.join(SHOT_DIR, "04_agent02_design_1920x1080.png"))
            page.click("#a02-regenerate")
            page.wait_for_timeout(1500)
            # Edit priority -> bumps revision & requires Gate 1 approval -> approve Gate 1
            page.select_option('[data-edit-tc-prio="TC-002"]', "P1")
            self.assertTrue(page.locator("#a02-approve-btn").is_visible())
            page.click("#a02-approve-btn")
            self.assertTrue(page.locator("#a02-go-a03").is_visible())

            # 4. Agent 03 — Automation Studio (Regenerate & Approve Gate 2)
            page.click('[data-side-nav="agent03"]')
            page.wait_for_selector(".code-pre")
            code_text = page.locator(".code-pre").inner_text()
            self.assertNotIn('class="syn-', code_text)
            page.screenshot(path=os.path.join(SHOT_DIR, "05_agent03_automation_1920x1080.png"))
            page.click("#a03-generate")
            page.wait_for_timeout(1500)
            page.click("#a03-approve-btn")
            page.click('[data-a03-engine="selenium_java"]')
            self.assertNotIn('class="syn-', page.locator(".code-pre").inner_text())
            page.click('[data-a03-engine="playwright"]')

            # 5. Agent 04 — Signature Integrated Execution Studio (Browser + DevTools + Terminal + Replay + Resizing)
            page.click('[data-side-nav="agent04"]')
            page.wait_for_selector("#integrated-browser-canvas")
            page.wait_for_selector("#exec-terminal-pane")
            page.wait_for_timeout(350)
            page.screenshot(path=os.path.join(SHOT_DIR, "06_agent04_execution_studio_1920x1080.png"))

            # Test Integrated Browser Controls: Tabs, Viewport presets, Interactive click, DevTools DOM selection
            page.click("#br-new-tab")
            self.assertGreaterEqual(page.locator(".browser-tab").count(), 3)
            page.click('[data-br-vp="tablet"]')
            page.click('[data-br-vp="desktop"]')
            page.click('[data-br-mode="interactive"]')
            box = page.locator("#integrated-browser-canvas").bounding_box()
            page.mouse.click(box["x"] + box["width"] * 0.72, box["y"] + box["height"] * 0.8)
            page.click('[data-br-mode="observe"]')
            page.click('[data-dt-tab="locators"]')
            self.assertIn("MANUAL", page.locator(".devtools-pane").inner_text())
            page.click('[data-dt-tab="dom"]')

            # Test Integrated Terminal Controls: command execution, ANSI output, new session, workspace tabs
            page.fill("#terminal-cmd-input", "pytest")
            page.press("#terminal-cmd-input", "Enter")
            self.assertIn("6 passed, 1 failed", page.locator("#terminal-scroll-viewport").inner_text())
            page.click("#term-new-sess")
            page.click('[data-term-wtab="problems"]')
            self.assertIn("DEF-001", page.locator(".terminal-viewport").inner_text())
            page.click('[data-term-wtab="terminal"]')

            # Test Panel Resizing (vertical splitter drag + Reset Layout)
            v_split = page.locator("#exec-splitter-v").bounding_box()
            page.mouse.move(v_split["x"] + 2, v_split["y"] + 40)
            page.mouse.down()
            page.mouse.move(v_split["x"] + 80, v_split["y"] + 40)
            page.mouse.up()
            page.click("#a04-restore-layout")

            # Test Synchronized Replay Scrubber & Next Step
            page.click("#rep-next")
            self.assertIn("Step 2/", page.locator(".replay-bar").inner_text())

            # Test Execution Settings: 0-Match Blocking
            page.click("#a04-toggle-settings")
            page.select_option("#cfg-suite", "Smoke")
            page.select_option("#cfg-prio", "P4")
            self.assertTrue(page.locator("#a04-run-btn").is_disabled())
            page.click('[data-exec-preset="preset-full"]')
            self.assertTrue(page.locator("#a04-run-btn").is_enabled())
            page.click("#a04-toggle-settings")

            # Test Rerun Failed (creates Attempt #2 preserving Attempt #1 + swaps replay frames cleanly)
            page.click("#a04-rerun-failed")
            page.wait_for_selector("#a04-attempt-select", timeout=8000)
            page.wait_for_selector("#a04-run-btn", timeout=8000)
            self.assertGreaterEqual(page.locator("#a04-attempt-select option").count(), 2)
            att2_replay_text = page.locator(".replay-bar").inner_text()
            self.assertIn("TC-006", att2_replay_text)
            # Switch back to Attempt #1 and verify replay frames switch back to TC-001
            page.select_option("#a04-attempt-select", "1")
            self.assertIn("TC-001", page.locator(".replay-bar").inner_text())
            page.select_option("#a04-attempt-select", "0")

            # 6. Agent 04 + Docked AEROTEST AI Copilot side-by-side
            page.click("#a04-dock-copilot")
            page.wait_for_selector("#copilot-dock-host:not([hidden])")
            page.click('[data-cp-quick="Explain why TC-006 failed & summarize REP-001"]')
            page.wait_for_timeout(1200)
            self.assertIn("REP-001", page.locator("#copilot-messages").inner_text())
            page.screenshot(path=os.path.join(SHOT_DIR, "07_agent04_with_docked_copilot_1920x1080.png"))
            page.click("#cp-close")

            # 7. Agent 05 — Reporting & Analytics
            page.click('[data-side-nav="agent05"]')
            page.wait_for_selector('[data-open-rep="extent"]')
            page.screenshot(path=os.path.join(SHOT_DIR, "08_agent05_reporting_1920x1080.png"))

            # 8. Agent 06 — BugHunter + Human-Confirmed Jira Upload
            page.click('[data-side-nav="agent06"]')
            page.wait_for_selector('[data-defect-chk="DEF-001"]')
            page.check('[data-defect-chk="DEF-001"]')
            page.click("#a06-jira-upload")
            page.wait_for_selector("[data-modal-confirm]")
            page.click("[data-modal-confirm]")
            page.wait_for_timeout(850)
            self.assertIn("DEMO-SHOP-", page.locator("#workspace-main").inner_text())
            page.screenshot(path=os.path.join(SHOT_DIR, "09_agent06_bughunter_1920x1080.png"))

            # 9. Approval Center + AI Repair invalidation verification
            page.click('[data-side-nav="approvals"]')
            page.wait_for_selector('[data-apr-repair-accept="REP-001"]')
            page.screenshot(path=os.path.join(SHOT_DIR, "10_approval_center_1920x1080.png"))
            page.click('[data-apr-repair-accept="REP-001"]')
            self.assertIn("OUTDATED", page.locator("#workspace-main").inner_text())
            page.click('[data-apr-approve="gate2"]')

            # 10. Token Analyzer (incl. per-conversation Copilot usage)
            page.click('[data-side-nav="tokens"]')
            page.wait_for_selector("#tk-budget-input")
            self.assertIn("COPILOT PER-CONVERSATION SPEND", page.locator("#workspace-main").inner_text().upper())
            page.screenshot(path=os.path.join(SHOT_DIR, "11_token_analyzer_1920x1080.png"))

            # 11. Traceability Explorer
            page.click('[data-side-nav="traceability"]')
            page.wait_for_selector(".trace-columns")
            page.screenshot(path=os.path.join(SHOT_DIR, "12_traceability_explorer_1920x1080.png"))

            # 12. Run History
            page.click('[data-side-nav="history"]')
            page.wait_for_selector("#rh-search")
            page.screenshot(path=os.path.join(SHOT_DIR, "13_run_history_1920x1080.png"))

            # 13. Environment Doctor (Live Python 3.12 + Flask + Playwright OK probe!)
            page.click('[data-side-nav="doctor"]')
            page.locator("#workspace-main").get_by_text("Flask Host Server",exact=False).first.wait_for()
            doc_text = page.locator("#workspace-main").inner_text()
            self.assertIn("Python 3.12", doc_text)
            self.assertIn("Flask Host Server", doc_text)
            page.screenshot(path=os.path.join(SHOT_DIR, "14_environment_doctor_1920x1080.png"))

            # 14. Presentation Mode (Chapters + Theme Switch)
            page.click("#tb-pres-btn")
            page.wait_for_selector("#presentation-overlay:not([hidden])")
            page.screenshot(path=os.path.join(SHOT_DIR, "15_presentation_mode_dark_1920x1080.png"))
            page.click('[data-pres-slide="1"]')
            page.click("#pres-exit")

            # 15. Light Theme (Alabaster Studio) verification screenshots
            page.click("#tb-theme-btn")
            self.assertEqual(page.locator("html").get_attribute("data-theme"), "light")
            page.click('[data-side-nav="overview"]')
            page.wait_for_selector("#orchestrator-stage")
            page.screenshot(path=os.path.join(SHOT_DIR, "16_overview_light_1920x1080.png"))
            page.click('[data-side-nav="agent04"]')
            page.wait_for_selector("#integrated-browser-canvas")
            page.wait_for_timeout(450)
            page.screenshot(path=os.path.join(SHOT_DIR, "17_agent04_studio_light_1920x1080.png"))

            self.assertEqual(console_errors, [], f"Console/Page errors: {console_errors}")
            self.assertEqual(failed_requests, [], f"Failed HTTP requests: {failed_requests}")
        finally:
            ctx.close()

    def test_02_responsive_viewports_zero_overflow(self):
        for w, h in [(1440, 900), (1366, 768), (1024, 768), (768, 900)]:
            ctx, page, console_errors, failed_requests = self._new_page(w, h)
            try:
                page.goto(BASE_URL, wait_until="networkidle")
                page.click("#launch-enter-advanced")
                for route in ["overview", "agent04", "agent02", "agent03"]:
                    page.goto(f"{BASE_URL}/#/{route}", wait_until="networkidle")
                    page.wait_for_timeout(150)
                    overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    self.assertLessEqual(overflow, 2, f"Horizontal overflow {overflow}px on {route} at {w}x{h}")
                if w == 1366:
                    page.goto(f"{BASE_URL}/#/agent04", wait_until="networkidle")
                    page.wait_for_timeout(200)
                    page.screenshot(path=os.path.join(SHOT_DIR, "18_agent04_responsive_1366x768.png"))
                self.assertEqual(console_errors, [], f"Console errors at {w}x{h}: {console_errors}")
                self.assertEqual(failed_requests, [], f"Failed requests at {w}x{h}: {failed_requests}")
            finally:
                ctx.close()

    def test_03_prerequisite_blocking_and_copilot_navigation(self):
        ctx, page, console_errors, failed_requests = self._new_page(1440, 900)
        try:
            page.goto(BASE_URL, wait_until="networkidle")
            page.click("#launch-enter-advanced")
            # Create a fresh run -> Agent 03 should be blocked until Agent 01, 02, and Gate 1 complete
            page.click("#ov-new-run")
            page.click("[data-modal-confirm]")
            page.click('[data-side-nav="overview"]')
            page.click('[data-graph-node="agent03"]')
            self.assertTrue(page.locator('[data-run-single-agent="agent03"]').is_disabled())
            self.assertIn("Dependency Check", page.locator("#workspace-main").inner_text())

            # Test Copilot contextual navigation action
            page.click('[data-toggle-dock="copilot"]')
            page.wait_for_selector("#copilot-messages")
            page.click('[data-cp-act-idx="2"]')  # View Token Analyzer
            page.wait_for_selector("#tk-budget-input")
            self.assertEqual(console_errors, [])
            self.assertEqual(failed_requests, [])
        finally:
            ctx.close()

    def test_04_audit_invalidation_jira_dedupe_persistence_and_live_honesty(self):
        ctx, page, console_errors, failed_requests = self._new_page(1440, 900)
        try:
            page.goto(BASE_URL, wait_until="networkidle")
            page.click("#launch-enter-advanced")

            # 1. Stale Story & Downstream Invalidation when prompt changes
            page.click('[data-side-nav="agent01"]')
            page.fill("#a01-prompt-textarea", "Verify updated checkout loyalty points redemption and boundary validation.")
            self.assertIn("Story Out of Sync", page.locator("#workspace-main").inner_text())
            page.click('[data-side-nav="approvals"]')
            self.assertIn("OUTDATED", page.locator("#workspace-main").inner_text())

            # 2. Duplicate Jira submission prevention
            page.click('[data-side-nav="agent06"]')
            page.check('[data-defect-chk="DEF-001"]')
            page.click("#a06-jira-upload")
            page.click("[data-modal-confirm]")
            page.wait_for_timeout(850)
            self.assertTrue(page.locator('[data-defect-chk="DEF-001"]').is_disabled())
            self.assertTrue(page.locator("#a06-copy-jira").is_visible())

            # 3. Session state persistence after refresh (and zero persisted secrets!)
            page.wait_for_timeout(350)  # allow debounced sessionStorage write
            page.reload(wait_until="networkidle")
            self.assertIn("DEMO-SHOP-", page.locator("#workspace-main").inner_text())
            storage_dump = page.evaluate("JSON.stringify(localStorage) + JSON.stringify(sessionStorage)")
            self.assertNotIn("SuperSecret", storage_dump)
            self.assertNotIn("secretMasked", storage_dump)

            # 4. Reset Demo Workspace + Live API honest disconnected mode
            page.click('[data-side-nav="settings"]')
            page.click("#set-reset-demo")
            page.click('[data-set-service="live"]')
            page.wait_for_timeout(300)
            page.click('[data-side-nav="agent04"]')
            page.wait_for_selector("#integrated-browser-canvas")
            self.assertIn("LIVE API", page.locator("#topbar").inner_text())
            self.assertNotIn("DEMO MODE", page.locator("#topbar").inner_text())

            self.assertEqual(console_errors, [], f"Console errors: {console_errors}")
            self.assertEqual(failed_requests, [], f"Failed requests: {failed_requests}")
        finally:
            ctx.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
