"""Focused regression tests proving AEROTEST OPS is a generic, dynamic, website-independent
automation framework (zero hardcoded target website logic)."""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from flask import Flask, make_response, request
from werkzeug.serving import make_server

from isolated_host import app as aero_app
from backend import automation, db, execution, website_registry as wr
from backend.web_policy import check_policy


def _start_app(flask_app):
    srv = make_server("127.0.0.1", 0, flask_app, threaded=True)
    port = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def _make_site_a():
    """Distinct Synthetic Website A: Enterprise Helpdesk Portal with dropdown, modal, iframe, popup tab, dialog."""
    a = Flask("synth_portal_a")

    @a.get("/portal")
    def portal():
        return """<!doctype html><html><head><meta charset="utf-8"><title>Generic Portal A</title></head><body>
        <h1>Enterprise Portal A</h1>
        <input id="ticketQuery" aria-label="Ticket query">
        <select id="categorySel"><option value="ops">Operations</option><option value="qa">Quality</option></select>
        <button id="searchBtn">Search</button>
        <output id="resultBanner">Ready</output>
        <button id="openModalBtn">Open Modal</button>
        <div id="infoModal" role="dialog" hidden>Policy Modal Visible</div>
        <button id="openTabBtn">Open Detail Tab</button>
        <button id="dismissBtn">Discard Draft</button>
        <iframe id="statusFrame" src="/portal/embed"></iframe>
        <script src="/portal/app.js"></script>
        </body></html>"""

    @a.get("/portal/app.js")
    def portal_js():
        resp = make_response("""
        document.getElementById('searchBtn').addEventListener('click', () => {
          document.getElementById('resultBanner').textContent = 'Matched ' + document.getElementById('categorySel').value + ':' + document.getElementById('ticketQuery').value;
        });
        document.getElementById('openModalBtn').addEventListener('click', () => {
          document.getElementById('infoModal').hidden = false;
        });
        document.getElementById('openTabBtn').addEventListener('click', () => { window.open('/portal/detail', '_blank'); });
        document.getElementById('dismissBtn').addEventListener('click', () => { window.confirm('Discard draft?'); });
        """)
        resp.headers["Content-Type"] = "application/javascript"
        return resp

    @a.get("/portal/embed")
    def embed():
        return "<!doctype html><html><body>Embedded Frame Healthy</body></html>"

    @a.get("/portal/detail")
    def detail():
        return "<!doctype html><html><body><h2 id='detailHead'>Ticket Detail View</h2></body></html>"

    return a


def _make_site_b():
    """Distinct Synthetic Website B: Authenticated State-Changing Staging App."""
    b = Flask("synth_staging_b")

    @b.get("/app")
    def login_page():
        return """<!doctype html><html><body>
        <form method="post" action="/app/login">
          <input id="userField" name="username">
          <input id="passField" name="password" type="password">
          <button id="loginBtn" type="submit">Sign In</button>
        </form>
        </body></html>"""

    @b.post("/app/login")
    def do_login():
        if request.form.get("username") == "qa_user" and request.form.get("password") == "SynthPass!99":
            resp = make_response("", 303)
            resp.headers["Location"] = "/app/dashboard"
            resp.set_cookie("staging_sid", "sess_token_1234567890abcdef", httponly=True, path="/")
            return resp
        return "Denied", 401

    @b.get("/app/dashboard")
    def dash():
        if request.cookies.get("staging_sid") != "sess_token_1234567890abcdef":
            return "Unauthorized", 401
        return """<!doctype html><html><body>
        <h2 id="dashTitle">Authenticated Staging Dashboard</h2>
        <button id="promoteChangeBtn">Apply Change</button>
        <output id="applyOut">Idle</output>
        <script src="/app/dash.js"></script>
        </body></html>"""

    @b.get("/app/dash.js")
    def dash_js():
        resp = make_response("""
        document.getElementById('promoteChangeBtn').addEventListener('click', () => {
          if (confirm('Confirm synthetic change?')) {
            fetch('/app/apply', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({action:'promote'})})
              .then(r => r.json()).then(d => { document.getElementById('applyOut').textContent = d.result; });
          }
        });
        """)
        resp.headers["Content-Type"] = "application/javascript"
        return resp

    @b.post("/app/apply")
    def do_apply():
        if request.cookies.get("staging_sid") != "sess_token_1234567890abcdef":
            return "Unauthorized", 401
        data = request.get_json(silent=True) or {}
        if data.get("action") == "promote":
            return {"result": "Promoted OK"}
        return {"result": "Rejected"}, 400

    return b


def _make_site_c_captcha():
    """Distinct Synthetic Website C: CAPTCHA-protected site (must be refused, never bypassed)."""
    c = Flask("synth_captcha_c")

    @c.get("/protected")
    def protected():
        return "<!doctype html><html><body><h1>Please verify you are human (CAPTCHA)</h1></body></html>"

    return c


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB", tmp_path / "generic_web.db")
    monkeypatch.setattr(db, "FILES", tmp_path / "files")
    monkeypatch.setattr(execution, "FILES", tmp_path / "files")
    monkeypatch.setattr(db, "AGENT_LOGS", tmp_path / "agent_logs")
    monkeypatch.delenv("AEROTEST_TARGETS", raising=False)
    monkeypatch.delenv("AEROTEST_OWNER_SCOPES", raising=False)
    db.FILES.mkdir(parents=True, exist_ok=True)
    db.AGENT_LOGS.mkdir(parents=True, exist_ok=True)
    db.initialize()
    client = aero_app.test_client()
    csrf = client.get("/api/session").get_json()["csrf"]
    return client, {"X-CSRF-Token": csrf}


def test_dynamic_localhost_autodiscovery_iframe_popup_modal_dialog_and_3_engines(isolated_env):
    """Prove arbitrary user-provided http://localhost:<port>/portal works dynamically across all 3 engines."""
    client, hdr = isolated_env
    srv, port = _start_app(_make_site_a())
    try:
        url = f"http://localhost:{port}/portal"
        # 1. Register arbitrary localhost website dynamically (zero code edits, zero .env edits)
        reg = client.post("/api/website-scopes", json={"action": "register", "name": "Portal A", "url": url}, headers=hdr)
        assert reg.status_code == 200, reg.get_data(as_text=True)
        prof = reg.get_json()
        wid = prof["policy"]["website_id"]

        # 2. Auto-discover local DOM routes & controls dynamically
        auto = client.post("/api/website-scopes", json={"action": "autodiscover", "website_id": wid, "approval": prof["approval"]}, headers=hdr)
        assert auto.status_code == 200, auto.get_data(as_text=True)
        draft = auto.get_json()["policy"]
        assert any(r["path"] == "/portal" for r in draft["routes"])
        assert any(r["path"] == "/portal/embed" for r in draft["routes"])
        assert "ticketQuery" in draft["controls"] and "statusFrame" in draft["controls"]

        # Add the detail tab route & control so popup + return_tab is tested too
        draft["routes"].append({"method": "GET", "path": "/portal/detail", "resource": "document"})
        draft["controls"]["detailHead"] = ["#detailHead", ["expect_text", "wait_visible"]]

        # 3. Save & activate via local_operator (zero Ed25519 needed for loopback)
        saved = client.post("/api/website-scopes", json={"action": "save", "website_id": wid, "approval": prof["approval"], "policy": draft}, headers=hdr).get_json()
        act = client.post("/api/website-scopes", json={"action": "activate", "website_id": wid, "approval": saved["approval"], "local_operator": True}, headers=hdr)
        assert act.status_code == 200 and act.get_json()["active"] is True

        # 4. Run live DOM inspection through automation.inspect() and dynamically generate all 3 engines!
        from backend.web_access import policy_for
        active_pol = policy_for(url)
        scope_digest = db.digest(active_pol)
        r = db.new_run("Dynamic Portal A Run", {
            "url": url, "website_id": wid, "confirmed": True, "scope_digest": scope_digest, "engine": "python",
        })
        r["story"]["body"] = {"acceptance": ["R1", "R2", "R3"]}
        r["agents"]["agent01"]["status"] = "completed"
        r["agents"]["agent02"]["status"] = "completed"
        db.revise(r, "documents", {
            "cases": [
                {"id": "TC-A1", "title": "Dynamic search dropdown modal", "requirement": "R1", "scenario": "S1", "priority": "P1", "severity": "S2", "suite": "Smoke", "technique": "Positive", "expected": "Matched qa:INC-42"},
                {"id": "TC-A2", "title": "Embedded iframe assertion", "requirement": "R2", "scenario": "S2", "priority": "P1", "severity": "S2", "suite": "Smoke", "technique": "Positive", "expected": "Embedded Frame Healthy"},
                {"id": "TC-A3", "title": "Popup tab and native dialog", "requirement": "R3", "scenario": "S3", "priority": "P1", "severity": "S2", "suite": "Smoke", "technique": "Positive", "expected": "Ready"},
            ]
        })
        r["approvals"]["documents"] = {"status": "approved", "revision": r["documents"]["revision"], "hash": r["documents"]["hash"]}
        dom = automation.inspect(r)
        dom_selectors = {d["selector"] for d in dom}
        assert {"ticketQuery", "categorySel", "searchBtn", "resultBanner", "openModalBtn", "infoModal", "openTabBtn", "dismissBtn", "statusFrame"} <= dom_selectors

        plan = {
            "tests": [
                {"id": "TC-A1", "actions": [
                    {"operation": "fill", "selector": "ticketQuery", "value": "INC-42"},
                    {"operation": "select", "selector": "categorySel", "value": "qa"},
                    {"operation": "click", "selector": "searchBtn", "value": "-"},
                    {"operation": "click", "selector": "openModalBtn", "value": "-"},
                    {"operation": "wait_visible", "selector": "infoModal", "value": "-"},
                    {"operation": "expect_text", "selector": "resultBanner", "value": "Matched qa:INC-42"},
                ]},
                {"id": "TC-A2", "actions": [
                    {"operation": "frame_expect_text", "selector": "statusFrame", "value": "Embedded Frame Healthy"},
                ]},
                {"id": "TC-A3", "actions": [
                    {"operation": "click_popup", "selector": "openTabBtn", "value": "-"},
                    {"operation": "return_tab", "selector": "resultBanner", "value": "-"},
                    {"operation": "click_dismiss", "selector": "dismissBtn", "value": "-"},
                    {"operation": "expect_text", "selector": "resultBanner", "value": "Ready"},
                ]},
            ]
        }
        # Python Playwright project + real execution!
        py_proj = automation.project(r, plan, dom)
        work = db.FILES / r["run_id"] / "py_run"
        automation.write_files(py_proj["files"], work)
        (work / "config.json").write_text(json.dumps(automation.config(r)), encoding="utf-8")
        env = dict(automation.safe_env(), AEROTEST_SESSION_PERMIT=str(wr.permit(active_pol)))
        res = subprocess.run([sys.executable, "-m", "pytest", "-s", "-q", "test_run.py"], cwd=work, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        assert res.returncode == 0 and "3 passed" in (res.stdout or ""), (res.stdout or "") + (res.stderr or "")

        # Java Selenium/TestNG + Java Cucumber BDD dynamic generation verified too!
        r["inputs"]["engine"] = "java"
        r["inputs"]["java_bdd"] = False
        java_proj = automation.project(r, plan, dom)
        assert "assertFrame(" in java_proj["files"][automation.JAVA]
        assert "openPopup(" in java_proj["files"][automation.JAVA]

        r["inputs"]["java_bdd"] = True
        bdd_proj = automation.project(r, plan, dom)
        assert "src/test/resources/features/TC-A1.feature" in bdd_proj["files"]
        assert "src/test/resources/features/TC-A2.feature" in bdd_proj["files"]
        assert "Then reviewed frame matches assertion" in bdd_proj["files"]["src/test/resources/features/TC-A2.feature"]
    finally:
        srv.shutdown()


def test_dynamic_staging_authenticated_vault_login_and_approved_state_change(isolated_env, monkeypatch):
    """Prove a second distinct website with encrypted Vault login + approved POST state change executes cleanly."""
    from cryptography.fernet import Fernet
    monkeypatch.setenv("AEROTEST_VAULT_KEY", Fernet.generate_key().decode())
    client, hdr = isolated_env
    srv, port = _start_app(_make_site_b())
    try:
        url = f"http://127.0.0.1:{port}/app"
        prof = client.post("/api/website-scopes", json={"action": "register", "name": "Staging App B", "url": url}, headers=hdr).get_json()
        wid = prof["policy"]["website_id"]

        # Store credential securely in encrypted vault
        cred_resp = client.post("/api/credentials", json={
            "website_id": wid, "name": "QA Staging Account",
            "account": "qa_user", "secret_value": "SynthPass!99",
        }, headers=hdr)
        assert cred_resp.status_code == 200, cred_resp.get_data(as_text=True)
        cred_id = cred_resp.get_json()["id"]

        policy = {
            "website_id": wid,
            "mode": "authenticated",
            "reference": "STAGING-AUTH-01",
            "expires": int(time.time()) + 86400,
            "limit": 50,
            "interval_ms": 0,
            "routes": [
                {"method": "GET", "path": "/app", "resource": "document"},
                {"method": "POST", "path": "/app/login", "resource": "document", "purpose": "login", "trigger": "loginBtn", "format": "form", "bodies": [{}]},
                {"method": "GET", "path": "/app/dashboard", "resource": "document"},
                {"method": "GET", "path": "/app/dash.js", "resource": "script"},
                {"method": "POST", "path": "/app/apply", "resource": "fetch", "purpose": "submit", "trigger": "promoteChangeBtn", "format": "json", "bodies": [{"action": "promote"}]},
            ],
            "controls": {
                "loginBtn": ["#loginBtn", ["vault_login"]],
                "dashTitle": ["#dashTitle", ["expect_text", "wait_visible"]],
                "promoteChangeBtn": ["#promoteChangeBtn", ["click_accept"]],
                "applyOut": ["#applyOut", ["expect_text"]],
            },
            "views": {"/app": "loginBtn", "/app/dashboard": "dashTitle"},
            "login": {
                "path": "/app/login", "submit": "loginBtn", "credential_ref": cred_id,
                "fields": {"username": "#userField", "password": "#passField"},
                "cookie": "staging_sid", "success": "/app/dashboard",
            },
        }
        # Save & activate authenticated local staging scope without Ed25519 keys, then execute vault_login + approved state change!
        saved = client.post("/api/website-scopes", json={"action": "save", "website_id": wid, "approval": prof["approval"], "policy": policy}, headers=hdr).get_json()
        act = client.post("/api/website-scopes", json={"action": "activate", "website_id": wid, "approval": saved["approval"], "local_operator": True}, headers=hdr)
        assert act.status_code == 200 and act.get_json()["active"] is True

        from backend.web_access import policy_for
        active_pol = policy_for(url)
        r = db.new_run("Authenticated Staging App B", {
            "url": url, "website_id": wid, "confirmed": True, "scope_digest": db.digest(active_pol), "engine": "python",
        })
        r["story"]["body"] = {"acceptance": ["R1"]}
        r["agents"]["agent01"]["status"] = "completed"
        r["agents"]["agent02"]["status"] = "completed"
        db.revise(r, "documents", {
            "cases": [{"id": "TC-B1", "title": "Vault login and approved state change", "requirement": "R1", "scenario": "S1",
                       "priority": "P0", "severity": "S1", "suite": "Smoke", "technique": "Positive", "expected": "Promoted OK"}]
        })
        r["approvals"]["documents"] = {"status": "approved", "revision": r["documents"]["revision"], "hash": r["documents"]["hash"]}
        dom = automation.inspect(r)
        plan = {"tests": [{"id": "TC-B1", "actions": [
            {"operation": "vault_login", "selector": "loginBtn", "value": "-"},
            {"operation": "wait_visible", "selector": "dashTitle", "value": "-"},
            {"operation": "click_accept", "selector": "promoteChangeBtn", "value": "Confirm synthetic change?"},
            {"operation": "expect_text", "selector": "applyOut", "value": "Promoted OK"},
        ]}]}
        py_proj = automation.project(r, plan, dom)
        work = db.FILES / r["run_id"] / "py_auth_run"
        automation.write_files(py_proj["files"], work)
        (work / "config.json").write_text(json.dumps(automation.config(r)), encoding="utf-8")
        # Ensure plaintext secret never appears in generated script or bindings!
        for fname, content in py_proj["files"].items():
            assert "SynthPass!99" not in content, f"Secret leaked into {fname}!"
        env = dict(automation.safe_env(), AEROTEST_SESSION_PERMIT=str(wr.permit(active_pol)))
        res = subprocess.run(
            [sys.executable, "-m", "pytest", "-s", "-q", "test_run.py"],
            cwd=work, env=env,
            input=json.dumps({"username": "qa_user", "password": "SynthPass!99"}) + "\n",
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        assert res.returncode == 0 and "1 passed" in (res.stdout or ""), (res.stdout or "") + (res.stderr or "")
        assert "SynthPass!99" not in (res.stdout or "") and "SynthPass!99" not in (res.stderr or "")
    finally:
        srv.shutdown()


def test_captcha_refusal_and_https_staging_and_ssrf_boundaries(isolated_env):
    """Prove CAPTCHA pages are strictly refused, custom HTTPS staging ports/private IPs work in QA mode, and SSRF is blocked."""
    client, hdr = isolated_env
    srv, port = _start_app(_make_site_c_captcha())
    try:
        url = f"http://127.0.0.1:{port}/protected"
        prof = client.post("/api/website-scopes", json={"action": "register", "name": "Captcha Site C", "url": url}, headers=hdr).get_json()
        wid = prof["policy"]["website_id"]
        res = client.post("/api/website-scopes", json={"action": "autodiscover", "website_id": wid, "approval": prof["approval"]}, headers=hdr)
        assert res.status_code == 403 and "captcha" in res.get_json()["message"].lower()
    finally:
        srv.shutdown()

    # Custom HTTPS staging port + RFC1918 private IP allowed in qa mode
    wid_hex = "a" * 32
    staging_url = "https://staging.corp.example:8443/portal"
    wr.validate_entry(staging_url)
    qa_policy = {
        "website_id": wid_hex, "mode": "qa", "reference": "INTERNAL-QA-1", "expires": int(time.time()) + 86400,
        "ip": "10.20.30.40", "limit": 20, "interval_ms": 500,
        "routes": [{"method": "GET", "path": "/portal", "resource": "document"}],
        "controls": {"hdr": ["#hdr", ["expect_text"]]}, "views": {"/portal": "hdr"},
    }
    check_policy(staging_url, qa_policy)

    # Cloud metadata SSRF (169.254.169.254), loopback (127.0.0.1), and private IP in external_read_only MUST be rejected!
    for bad_mode, bad_ip in (("qa", "169.254.169.254"), ("qa", "127.0.0.1"), ("external_read_only", "10.20.30.40")):
        with pytest.raises(ValueError):
            check_policy(staging_url, {**qa_policy, "mode": bad_mode, "ip": bad_ip})
