"""Tests for native Android 11+ ADB Wi-Fi QR-code pairing and manual fallback."""
import json
import re
import threading
import time
from unittest.mock import patch

import pytest
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

from isolated_host import app
from backend import automation, db, mobile_qr as mqr, mobile_wireless as mw


@pytest.fixture
def qr_ctx(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB", tmp_path / "qr.db")
    monkeypatch.setattr(db, "FILES", tmp_path / "files")
    db.initialize()
    with mqr._QR_LOCK:
        mqr._QR_SESSIONS.clear()
    c = app.test_client()
    csrf = c.get("/api/session").json["csrf"]
    yield c, {"X-CSRF-Token": csrf}
    with mqr._QR_LOCK:
        for s in mqr._QR_SESSIONS.values():
            s["stop"].set()
        mqr._QR_SESSIONS.clear()


def test_native_qr_payload_png_and_secret_hygiene(qr_ctx):
    c, hdr = qr_ctx
    payload = mqr.build_qr_payload("studio-AbCd1234EfGh", "XyZ987654321")
    assert payload == "WIFI:T:ADB;S:studio-AbCd1234EfGh;P:XyZ987654321;;"
    png = mqr.generate_qr_png(payload)
    assert png.startswith(b"\x89PNG\r\n\x1a\n") and len(png) > 200

    # Unauthenticated request denied 403
    assert app.test_client().post("/api/mobile/qr/start", json={}).status_code == 403

    # Start session without worker to inspect strict security invariants
    with patch.object(mqr, "create_qr_session", wraps=lambda **kw: mqr.create_qr_session(ttl_seconds=60, start_worker=False)):
        pass
    sess = mqr.create_qr_session(ttl_seconds=60, start_worker=False)
    sid = sess["session_id"]
    with mqr._QR_LOCK:
        raw_secret = mqr._QR_SESSIONS[sid]["secret"]
    assert re.fullmatch(r"studio-[A-Za-z0-9]{12}", sess["service_name"])
    assert re.fullmatch(r"[A-Za-z0-9]{12}", raw_secret)
    assert raw_secret not in json.dumps(sess)

    # QR PNG served with strict no-store headers
    img_res = c.get(f"/api/mobile/qr/{sid}/image")
    assert img_res.status_code == 200
    assert img_res.data.startswith(b"\x89PNG")
    assert "no-store" in img_res.headers.get("Cache-Control", "")

    # Cancel wipes secret & PNG immediately and blocks further QR image fetches
    can = c.post(f"/api/mobile/qr/{sid}/cancel", headers=hdr, json={}).json
    assert can["cancelled"] is True and can["has_qr"] is False
    with mqr._QR_LOCK:
        assert mqr._QR_SESSIONS[sid]["secret"] == ""
        assert mqr._QR_SESSIONS[sid]["png"] == b""
    assert c.get(f"/api/mobile/qr/{sid}/image").status_code == 410


def test_mdns_parsing_exact_match_and_multiple_devices():
    sample = (
        "List of discovered mdns services\n"
        "studio-OTHERDEVICE9\t_adb-tls-pairing._tcp\t192.168.1.99:37000\n"
        "studio-TARGET123456\t_adb-tls-pairing._tcp\t192.168.1.45:37111\n"
        "studio-PUBLICIP1234\t_adb-tls-pairing._tcp\t8.8.8.8:37222\n"
        "adb-MOTO60-xyz\t_adb-tls-connect._tcp\t192.168.1.45:43210\n"
    )
    parsed = mqr.parse_mdns_services(sample)
    # Public IP 8.8.8.8 MUST be filtered out
    assert all(sv["host"] != "8.8.8.8" for sv in parsed)
    assert len(parsed) == 3
    pair_match = [sv for sv in parsed if sv["type"] == "_adb-tls-pairing._tcp" and sv["name"] == "studio-TARGET123456"]
    assert len(pair_match) == 1 and pair_match[0]["endpoint"] == "192.168.1.45:37111"


def test_full_qr_pairing_stdin_secret_tls_connect_and_auto_register(qr_ctx):
    c, hdr = qr_ctx
    calls = []
    paired_done = [False]

    def fake_adb(args, *, stdin_text=None, timeout=15):
        calls.append((list(args), stdin_text))
        if args[:2] == ["mdns", "check"]:
            return 0, "mdns daemon version [Openscreen]", ""
        if args[:2] == ["mdns", "services"]:
            with mqr._QR_LOCK:
                active_name = next(iter(mqr._QR_SESSIONS.values()))["service_name"]
            if not paired_done[0]:
                # Multiple devices advertised; worker MUST pick only exact active_name!
                return 0, (
                    "List of discovered mdns services\n"
                    "studio-WRONG1111111\t_adb-tls-pairing._tcp\t192.168.1.88:37001\n"
                    f"{active_name}\t_adb-tls-pairing._tcp\t192.168.1.45:37111\n"
                ), ""
            return 0, (
                "List of discovered mdns services\n"
                "adb-WRONG-abc\t_adb-tls-connect._tcp\t192.168.1.88:41000\n"
                "adb-MOTO-xyz\t_adb-tls-connect._tcp\t192.168.1.45:43210\n"
            ), ""
        if args[0] == "pair":
            # Secret MUST be passed via stdin, NEVER on argv!
            assert len(args) == 2 and args[1] == "192.168.1.45:37111"
            assert stdin_text and len(stdin_text.strip()) == 12
            paired_done[0] = True
            return 0, "Successfully paired to 192.168.1.45:37111", ""
        if args[0] == "connect":
            assert args[1] == "192.168.1.45:43210"
            return 0, "connected to 192.168.1.45:43210", ""
        if "get-state" in args:
            return 0, "device", ""
        if "ro.product.manufacturer" in args:
            return 0, "motorola", ""
        if "ro.product.model" in args:
            return 0, "moto g(60)", ""
        if "ro.build.version.release" in args:
            return 0, "12", ""
        if "wm" in args:
            return 0, "Physical size: 1080x2460", ""
        return 0, "31", ""

    with patch.object(mw, "_adb_run", side_effect=fake_adb), patch.object(mw, "_connect_u2", return_value=object()):
        started = c.post("/api/mobile/qr/start", headers=hdr, json={"ttl_seconds": 60}).json
        sid = started["session_id"]
        deadline = time.monotonic() + 8
        st = started
        while time.monotonic() < deadline and st["state"] != "connected":
            time.sleep(0.15)
            st = c.get(f"/api/mobile/qr/{sid}/status").json
        assert st["state"] == "connected", st
        assert st["device"]["model"] == "moto g(60)"
        assert st["device"]["android_version"] == "12"
        assert st["device"]["port"] == 43210
        assert st["device"]["paired_via"] == "qr"
        assert st["u2_ready"] is True

        # Reconnect to previously paired device resolves dynamic port via mDNS
        rec = c.post(f"/api/mobile/devices/{st['device']['id']}/reconnect", headers=hdr, json={}).json
        assert rec["status"] == "connected" and rec["port"] == 43210


def test_qr_failure_offline_and_expiry_and_manual_fallback(qr_ctx):
    c, hdr = qr_ctx

    # 1. mDNS unavailable -> network_unreachable with honest diagnostics
    with patch.object(mw, "_adb_run", return_value=(1, "", "mdns unavailable")):
        st = c.post("/api/mobile/qr/start", headers=hdr, json={"ttl_seconds": 60}).json
        sid = st["session_id"]
        for _ in range(30):
            st = c.get(f"/api/mobile/qr/{sid}/status").json
            if st["state"] == "network_unreachable":
                break
            time.sleep(0.1)
        assert st["state"] == "network_unreachable"
        assert any("isolation" in d.lower() or "firewall" in d.lower() for d in st["diagnostics"])

    # 2. Offline device after adb connect MUST NEVER report connected
    def fake_offline(args, *, stdin_text=None, timeout=15):
        if args[0] == "connect":
            return 0, "already connected to 192.168.1.77:5555", ""
        if "get-state" in args:
            return 1, "", "error: device offline"
        return 0, "", ""

    dev = c.post("/api/mobile/devices", headers=hdr, json={"name": "OfflinePhone", "host": "192.168.1.77", "port": 5555}).json
    with patch.object(mw, "_adb_run", side_effect=fake_offline):
        res = c.post(f"/api/mobile/devices/{dev['id']}/connect", headers=hdr, json={})
        assert res.status_code == 502
        assert mw._get_device(dev["id"])["status"] == "offline"

    # 3. Manual pairing fallback passes 6-digit code via stdin (never argv)
    def fake_manual_pair(args, *, stdin_text=None, timeout=15):
        assert args == ["pair", "192.168.1.77:37555"]
        assert stdin_text == "123456\n"
        return 0, "Successfully paired to 192.168.1.77:37555", ""

    with patch.object(mw, "_adb_run", side_effect=fake_manual_pair):
        mp = c.post(f"/api/mobile/devices/{dev['id']}/pair", headers=hdr, json={"pair_port": 37555, "pairing_code": "123456"})
        assert mp.status_code == 200 and "123456" not in mp.get_data(as_text=True)

    # 4. Expiry check
    exp_sess = mqr.create_qr_session(ttl_seconds=30, start_worker=False)
    with mqr._QR_LOCK:
        mqr._QR_SESSIONS[exp_sess["session_id"]]["expires_at"] = time.time() - 1
    st_exp = c.get(f"/api/mobile/qr/{exp_sess['session_id']}/status").json
    assert st_exp["state"] == "expired" and st_exp["has_qr"] is False


def test_qr_pairing_frontend_playwright(qr_ctx):
    c, hdr = qr_ctx
    c.post("/api/runs", headers=hdr, json={"name": "QR UI Run"})
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{srv.server_port}"
    errors = []
    try:
        with patch.object(mw, "_adb_run", return_value=(0, "List of discovered mdns services", "")):
            with sync_playwright() as pw:
                b = pw.chromium.launch(env=automation.safe_env())
                p = b.new_page(service_workers="block", viewport={"width": 1366, "height": 900})
                p.route("**/*", lambda rt: rt.continue_() if rt.request.url.startswith(origin + "/") else rt.abort())
                p.on("pageerror", lambda e: errors.append(str(e)))
                p.set_default_timeout(15000)

                p.goto(origin + "/live#email")
                expect(p.locator("#mob-tab-qr")).to_be_visible()
                expect(p.locator("#mob-tab-manual")).to_be_visible()
                expect(p.locator("#mob-pane-qr")).to_be_visible()
                expect(p.locator("#mob-pane-manual")).to_be_hidden()

                # Generate QR Code -> image loads, countdown visible, cancel works
                p.click("#mob-qr-start")
                expect(p.locator("#mob-qr-img")).to_be_visible()
                expect(p.locator("#mob-qr-countdown")).to_be_visible()
                assert p.locator("#mob-qr-img").evaluate("img => img.complete && img.naturalWidth > 100")

                # Regenerate QR
                old_src = p.locator("#mob-qr-img").get_attribute("src")
                p.click("#mob-qr-regen")
                p.wait_for_timeout(300)
                new_src = p.locator("#mob-qr-img").get_attribute("src")
                assert new_src and new_src != old_src

                # Cancel QR
                p.click("#mob-qr-cancel")
                expect(p.locator("#mob-qr-state")).to_contain_text("Expired")
                expect(p.locator("#mob-qr-img")).to_be_hidden()

                # Switch to Manual Fallback tab
                p.click("#mob-tab-manual")
                expect(p.locator("#mob-pane-manual")).to_be_visible()
                expect(p.locator("#mob-pair-code")).to_be_visible()
                assert not errors, errors
                b.close()
    finally:
        srv.shutdown()

def test_stale_transport_recovers_once():
    device = dict(host="192.168.1.77", port=42317)
    serial = "192.168.1.77:42317"
    replies = [(1, "", "offline"), (1, "", "device offline"), (0, "", ""),
               (0, "connected", ""), (0, "device", "")]
    with (patch.object(mw, "_get_device", return_value=device),
          patch.object(mw, "_save_device"),
          patch.object(mw, "_probe_device_metadata", return_value={}),
          patch.object(mw, "_adb_run", side_effect=replies) as adb):
        assert mw.connect_wireless("test")["status"] == "connected"
        assert [call.args[0] for call in adb.call_args_list] == [
            ["connect", serial], ["-s", serial, "get-state"], ["disconnect", serial],
            ["connect", serial], ["-s", serial, "get-state"]]


def test_manual_pairing_port_scope_and_protocol_fault(qr_ctx):
    c, hdr = qr_ctx
    host = "192.168.1.77"
    dev = c.post("/api/mobile/devices", headers=hdr, json=dict(name="Phone", host=host, port=42317)).json
    path = "/api/mobile/devices/" + dev["id"]
    services = [dict(host=host, type="_adb-tls-connect._tcp", port=42317),
                dict(host="192.168.1.78", type="_adb-tls-pairing._tcp", port=31000),
                dict(host=host, type="_adb-tls-pairing._tcp", port=32000)]
    with patch.object(mqr, "list_mdns_services", return_value=(True, services, "")):
        assert c.get(path + "/pairing-port", headers=hdr).json["port"] == 32000
        services.append(dict(host=host, type="_adb-tls-pairing._tcp", port=33000))
        assert c.get(path + "/pairing-port", headers=hdr).json["port"] is None
    with patch.object(mw, "_adb_run", return_value=(1, "", "protocol fault: raw diagnostic")) as adb:
        res = c.post(path + "/pair", headers=hdr, json=dict(pair_port=32000, pairing_code="123456"))
        assert res.status_code == 502 and adb.call_count == 1
        assert b"Reconnect" in res.data and b"raw diagnostic" not in res.data and b"123456" not in res.data
