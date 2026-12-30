"""Focused regression tests for simplified direct-URL dynamic website workflow & Credential Vault."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import pytest
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

from isolated_host import app
from backend import api as api_mod, automation as auto, db, diagnostics, pipeline, web_access, website_registry as reg


def _serve_site(routes):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            item = routes.get(self.path)
            if not item:
                self.send_response(404)
                self.end_headers()
                return
            ctype, body = item
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}/"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB", tmp_path / "direct.sqlite")
    from backend import execution
    for module in (db, execution, auto, api_mod, pipeline):
        monkeypatch.setattr(module, "FILES", tmp_path.resolve() / "artifacts", raising=False)
    monkeypatch.setattr(db, "AGENT_LOGS", tmp_path / "agent-logs")
    monkeypatch.setenv("AEROTEST_TARGETS", "")
    monkeypatch.delenv("AEROTEST_OWNER_SCOPES", raising=False)
    monkeypatch.setenv("AEROTEST_VAULT_KEY", Fernet.generate_key().decode())
    db.initialize()
    c = app.test_client()
    csrf = c.get("/api/session").get_json()["csrf"]
    hdrs = {"X-CSRF-Token": csrf}
    yield c, hdrs


def _approve_gate1(c, hdrs, rid, st2, ui_map):
    body = st2["documents"]["body"]
    for case in body["cases"]:
        if case["id"] in ui_map:
            case["expected_ui_text"] = ui_map[case["id"]]
    saved = c.patch(f"/api/runs/{rid}/documents", json=body, headers=hdrs)
    assert saved.status_code == 200, saved.get_json()
    doc = saved.get_json()["documents"]
    ap = c.post(
        f"/api/runs/{rid}/approvals/documents",
        json={"action": "approved", "revision": doc["revision"], "hash": doc["hash"]},
        headers=hdrs,
    )
    assert ap.status_code == 200, ap.get_json()
    return ap.get_json()


def _wait_agent(c, rid, agent, timeout=30.0):
    time.sleep(0.25)
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = c.get(f"/api/runs/{rid}/status").get_json()
        if st["status"] != "running" and st["agents"][agent]["status"] in ("completed", "failed", "cancelled"):
            time.sleep(0.15)
            return st
        time.sleep(0.15)
    raise AssertionError(f"Timed out waiting for {agent}")


def test_direct_url_normalization_and_invalid_urls(client):
    assert reg.normalize_url("  HTTPS://WWW.AIR.IRCTC.CO.IN  ") == "https://www.air.irctc.co.in/"
    assert reg.normalize_url("http://LOCALHOST:5105") == "http://localhost:5105/"
    assert reg.normalize_url("https://staging.example.com:8443/app") == "https://staging.example.com:8443/app"

    for bad in [
        "",
        "ftp://example.com/",
        "http://example.com/",
        "https://user:pass@example.com/",
        "https://example.com/?q=1",
        "https://example.com/#frag",
        "https://example.com/../secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://0.0.0.0:8080/",
        "http://127.0.0.1:80/",
    ]:
        with pytest.raises(db.Problem):
            reg.normalize_url(bad)


def test_agent01_agent02_without_active_profile_and_restricted_agent03_and_retry(client):
    c, hdrs = client
    run = c.post("/api/runs", json={"name": "IRCTC Air — Production UAT"}, headers=hdrs).get_json()
    rid = run["run_id"]

    # Direct HTTPS URL entry (no manual registration!) normalizes & auto-creates internal history
    res = c.patch(
        f"/api/runs/{rid}/inputs",
        json={
            "source_mode": "prompt",
            "prompt": "Verify IRCTC Air homepage and flight search DEL to BOM.",
            "url": "https://WWW.AIR.IRCTC.CO.IN",
            "confirmed": False,
            "engine": "python",
            "java_bdd": False,
        },
        headers=hdrs,
    )
    assert res.status_code == 200, res.get_json()
    st = res.get_json()
    assert st["inputs"]["url"] == "https://www.air.irctc.co.in/"
    wid = st["inputs"]["website_id"]
    assert wid is not None

    # Website automatically appears in history & allows Credential Vault storage without manual registration
    sites = c.get("/api/websites").get_json()["websites"]
    assert any(s["id"] == wid and s["url"] == "https://www.air.irctc.co.in/" for s in sites)
    cred = c.post("/api/credentials", json={"website_id": wid, "name": "UAT Account", "secret_value": "SyntheticOnly123"}, headers=hdrs)
    assert cred.status_code == 200 and cred.get_json()["secret_masked"] == "********"

    fake_story = {
        "title": "IRCTC Air Flight Search",
        "description": "Validate IRCTC Air search.",
        "acceptance": ["Homepage loads and displays 'IRCTC Air'."],
        "assumptions": ["Read-only checks only."],
        "scope": "Flight search",
    }
    fake_design = {
        "cases": [
            {
                "id": "TC-1",
                "requirement": "Homepage loads and displays 'IRCTC Air'.",
                "scenario": "Open homepage",
                "title": "Homepage load",
                "preconditions": "Browser open",
                "steps": ["Open homepage"],
                "expected": "Homepage displays IRCTC Air",
                "expected_ui_text": "IRCTC Air",
                "data": "",
                "suite": "Smoke",
                "technique": "Positive",
                "priority": "P1",
                "severity": "S2",
            }
        ]
    }

    # Simulate a prior failed Agent 01 run and verify retry works on the SAME run without creating a new run
    with patch("backend.intelligence.ask", side_effect=[db.Problem("Provider connection or rate limit", 503), fake_story, fake_design]):
        c.post(f"/api/runs/{rid}/agents/agent01/run", json={}, headers=hdrs)
        failed = _wait_agent(c, rid, "agent01")
        assert failed["agents"]["agent01"]["status"] == "failed"
        assert failed["error_details"]["code"] == "connection"

        # Retry Agent 01 directly on the same run
        r_retry = c.post(f"/api/runs/{rid}/agents/agent01/run", json={}, headers=hdrs)
        assert r_retry.status_code == 202, r_retry.get_json()
        ok1 = _wait_agent(c, rid, "agent01")
        assert ok1["agents"]["agent01"]["status"] == "completed", ok1.get("error")
        assert not ok1.get("error")

        # Run Agent 02 without external DOM access
        r_a2 = c.post(f"/api/runs/{rid}/agents/agent02/run", json={}, headers=hdrs)
        assert r_a2.status_code == 202, r_a2.get_json()
        ok2 = _wait_agent(c, rid, "agent02")
        assert ok2["agents"]["agent02"]["status"] == "completed", ok2.get("error")

    # Approve Gate 1
    _approve_gate1(c, hdrs, rid, ok2, {"TC-1": "IRCTC Air"})

    # Confirmation permits bounded checks only. Simulate DNS failure offline.
    c.patch(f"/api/runs/{rid}/inputs", json={"confirmed": True}, headers=hdrs)
    with patch("backend.intelligence.ask", side_effect=[fake_story, fake_design]):
        assert c.post(f"/api/runs/{rid}/agents/agent01/run", json={}, headers=hdrs).status_code == 202
        _wait_agent(c, rid, "agent01")
        assert c.post(f"/api/runs/{rid}/agents/agent02/run", json={}, headers=hdrs).status_code == 202
        st_conf = _wait_agent(c, rid, "agent02")
    _approve_gate1(c, hdrs, rid, st_conf, {"TC-1": "IRCTC Air"})
    with patch("backend.direct_access.socket.getaddrinfo", side_effect=OSError), patch("backend.direct_access.getproxies", return_value={}):
        assert c.post(f"/api/runs/{rid}/agents/agent03/run", json={}, headers=hdrs).status_code == 202
        st3 = _wait_agent(c, rid, "agent03")
    assert st3["agents"]["agent03"]["status"] == "failed"
    assert st3["error_details"]["code"] == "direct_dns"
    assert "hostname" in st3["error"].lower()

    # Switching website URL invalidates approvals & resets confirmed
    sw = c.patch(f"/api/runs/{rid}/inputs", json={"url": "https://www.flipkart.com/"}, headers=hdrs).get_json()
    assert sw["inputs"]["url"] == "https://www.flipkart.com/"
    assert sw["inputs"]["confirmed"] is False
    assert sw["approvals"]["documents"]["status"] == "outdated"


def test_zero_registration_multi_website_all_three_engines(client):
    """Enter two distinct local websites directly in Agent 01 (ZERO manual registration!) and verify all 3 engines."""
    c, hdrs = client
    srv1, url1 = _serve_site({
        "/": ("text/html", """<!doctype html><html><body>
            <input id="city" value=""><button id="go" type="button">Search</button>
            <output id="out">Idle</output><script src="/app.js"></script></body></html>"""),
        "/app.js": ("application/javascript",
            "document.getElementById('go').addEventListener('click',()=>{document.getElementById('out').textContent='Flights '+document.getElementById('city').value;});"),
    })
    srv2, url2 = _serve_site({
        "/": ("text/html", """<!doctype html><html><body>
            <input id="sku" value=""><button id="find" type="button">Lookup</button>
            <div id="banner">Ready</div><script src="/store.js"></script></body></html>"""),
        "/store.js": ("application/javascript",
            "document.getElementById('find').addEventListener('click',()=>{document.getElementById('banner').textContent='Item '+document.getElementById('sku').value;});"),
    })
    try:
        # 1. Site 1 with Python Playwright — full end-to-end execution WITHOUT ever visiting Credential Vault!
        run1 = c.post("/api/runs", json={"name": "Direct Local Site 1"}, headers=hdrs).get_json()
        rid1 = run1["run_id"]
        r_in = c.patch(f"/api/runs/{rid1}/inputs", json={
            "source_mode": "prompt", "prompt": "Search DEL flights and verify output 'Flights DEL'.",
            "url": url1, "confirmed": True, "engine": "python", "java_bdd": False,
        }, headers=hdrs)
        assert r_in.status_code == 200

        story1 = {"title": "Flight Lookup", "description": "Check flight search", "acceptance": ["Output shows 'Flights DEL'."], "assumptions": [], "scope": "Local"}
        design1 = {"cases": [{"id": "F1", "requirement": "Output shows 'Flights DEL'.", "scenario": "Search DEL", "title": "Search DEL", "preconditions": "Open", "steps": ["Fill city DEL", "Click go"], "expected": "Flights DEL", "expected_ui_text": "Flights DEL", "data": "DEL", "suite": "Smoke", "technique": "Positive", "priority": "P1", "severity": "S2"}]}
        plan1 = {"tests": [{"id": "F1", "actions": [
            {"selector": "city", "operation": "fill", "value": "DEL"},
            {"selector": "go", "operation": "click", "value": "-"},
            {"selector": "out", "operation": "expect_text", "value": "Flights DEL"},
        ]}]}

        with patch("backend.intelligence.ask", side_effect=[story1, design1, plan1]):
            assert c.post(f"/api/runs/{rid1}/agents/agent01/run", json={}, headers=hdrs).status_code == 202
            assert _wait_agent(c, rid1, "agent01")["agents"]["agent01"]["status"] == "completed"
            assert c.post(f"/api/runs/{rid1}/agents/agent02/run", json={}, headers=hdrs).status_code == 202
            st2 = _wait_agent(c, rid1, "agent02")
            assert st2["agents"]["agent02"]["status"] == "completed"
            _approve_gate1(c, hdrs, rid1, st2, {"F1": "Flights DEL"})
            r3 = c.post(f"/api/runs/{rid1}/agents/agent03/run", json={}, headers=hdrs)
            assert r3.status_code == 202, r3.get_json()
            st3 = _wait_agent(c, rid1, "agent03", timeout=40.0)
            assert st3["agents"]["agent03"]["status"] == "completed", st3.get("error")
            assert "test_run.py" in st3["automation"]["body"]["files"]

        ap2 = c.post(f"/api/runs/{rid1}/approvals/automation", json={"action": "approved", "revision": st3["automation"]["revision"], "hash": st3["automation"]["hash"]}, headers=hdrs)
        assert ap2.status_code == 200, ap2.get_json()
        r4 = c.post(f"/api/runs/{rid1}/agents/agent04/run", json={}, headers=hdrs)
        assert r4.status_code == 202, r4.get_json()
        st4 = _wait_agent(c, rid1, "agent04", timeout=60.0)
        assert st4["agents"]["agent04"]["status"] == "completed"
        assert st4["attempts"][-1]["results"]["F1"]["status"] == "passed"

        for agent in ("agent05","agent06"):
            assert c.post(f"/api/runs/{rid1}/agents/{agent}/run", json={}, headers=hdrs).status_code == 202
            st = _wait_agent(c, rid1, agent, timeout=120)
            assert st["agents"][agent]["status"] == "completed", st.get("error")

        # 2. Site 2 — verify Java Selenium/TestNG AND Java Cucumber BDD execution directly from URL without manual registration!
        for engine, bdd, expected_file in [
            ("java", False, "src/test/java/ScenarioTest.java"),
            ("java", True, "src/test/resources/features/S1.feature"),
        ]:
            run2 = c.post("/api/runs", json={"name": f"Direct Site 2 bdd={bdd}"}, headers=hdrs).get_json()
            rid2 = run2["run_id"]
            c.patch(f"/api/runs/{rid2}/inputs", json={
                "source_mode": "prompt", "prompt": "Lookup SKU-9 and verify 'Item SKU-9'.",
                "url": url2, "confirmed": True, "engine": engine, "java_bdd": bdd,
            }, headers=hdrs)
            story2 = {"title": "Catalog Lookup", "description": "Check SKU", "acceptance": ["Banner shows 'Item SKU-9'."], "assumptions": [], "scope": "Local"}
            design2 = {"cases": [{"id": "S1", "requirement": "Banner shows 'Item SKU-9'.", "scenario": "Lookup", "title": "Lookup", "preconditions": "Open", "steps": ["Fill sku", "Click find"], "expected": "Item SKU-9", "expected_ui_text": "Item SKU-9", "data": "SKU-9", "suite": "Smoke", "technique": "Positive", "priority": "P1", "severity": "S2"}]}
            plan2 = {"tests": [{"id": "S1", "actions": [
                {"selector": "sku", "operation": "fill", "value": "SKU-9"},
                {"selector": "find", "operation": "click", "value": "-"},
                {"selector": "banner", "operation": "expect_text", "value": "Item SKU-9"},
            ]}]}
            with patch("backend.intelligence.ask", side_effect=[story2, design2, plan2]):
                assert c.post(f"/api/runs/{rid2}/agents/agent01/run", json={}, headers=hdrs).status_code == 202
                _wait_agent(c, rid2, "agent01")
                assert c.post(f"/api/runs/{rid2}/agents/agent02/run", json={}, headers=hdrs).status_code == 202
                st2_b = _wait_agent(c, rid2, "agent02")
                _approve_gate1(c, hdrs, rid2, st2_b, {"S1": "Item SKU-9"})
                assert c.post(f"/api/runs/{rid2}/agents/agent03/run", json={}, headers=hdrs).status_code == 202
                a3 = _wait_agent(c, rid2, "agent03", timeout=40.0)
                assert a3["agents"]["agent03"]["status"] == "completed", a3.get("error")
                assert expected_file in a3["automation"]["body"]["files"]
            script = a3["automation"]
            assert c.post(f"/api/runs/{rid2}/approvals/automation", json={"action":"approved","revision":script["revision"],"hash":script["hash"]}, headers=hdrs).status_code == 200
            assert c.post(f"/api/runs/{rid2}/agents/agent04/run", json={}, headers=hdrs).status_code == 202
            result = _wait_agent(c, rid2, "agent04", timeout=180)
            assert result["agents"]["agent04"]["status"] == "completed", result.get("error")
            assert result["attempts"][-1]["results"]["S1"]["status"] == "passed"
    finally:
        srv1.shutdown()
        srv2.shutdown()


def test_credential_vault_ui_and_direct_url_agent01(client):
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{srv.server_port}"
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(env=auto.safe_env())
            p = b.new_page()
            errs = []
            p.on("pageerror", lambda e: errs.append(str(e)))
            p.goto(origin + "/live", wait_until="networkidle")
            # Renamed sidebar label
            expect(p.locator('[data-side-nav="websites"]')).to_contain_text("Credential Vault")
            p.click('[data-side-nav="websites"]')
            expect(p.locator("h1")).to_contain_text("Credential Vault")
            # Advanced authorization settings are collapsed by default in optional expandable section
            assert not p.locator("#preset0").is_visible()
            p.click("#advanced-scope-settings summary")
            expect(p.locator("#preset0")).to_be_visible()

            # Create run and enter IRCTC Air URL directly in Agent 01 without visiting Vault
            p.click("#new")
            p.fill("#new-run-name", "UI Direct URL Check")
            p.click("#new-run-submit")
            p.wait_for_timeout(500)
            p.fill("#url", "https://www.air.irctc.co.in/")
            expect(p.locator("#scope-review")).to_contain_text("anonymous HTTPS inspection")
            p.fill("#prompt", "Verify IRCTC Air homepage and flight search.")
            p.click("#inputs")
            p.wait_for_selector("#notice:text('Saved')")
            assert not errs
            b.close()
    finally:
        srv.shutdown()


@pytest.mark.parametrize("address", ["127.0.0.1","169.254.169.254","10.0.0.1","::1","224.0.0.1"])
def test_direct_refuses_mixed_dns(address):
    from backend import direct_access as access
    answers = [(0,0,0,"",(ip,443)) for ip in ("8.8.8.8", address)]
    with patch.object(access,"getproxies",return_value={}), patch.object(access.socket,"getaddrinfo",return_value=answers):
        with pytest.raises(db.Problem, match="advanced access"):
            access.public_address(access.urlsplit("https://example.org/"))


def test_anonymous_browser_contract(client):
    from backend import direct_access as access
    from unittest.mock import MagicMock
    url = "https://example.org/"
    site = reg.ensure_website_record(url)
    r = dict(inputs=dict(website_id=site["id"],url=url,confirmed=True), documents=dict(hash="abc"))
    with pytest.raises(db.Problem,match="advanced access"):
        access.for_run(dict(r, inputs=dict(r["inputs"],website_id="a"*32)),url)
    conn = MagicMock()
    response = conn.getresponse.return_value
    response.status = 200
    response.getheader.side_effect = lambda name, default=None: "text/html" if name == "Content-Type" else default
    response.read.return_value = b'<h1>Welcome</h1><input id="search"><input type="password" id="private">'
    with patch.object(access,"public_address",return_value="8.8.8.8"), patch.object(access,"robots"), patch.object(access.http.client,"HTTPSConnection",return_value=conn), patch.object(db,"eligible") as gate:
        policy = web_access.consent(r,auto_local=True)
        gate.assert_called_with(r,3)
        assert web_access.consent(r,auto_local=True) == policy
        assert auto.execution_url(r) == url
        assert conn.request.call_count == 1
        assert "fill" in policy["controls"]["search"][1]
        assert "private" not in policy["controls"]
        assert "scope_revision" not in policy and "login" not in policy
        assert policy["routes"] == [dict(method="GET",path="/",resource="document")]
        assert auto.inspect(r)
        with db.connection() as cx:
            cx.execute("UPDATE profiles SET body=json_set(body,'$.revoked',1) WHERE kind='website_scope'")
        with pytest.raises(db.Problem,match="advanced access"):
            auto.execution_url(r)


def test_rendered_alias_schema_and_asset_filter():
    from backend import intelligence as ai, direct_access as access
    data = dict(scoped=True, dom=[dict(selector="fromField"), dict(selector="toField")])
    schema = ai.response_schema(ai.Plan, data)
    assert schema["$defs"]["Action"]["properties"]["selector"]["enum"] == ["fromField","toField"]
    assert "enum" not in ai.Plan.model_json_schema()["$defs"]["Action"]["properties"]["selector"]
    assert access.public_asset("/assets/main.123.js?v=1.20.3", "script")
    assert access.public_asset("/style.css?version=2026-12", "stylesheet")
    for path in ("/index.js?token=abc", "/index.js?v=1&other=abc", "/api?v=1", "/index.css?v=2"):
        assert not access.public_asset(path, "script")
    detail = diagnostics.capture(db.Problem("Use a unique observed selector"), {}, "agent03")
    assert detail["code"] == "unobserved_control"


def test_initial_api_reads_never_forward_and_action_dependency_blocks():
    from backend.web_policy import WebRelay
    from unittest.mock import MagicMock
    url = "https://example.org/"
    policy = dict(website_id="a"*32, reference="DIRECT-READ-ONLY", mode="external_read_only",
                  expires=int(time.time())+120, limit=20, interval_ms=1500, ip="8.8.8.8",
                  routes=[dict(method="GET",path="/",resource="document")],
                  controls={"q":["#q",["fill"]]}, views={"/":"q"})
    relay = WebRelay(url, policy, None, True)
    route = MagicMock()
    q = route.request
    q.url, q.method, q.resource_type, q.redirected_from = url+"api", "GET", "xhr", None
    with patch("backend.web_policy.http.client.HTTPSConnection") as conn:
        relay.handle(route)
        assert not relay.block and route.abort.called
        relay.interacted = True
        relay.handle(route)
        assert relay.block == "scope_denied"
        conn.assert_not_called()
