"""Focused end-to-end verification for final completion features (Phases 2-7).

Covers:
1. New structured assertions (enabled, disabled, url_exact, url_contains, date_after, date_before)
   executed in Chromium against clearly labeled local synthetic IRCTC/Flipkart/Amazon fixtures.
2. Local operator loopback website activation (no .env / no Ed25519 keys) + HTTPS boundary enforcement.
3. Pure-Python wireless Android Device Manager, pairing hygiene, hierarchy redaction,
   designated synthetic notification filtering, and Zero-Debugging Companion auth/revocation.
4. Independent local SQLite & JUnit subprocess reconciliation + discrepancy detection.
5. Simplified Windows DPAPI local credential vault + synthetic login verification.
6. Expanded Gmail 10 templates and offline Extent/Allure/Cases/Log attachments.
"""
import io
import json
import os
import sqlite3
import sys
import threading
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from isolated_host import app
from backend import (
    assertions,
    automation,
    center,
    db,
    independent_reconcile as rec,
    integrations,
    local_vault,
    mobile_companion as comp,
    mobile_wireless as mob,
    personal_mail as pm,
    website_registry as reg,
)
from fixtures.web_fixtures import fixture_app, _SYNTH_USER, _SYNTH_PASS


@pytest.fixture
def env_ctx(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB", tmp_path / "test.db")
    monkeypatch.setattr(db, "FILES", tmp_path / "files")
    monkeypatch.delenv("AEROTEST_VAULT_KEY", raising=False)
    monkeypatch.delenv("AEROTEST_TARGETS", raising=False)
    monkeypatch.delenv("AEROTEST_VALIDATION_DB", raising=False)
    monkeypatch.delenv("AEROTEST_JUNIT_DIR", raising=False)
    db.initialize()
    c = app.test_client()
    csrf = c.get("/api/session").json["csrf"]
    yield c, {"X-CSRF-Token": csrf}, tmp_path


@pytest.fixture(scope="module")
def synth_server():
    srv = make_server("127.0.0.1", 0, fixture_app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_generalized_assertions_and_local_fixtures(synth_server):
    oracle_js = (Path(db.ROOT) / "backend/oracle.js").read_text(encoding="utf-8-sig")
    # Validate Oracle schema & assertions validation for all 6 new kinds
    case = dict(
        id="TC_FLIGHT_01",
        requirement="Check flight date and controls",
        expected="Flight results displayed",
        assertions=[
            dict(kind="url_contains", target="Flight URL", value="/irctc/"),
            dict(kind="disabled", target="Return date in one-way"),
            dict(kind="enabled", target="Search button"),
            dict(kind="date_after", target="Departure date", value="today", source="value"),
            dict(kind="date_before", target="Departure date", value="today+30d", source="value"),
            dict(kind="ascending", target="Sorted prices"),
        ],
    )
    assert len(assertions.validate_oracles(case)) == 6

    with sync_playwright() as pw:
        browser = pw.chromium.launch(env=automation.safe_env())
        page = browser.new_page(service_workers="block")
        page.set_default_timeout(10000)

        # 1. Local Synthetic IRCTC Flight Search Fixture
        page.goto(synth_server + "/irctc/")
        assert page.evaluate(oracle_js, ["body", dict(kind="url_contains", value="/irctc/"), {}])["ok"]
        assert page.evaluate(oracle_js, ["#return-date", dict(kind="disabled"), {}])["ok"]
        assert page.evaluate(oracle_js, ["#search-flights", dict(kind="enabled"), {}])["ok"]
        assert page.evaluate(oracle_js, ["#depart-date", dict(kind="date_after", value="today", source="value"), {}])["ok"]
        assert page.evaluate(oracle_js, ["#depart-date", dict(kind="date_before", value="today+30d", source="value"), {}])["ok"]
        page.click("#mode-roundtrip")
        assert page.evaluate(oracle_js, ["#return-date", dict(kind="enabled"), {}])["ok"]
        page.click("#search-flights")
        assert page.evaluate(oracle_js, [".flight-card", dict(kind="count", value="3"), {}])["ok"]
        page.click("#sort-price-asc")
        assert page.evaluate(oracle_js, [".flight-price", dict(kind="ascending"), {}])["ok"]
        page.click("#sort-price-desc")
        assert page.evaluate(oracle_js, [".flight-price", dict(kind="descending"), {}])["ok"]
        page.locator(".select-fare").first.click()
        assert page.evaluate(oracle_js, ["#login-modal", dict(kind="modal"), {}])["ok"]
        page.click("#close-login-modal")

        # 2. Local Synthetic Flipkart Fixture
        page.goto(synth_server + "/flipkart/")
        page.click("#close-popup")
        page.fill("#search-input", "mouse")
        assert page.evaluate(oracle_js, [".suggestion", dict(kind="visible"), {}])["ok"]
        page.click("#search-btn")
        assert page.evaluate(oracle_js, [".product-card", dict(kind="count", value="3"), {}])["ok"]
        page.select_option("#brand-filter", "LogiSynth")
        assert page.evaluate(oracle_js, [".product-card", dict(kind="count", value="2"), {}])["ok"]
        page.click("#sort-low")
        assert page.evaluate(oracle_js, [".product-price", dict(kind="ascending"), {}])["ok"]
        with page.expect_popup() as pop:
            page.locator(".product-link").first.click()
        p2 = pop.value
        assert p2.locator("#stock-status").inner_text() == "In Stock"
        p2.close()
        page.fill("#search-input", "nonexistentxyz")
        page.click("#search-btn")
        assert page.locator("#result-summary").inner_text() == "No products found"

        # 3. Local Synthetic Amazon India Fixture
        page.goto(synth_server + "/amazon/")
        page.fill("#amz-search", "water bottle")
        page.click("#amz-go")
        page.select_option("#material-filter", "Steel")
        page.click("#amz-sort-asc")
        assert page.evaluate(oracle_js, [".amz-price", dict(kind="ascending"), {}])["ok"]
        page.locator(".amz-title").first.click()
        assert page.locator("#dp-availability").inner_text() == "In Stock"
        browser.close()


def test_local_operator_website_activation_and_https_boundary(env_ctx):
    c, headers, _ = env_ctx
    local_url = "http://127.0.0.1:5198/"
    r1 = c.post("/api/website-scopes", headers=headers, json=dict(action="register", name="LocalSynth", url=local_url)).json
    wid = r1["policy"]["website_id"]
    pol = dict(
        website_id=wid, mode="local", reference="local-op", expires=int(time.time()) + 3600,
        limit=40, interval_ms=0,
        routes=[dict(method="GET", path="/", resource="document")],
        controls=dict(ready=["#main", ["wait_visible"]]),
        views={"/": "ready"},
    )
    saved = c.post("/api/website-scopes", headers=headers, json=dict(action="save", website_id=wid, approval=r1["approval"], policy=pol)).json
    assert saved["local_operator"] is True
    activated = c.post("/api/website-scopes", headers=headers, json=dict(action="activate", website_id=wid, approval=saved["approval"], local_operator=True)).json
    assert activated["active"] is True
    assert db.target(local_url) == local_url

    # External HTTPS must NEVER allow local_operator shortcut
    r2 = c.post("/api/website-scopes", headers=headers, json=dict(action="register", name="Ext", url="https://example.test/")).json
    ewid = r2["policy"]["website_id"]
    epol = dict(
        website_id=ewid, mode="external_read_only", reference="ext-ref", expires=int(time.time()) + 3600,
        ip="93.184.216.34", limit=10, interval_ms=1500,
        routes=[dict(method="GET", path="/", resource="document")],
        controls=dict(ready=["#main", ["wait_visible"]]),
        views={"/": "ready"},
    )
    esaved = c.post("/api/website-scopes", headers=headers, json=dict(action="save", website_id=ewid, approval=r2["approval"], policy=epol)).json
    assert esaved["local_operator"] is False
    deny = c.post("/api/website-scopes", headers=headers, json=dict(action="activate", website_id=ewid, approval=esaved["approval"], local_operator=True))
    assert deny.status_code == 403


def test_wireless_android_manager_notifications_and_companion(env_ctx):
    c, headers, _ = env_ctx
    # Public IP must be rejected
    bad = c.post("/api/mobile/devices", headers=headers, json=dict(name="Pub", host="8.8.8.8", port=5555))
    assert bad.status_code == 403

    # Register LAN device
    dev = c.post("/api/mobile/devices", headers=headers, json=dict(name="Pixel QA", host="192.168.1.44", port=41234)).json
    assert dev["active"] is True

    # Pairing code must NEVER be stored or echoed
    with patch.object(mob, "_adb_run", return_value=(0, "Successfully paired to 192.168.1.44:37111", "")):
        paired = c.post(f"/api/mobile/devices/{dev['id']}/pair", headers=headers, json=dict(pair_port=37111, pairing_code="654321"))
        assert paired.status_code == 200
        assert "654321" not in paired.get_data(as_text=True)
        assert "654321" not in json.dumps(mob._get_device(dev["id"]))

    # Connect + metadata refresh
    def fake_adb(args, **kw):
        if args[0] == "connect":
            return 0, "connected to 192.168.1.44:41234", ""
        if "get-state" in args:
            return 0, "device", ""
        if "wm" in args:
            return 0, "Physical size: 1080x2400", ""
        if "dumpsys" in args:
            return 0, (
                "NotificationRecord(0x1 pkg=com.bank.app key=k0 postTime=1000)\n"
                "  android.title=String (Bank OTP)\n"
                "  android.text=String (Your OTP is 987654)\n"
                "NotificationRecord(0x2 pkg=com.google.android.gm key=k1 postTime=2000)\n"
                "  android.title=String (AEROTEST OPS · AEROTEST-SYNC-99AA)\n"
                "  android.text=String (Synthetic marker AEROTEST-SYNC-99AA arrived)\n"
            ), ""
        return 0, "Google", ""

    with patch.object(mob, "_adb_run", side_effect=fake_adb):
        conn = c.post(f"/api/mobile/devices/{dev['id']}/connect", headers=headers, json={}).json
        assert conn["status"] == "connected" and conn["resolution"] == "1080x2400"

        # Designated synthetic notification check ignores Bank OTP completely!
        ver = c.post("/api/mobile/notifications/verify", headers=headers, json=dict(
            package="com.google.android.gm", correlation_id="AEROTEST-SYNC-99AA", timeout=3, sent_at=time.time() - 1
        )).json
        assert ver["status"] == "passed" and ver["received"] is True and ver["count"] == 1
        assert "987654" not in json.dumps(ver) and "Bank OTP" not in json.dumps(ver)
        rep = c.get(f"/api/mobile/reports/{ver['id']}")
        assert rep.status_code == 200 and "AEROTEST-SYNC-99AA" in rep.get_data(as_text=True)

    # Hierarchy redaction strips OTP/password text
    xml = '<hierarchy><node resource-id="com.app:id/btn" text="Submit" clickable="true"/><node text="OTP 445566" password="false"/></hierarchy>'
    locs = mob._extract_hierarchy_locators(xml)
    assert any(x["resource_id"] == "com.app:id/btn" for x in locs)
    assert all("445566" not in x["text"] for x in locs)

    # Zero-Debugging Companion registration, auth, disable, revoke
    reg_comp = c.post("/api/mobile/companion/devices", headers=headers, json=dict(name="Phone NoDebug", expected_marker="AEROTEST-COMP-1")).json
    cid = reg_comp["device"]["id"]
    tok = reg_comp["one_time_token"]
    assert tok.startswith("atc_") and "token_hash" not in reg_comp["device"]
    # Unauthenticated rejected
    assert c.post("/api/mobile/companion/report", headers=headers, json=dict(device_id=cid, package="com.google.android.gm", marker="AEROTEST-COMP-1")).status_code == 401
    # Authenticated designated marker succeeds
    ok = c.post("/api/mobile/companion/report", headers={**headers, "Authorization": f"Bearer {tok}"},
                json=dict(device_id=cid, package="com.google.android.gm", marker="AEROTEST-COMP-1"))
    assert ok.status_code == 201 and ok.json["matched"] is True
    # Revoke permanently blocks
    c.post(f"/api/mobile/companion/devices/{cid}/revoke", headers=headers, json={})
    assert c.post("/api/mobile/companion/report", headers={**headers, "Authorization": f"Bearer {tok}"},
                  json=dict(device_id=cid, package="com.google.android.gm", marker="AEROTEST-COMP-1")).status_code == 403


@pytest.mark.parametrize("hostname", ["127.0.0.1", "localhost"])
def test_independent_reconciliation_subprocess_and_discrepancies(env_ctx, hostname):
    c, headers, tmp = env_ctx
    # Start local quantity fixture on ephemeral port
    from fixture_site import fixture as qty_app
    srv = make_server("127.0.0.1", 0, qty_app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://{hostname}:{srv.server_port}/"
    try:
        r = db.new_run("Indep Check", dict(source_mode="prompt", engine="python", url=url, confirmed=True, prompt="Check qty"))
        aid = db.uid()
        r["attempts"] = [dict(
            id=aid, status="completed", config=dict(url=url),
            cases=[
                dict(id="TC01", data="2", expected="Accepted", expected_ui_text="Accepted"),
                dict(id="TC02", data="abc", expected="Rejected", expected_ui_text="Rejected"),
            ],
            results={"TC01": dict(status="passed"), "TC02": dict(status="passed")},
            bindings={},
        )]
        db.save(r, "test.seed")
        res = c.post("/api/reconcile/run-independent", headers=headers, json=dict(run_id=r["run_id"], attempt_id=aid)).json
        assert res["overall"] == "Verified"
        assert res["sqlite"]["status"] == "Verified" and res["junit"]["status"] == "Verified"
        assert res["mysql"]["optional"] is True

        # Discrepancy detection: missing, extra, mismatch, duplicate
        disc = rec._reconcile_rows({"TC01": "passed", "TC02": "passed"}, [("TC01", "failed"), ("TC01", "failed"), ("TC99", "passed")], "SQLite")
        assert disc["status"] == "Mismatch"
        assert disc["missing"] == ["TC02"]
        assert disc["extra"] == ["TC99"]
        assert disc["duplicates"] == ["TC01"]
        assert len(disc["mismatches"]) == 1
    finally:
        srv.shutdown()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DPAPI test")
def test_dpapi_local_vault_and_synthetic_login(env_ctx, synth_server):
    c, headers, tmp = env_ctx
    st0 = c.get("/api/vault/status").json
    assert st0["ready"] is False
    st1 = c.post("/api/vault/init-local", headers=headers, json={}).json
    assert st1["ready"] is True and st1["mode"] == "windows_dpapi"
    blob = (tmp / "local-vault.dpapi").read_bytes()
    # Plaintext Fernet key is never stored on disk
    assert local_vault.get_vault_key() not in blob

    # Register synthetic login site and store + replace credential
    reg_site = c.post("/api/website-scopes", headers=headers, json=dict(action="register", name="SynthLogin", url=synth_server + "/login/")).json
    wid = reg_site["policy"]["website_id"]
    cred = c.post("/api/credentials", headers=headers, json=dict(name="QA User", website_id=wid, account=_SYNTH_USER, secret_value="OldPass")).json
    assert cred["secret_masked"] == "********" and "OldPass" not in json.dumps(cred)
    replaced = c.put(f"/api/credentials/{cred['id']}", headers=headers, json=dict(name="QA User", website_id=wid, account=_SYNTH_USER, secret_value=_SYNTH_PASS)).json
    assert replaced["id"] == cred["id"] and _SYNTH_PASS not in json.dumps(replaced)

    # Verify authenticated login against local synthetic login fixture
    with sync_playwright() as pw:
        b = pw.chromium.launch(env=automation.safe_env())
        p = b.new_page(service_workers="block")
        p.goto(synth_server + "/login/")
        p.fill("#username", _SYNTH_USER)
        p.fill("#password", _SYNTH_PASS)
        p.click("#login-submit")
        p.wait_for_url("**/login/dashboard")
        assert p.locator("#session-state").inner_text() == "Signed In"
        b.close()


def test_gmail_ten_templates_and_attachments(env_ctx):
    c, headers, tmp = env_ctx
    assert len(pm.TITLES) == 10
    r = db.new_run("Mail Att", dict(source_mode="prompt", engine="python", prompt="Check"))
    r["documents"] = dict(revision=1, hash="h1", body=dict(cases=[dict(
        id="TC1", requirement="R1", scenario="S1", title="T1", preconditions="P1",
        steps=["Step 1"], expected="Accepted", expected_ui_text="Accepted", data="1",
        suite="Smoke", technique="Positive", priority="P1", severity="S2"
    )]))
    meta, content = integrations._mail_attachment(r, "cases_xlsx")
    assert meta["kind"] == "cases_xlsx" and meta["name"].endswith(".xlsx") and content.startswith(b"PK")
    # Integration Center preserves 16-card contract + optional adapters
    ic = c.get("/api/integration-center").json
    assert len(ic["items"]) == 16 and len(ic["optional_adapters"]) >= 4
    outlook_card = next(x for x in ic["items"] if x["id"] == "outlook")
    assert outlook_card["optional_note"] == "Optional. Check Email & Mobile for the current mailbox session."
