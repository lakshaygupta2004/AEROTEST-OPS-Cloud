"""AEROTEST OPS — Automated Python Verification Tests (Zero Node.js / npm)."""
from __future__ import annotations

import os
import unittest

from isolated_host import app


class AeroTestFrontendHostTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_index_renders_app_shell_and_es_module_entry(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        self.assertIn("AEROTEST OPS", html)
        self.assertIn('type="module"', html)
        self.assertIn("/static/js/app.js", html)
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(res.headers.get("X-Frame-Options"), "SAMEORIGIN")

    def test_favicon_served_as_svg(self):
        with self.client.get("/favicon.ico") as res:
            self.assertEqual(res.status_code, 200)
            self.assertIn("image/svg+xml", res.content_type)

    def test_api_health_is_honest_about_frontend_host_state(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "frontend_host_ready")
        self.assertFalse(data["backend_implemented"])
        self.assertEqual(data["mode_recommended"], "demo")

    def test_api_diagnostics_host_returns_measured_checks(self):
        res = self.client.get("/api/diagnostics/host")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["source"], "live_host_probe")
        ids = {c["id"] for c in data["checks"]}
        for expected in ("python", "flask", "playwright", "selenium", "openai", "jira", "java", "maven", "restrictions"):
            self.assertIn(expected, ids)

    def test_run_creation_requires_local_session(self):
        res = self.client.post("/api/runs", json={"name": "Live Test"})
        self.assertEqual(res.status_code, 403)
        data = res.get_json()
        self.assertEqual(data["error"], "FORBIDDEN")

    def test_all_js_and_css_assets_exist_and_serve_200(self):
        static_root = os.path.join(app.root_path, "static")
        asset_count = 0
        for dirpath, _, filenames in os.walk(static_root):
            for fname in filenames:
                if fname.endswith((".js", ".css", ".svg")):
                    rel = os.path.relpath(os.path.join(dirpath, fname), static_root).replace("\\", "/")
                    with self.client.get(f"/static/{rel}") as res:
                        self.assertEqual(res.status_code, 200, f"Failed serving /static/{rel}")
                    asset_count += 1
        self.assertGreaterEqual(asset_count, 35)


if __name__ == "__main__":
    unittest.main()
