"""Live diagnostic UI contracts, using local host and synthetic API responses."""
import threading
import unittest

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server, WSGIRequestHandler
from isolated_host import app
from backend.automation import safe_env


class DiagnosticUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Quiet(WSGIRequestHandler):
            def log(self, *args):
                pass
        server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=Quiet)
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{server.server_port}/live"
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(headless=True, env=safe_env())
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        context = self.browser.new_context()
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.page.route("**/api/runs", lambda route: route.fulfill(json={"runs": []}))
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(type(error).__name__))

    def test_doctor_renders_each_host_check_not_response_envelope(self):
        self.page.route("**/api/integrations/status", lambda route: route.fulfill(json={
            "source": "live_host_probe", "timestamp": "synthetic", "checks": [
                {"id": "python", "label": "Python Runtime", "status": "ok", "detail": "Python 3.12", "measured": True},
                {"id": "openai", "label": "OpenAI", "status": "unconfigured", "detail": "Connectivity not tested", "measured": True}
            ]}))
        self.page.goto(self.url)
        self.page.click('[data-side-nav="doctor"]')
        self.page.click('#probe')
        expect(self.page.locator('.doctor-item')).to_have_count(2)
        expect(self.page.locator('.doctor-item').first).to_contain_text('Python Runtime')
        expect(self.page.locator('.doctor-item').last).to_contain_text('Connectivity not tested')
        self.assertEqual(self.errors, [])

    def test_connected_counts_filters_and_failed_reload(self):
        states = ["Verified", "Connected", "Configured", "Unconfigured", "Failed", "Unavailable"]
        items = [dict(id=f"fixture{i}", label=f"Fixture {status}", status=status,
            capabilities="Synthetic capability", detail="Synthetic check", configuration="Configured",
            settings=[], missing=[], dependencies=[], permissions="Read only", checked=None,
            verified=None, cache_state="cached") for i, status in enumerate(states)]
        failed = False
        def response(route):
            route.fulfill(status=503, json={"message": "Synthetic inventory unavailable"}) if failed else route.fulfill(json={"items": items})
        self.page.route("**/api/integration-center", response)
        self.page.goto(self.url)
        self.page.click('[data-side-nav="center"]')
        expect(self.page.locator('.live-service-card')).to_have_count(6)
        expect(self.page.locator('#center-summary')).to_contain_text('1 Connected')
        expect(self.page.locator('#center-summary')).to_contain_text('1 Unavailable')
        self.page.click('[data-center-filter="Connected"]')
        expect(self.page.locator('.live-service-card')).to_have_count(1)
        expect(self.page.locator('.live-service-card')).to_contain_text('Fixture Connected')
        failed = True
        self.page.click('#reload-center')
        expect(self.page.locator('#connection-list')).to_contain_text('Settings unavailable')
        expect(self.page.locator('.live-service-card')).to_have_count(0)
        expect(self.page.locator('#center-summary')).not_to_contain_text('1 Connected')
        self.assertEqual(self.errors, [])
