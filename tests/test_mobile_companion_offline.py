"""Focused regression suite for Zero-Debugging Mobile Companion APK, Offline QR Challenges,
ECDSA-signed Evidence Import/Export, Pipeline Integration (Allure/Extent/Logs/Records),
and Email & Mobile UI."""
import base64
import io
import json
import os
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

ROOT = Path(__file__).resolve().parent.parent
ANDROID_DIR = ROOT / "mobile_companion_android"
SOURCE_ZIP = ROOT / "data" / "companion" / "AEROTEST-Companion-Android-Source.zip"


def _make_ecdsa_pair():
    priv = ec.generate_private_key(ec.SECP256R1())
    pub_pem = priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    return priv, pub_pem


def _sign_evidence(priv, evidence: dict) -> dict:
    from backend.mobile_companion import canonical_evidence_bytes
    sig = priv.sign(canonical_evidence_bytes(evidence), ec.ECDSA(hashes.SHA256()))
    out = dict(evidence)
    out["signature_alg"] = "SHA256withECDSA"
    out["signature_b64"] = base64.b64encode(sig).decode("ascii")
    return out


@pytest.fixture()
def live_client(tmp_path, monkeypatch):
    from isolated_host import app
    from backend import db, execution, mobile_companion
    monkeypatch.setattr(db, "DB", tmp_path / "companion.db")
    monkeypatch.setattr(db, "FILES", tmp_path / "files")
    monkeypatch.setattr(execution, "FILES", tmp_path / "files")
    monkeypatch.setattr(db, "AGENT_LOGS", tmp_path / "agent_logs")
    db.FILES.mkdir(parents=True, exist_ok=True)
    db.AGENT_LOGS.mkdir(parents=True, exist_ok=True)
    db.initialize()
    client = app.test_client()
    sess = client.get("/api/session").get_json()
    headers = {"X-CSRF-Token": sess["csrf"]}
    return client, headers, db, mobile_companion


def test_android_project_structure_manifest_and_source_zip():
    """Verify complete native Kotlin/Gradle project, minimal permissions, and sanitized source ZIP."""
    required_files = [
        "settings.gradle.kts",
        "build.gradle.kts",
        "gradle.properties",
        "gradlew",
        "gradlew.bat",
        "gradle/wrapper/gradle-wrapper.properties",
        "gradle/wrapper/gradle-wrapper.jar",
        ".github/workflows/build-companion-apk.yml",
        "scripts/build-companion-apk.ps1",
        "scripts/build-companion-apk.sh",
        "keystore.properties.example",
        "README.md",
        "app/build.gradle.kts",
        "app/src/main/AndroidManifest.xml",
        "app/src/main/res/xml/data_extraction_rules.xml",
        "app/src/main/res/xml/backup_rules.xml",
        "app/src/main/java/com/aerotest/companion/Models.kt",
        "app/src/main/java/com/aerotest/companion/KeystoreSigner.kt",
        "app/src/main/java/com/aerotest/companion/CompanionStorage.kt",
        "app/src/main/java/com/aerotest/companion/AeroTestNotificationService.kt",
        "app/src/main/java/com/aerotest/companion/MainActivity.kt",
        "app/src/main/res/layout/activity_main.xml",
        "app/src/main/res/values/themes.xml",
        "app/src/main/res/values-night/themes.xml",
        "app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml",
        "app/src/test/java/com/aerotest/companion/CompanionLogicTest.kt",
    ]
    for rel in required_files:
        assert (ANDROID_DIR / rel).is_file(), f"Missing Android companion file: {rel}"

    # Verify Gradle wrapper JAR integrity & CI workflow key steps
    with zipfile.ZipFile(ANDROID_DIR / "gradle/wrapper/gradle-wrapper.jar", "r") as zf:
        assert zf.testzip() is None
        assert "org/gradle/wrapper/GradleWrapperMain.class" in zf.namelist()
    ci_yml = (ANDROID_DIR / ".github/workflows/build-companion-apk.yml").read_text(encoding="utf-8")
    for required_token in (
        'java-version: "17"',
        "platforms;android-34",
        "build-tools;34.0.0",
        "./gradlew testDebugUnitTest",
        "./gradlew lintDebug lintRelease",
        "./gradlew assembleRelease",
        "apksigner",
        "aapt2",
        "sha256sum",
        "actions/upload-artifact@v4",
    ):
        assert required_token in ci_yml, f"Missing CI step/token: {required_token}"

    # Audit AndroidManifest permissions & hardening
    manifest_text = (ANDROID_DIR / "app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
    root = ET.fromstring(manifest_text)
    ns = {"android": "http://schemas.android.com/apk/res/android"}
    perms = {el.attrib.get(f"{{{ns['android']}}}name") for el in root.findall("uses-permission")}
    assert perms == {"android.permission.CAMERA", "android.permission.INTERNET"}
    assert "BIND_ACCESSIBILITY_SERVICE" not in manifest_text
    assert "READ_SMS" not in manifest_text
    assert "READ_CONTACTS" not in manifest_text
    app_el = root.find("application")
    assert app_el.attrib.get(f"{{{ns['android']}}}allowBackup") == "false"
    assert app_el.attrib.get(f"{{{ns['android']}}}usesCleartextTraffic") == "false"
    svc = app_el.find("service")
    assert svc.attrib.get(f"{{{ns['android']}}}permission") == "android.permission.BIND_NOTIFICATION_LISTENER_SERVICE"

    # Verify Kotlin canonical signing keys match Python canonical_evidence_bytes byte-for-byte
    models_kt = (ANDROID_DIR / "app/src/main/java/com/aerotest/companion/Models.kt").read_text(encoding="utf-8")
    from backend.mobile_companion import canonical_evidence_bytes
    sample = {
        "schema": "aerotest.mobile.evidence.v1",
        "run_id": "ae05322db11d4ad190083a46002d4623",
        "test_id": "MOB-NOTIF-001",
        "challenge_nonce": "abcdefghijklmnop12345678",
        "device_id": "dev01",
        "source_package": "com.google.android.gm",
        "marker": "AEROTEST-SYNC-1A2B3C4D",
        "observed_at_ms": 1798468204500,
        "device_clock_ms": 1798468204600,
        "status": "passed",
        "failure_reason": "",
    }
    py_canon = canonical_evidence_bytes(sample).decode("utf-8")
    kt_test = (ANDROID_DIR / "app/src/test/java/com/aerotest/companion/CompanionLogicTest.kt").read_text(encoding="utf-8")
    assert py_canon in kt_test, "Kotlin unit test canonical JSON must match Python canonical_evidence_bytes byte-for-byte"
    assert "MarkerMatcher" in models_kt and "QrChallengeParser" in models_kt

    # Verify standalone sanitized source ZIP integrity & zero secrets
    assert SOURCE_ZIP.is_file()
    with zipfile.ZipFile(SOURCE_ZIP, "r") as zf:
        assert zf.testzip() is None
        names = zf.namelist()
        assert len(names) >= 20
        assert not any(n.endswith((".jks", ".keystore", "keystore.properties", "local.properties")) for n in names)
        for n in names:
            content = zf.read(n).decode("utf-8", errors="ignore")
            assert "sk-" not in content and "ATATT" not in content


def test_offline_qr_challenge_signed_evidence_import_and_pipeline_integration(live_client):
    """End-to-end offline QR challenge -> ECDSA signed JSON import -> Run/Logs/Records/History."""
    client, headers, db, mc = live_client
    run = db.new_run("Companion Verification Run", dict(engine="python", url="http://127.0.0.1:5099/"))
    rid = run["run_id"]

    # 1. Register companion device with Android Keystore ECDSA P-256 public key
    priv, pub_pem = _make_ecdsa_pair()
    reg = client.post(
        "/api/mobile/companion/devices",
        json={"name": "moto g(60)", "public_key_pem": pub_pem},
        headers=headers,
    )
    assert reg.status_code == 201, reg.get_data(as_text=True)
    reg_body = reg.get_json()
    cid = reg_body["device"]["id"]
    assert reg_body["device"]["public_key_fingerprint"]
    assert reg_body["one_time_token"].startswith("atc_")

    # 2. Generate offline QR challenge (zero secrets, distinct from ADB QR)
    ch_res = client.post(
        "/api/mobile/companion/challenges",
        json={"run_id": rid, "device_id": cid, "source_package": "com.google.android.gm", "timeout_seconds": 120},
        headers=headers,
    )
    assert ch_res.status_code == 201, ch_res.get_data(as_text=True)
    ch = ch_res.get_json()
    qp = ch["qr_payload"]
    assert qp["schema"] == "aerotest.mobile.challenge.v1"
    assert qp["run_id"] == rid
    assert qp["marker"].startswith("AEROTEST-SYNC-")
    assert "WIFI:T:ADB" not in json.dumps(qp)
    assert "token" not in json.dumps(qp).lower()

    # 3. Verify QR PNG endpoint returns valid PNG with no-store
    qr_img = client.get(f"/api/mobile/companion/challenges/{ch['id']}/qr", headers=headers)
    assert qr_img.status_code == 200
    assert qr_img.data.startswith(b"\x89PNG")
    assert "no-store" in qr_img.headers.get("Cache-Control", "")

    # 4. Build ECDSA-signed positive evidence JSON and upload as file
    now_ms = round(time.time() * 1000)
    ev = _sign_evidence(priv, {
        "schema": "aerotest.mobile.evidence.v1",
        "run_id": rid,
        "test_id": ch["test_id"],
        "challenge_nonce": ch["nonce"],
        "device_id": cid,
        "source_package": "com.google.android.gm",
        "marker": ch["marker"],
        "observed_at_ms": now_ms,
        "device_clock_ms": now_ms + 50,
        "status": "passed",
        "failure_reason": "",
        "device_meta": {"manufacturer": "motorola", "model": "moto g(60)", "android_version": "12"},
    })
    imp = client.post(
        "/api/mobile/companion/evidence/import",
        data={"file": (io.BytesIO(json.dumps(ev).encode("utf-8")), "aerotest-evidence.json")},
        content_type="multipart/form-data",
        headers=headers,
    )
    assert imp.status_code == 201, imp.get_data(as_text=True)
    accepted = imp.get_json()
    assert accepted["status"] == "passed"
    assert accepted["signature_status"] == "verified"
    assert accepted["clock_consistent"] is True
    assert accepted["verification_origin"] == "offline_imported_device_evidence"
    assert accepted["smtp_separate_proof"] is True
    assert accepted["linked_to_run"] is True

    # 5. Replay / duplicate submission MUST be rejected (409)
    replay = client.post("/api/mobile/companion/evidence/import", json=ev, headers=headers)
    assert replay.status_code == 409

    # 6. Verify downloadable report, source ZIP, Run attachment, Centralized Logs, and Record Explorer
    rep = client.get(f"/api/mobile/companion/evidence/{accepted['id']}/report", headers=headers)
    assert rep.status_code == 200
    assert json.loads(rep.data)["id"] == accepted["id"]

    src_dl = client.get("/api/mobile/companion/download/source", headers=headers)
    assert src_dl.status_code == 200
    assert src_dl.headers.get("X-AEROTEST-SHA256")

    updated_run = db.read(rid)
    assert len(updated_run.get("mobile_companion_evidence", [])) == 1
    assert any("companion_verified" in line for line in updated_run.get("agent_logs", []))

    from backend.records import search
    rec_res = search({"kind": "Results", "run": rid})
    assert any(row["Engine"] == "Zero-Debug Companion" and row["Outcome"] == "passed" for row in rec_res["rows"])
    rec_rep = search({"kind": "Reports", "run": rid})
    assert any(row["Engine"] == "Zero-Debug Companion" for row in rec_rep["rows"])


def test_evidence_validation_rejects_tampering_sensitive_fields_expiry_timeout_and_skew(live_client):
    """Test negative security & reliability cases: tamper, OTP/sensitive field, disabled/revoked, timeout, clock skew, expiry."""
    client, headers, db, mc = live_client
    priv, pub_pem = _make_ecdsa_pair()
    other_priv, _ = _make_ecdsa_pair()
    cid = client.post(
        "/api/mobile/companion/devices",
        json={"name": "moto g(60) test", "public_key_pem": pub_pem},
        headers=headers,
    ).get_json()["device"]["id"]

    ch = client.post("/api/mobile/companion/challenges", json={"device_id": cid}, headers=headers).get_json()
    now_ms = round(time.time() * 1000)
    base_ev = {
        "schema": "aerotest.mobile.evidence.v1",
        "run_id": ch["run_id"],
        "test_id": ch["test_id"],
        "challenge_nonce": ch["nonce"],
        "device_id": cid,
        "source_package": ch["source_package"],
        "marker": ch["marker"],
        "observed_at_ms": now_ms,
        "device_clock_ms": now_ms,
        "status": "passed",
        "failure_reason": "",
    }

    # Missing signature for key-enrolled device -> 400
    assert client.post("/api/mobile/companion/evidence/import", json=base_ev, headers=headers).status_code == 400

    # Wrong signing key -> 403
    wrong_sig = _sign_evidence(other_priv, base_ev)
    assert client.post("/api/mobile/companion/evidence/import", json=wrong_sig, headers=headers).status_code == 403

    # Tampered marker after signing -> 403 / 409
    tampered = _sign_evidence(priv, base_ev)
    tampered["observed_at_ms"] = now_ms + 999
    assert client.post("/api/mobile/companion/evidence/import", json=tampered, headers=headers).status_code == 403

    # Disallowed sensitive content field (e.g. OTP / email_body) -> 400
    leaky = _sign_evidence(priv, base_ev)
    leaky["otp"] = "123456"
    assert client.post("/api/mobile/companion/evidence/import", json=leaky, headers=headers).status_code == 400

    # Unrelated source package -> 409
    wrong_pkg = _sign_evidence(priv, {**base_ev, "source_package": "com.whatsapp"})
    assert client.post("/api/mobile/companion/evidence/import", json=wrong_pkg, headers=headers).status_code == 409

    # Observed after challenge expiry -> 409
    expired_obs = _sign_evidence(priv, {**base_ev, "observed_at_ms": ch["expires_at_ms"] + 600_000})
    assert client.post("/api/mobile/companion/evidence/import", json=expired_obs, headers=headers).status_code == 409

    # Disabled device cannot import -> 403
    client.post(f"/api/mobile/companion/devices/{cid}/toggle", json={"enabled": False}, headers=headers)
    valid_signed = _sign_evidence(priv, base_ev)
    assert client.post("/api/mobile/companion/evidence/import", json=valid_signed, headers=headers).status_code == 403
    client.post(f"/api/mobile/companion/devices/{cid}/toggle", json={"enabled": True}, headers=headers)

    # Missing notification timeout evidence accepted cleanly with status="timeout"
    timeout_ev = _sign_evidence(priv, {
        **base_ev,
        "observed_at_ms": None,
        "status": "timeout",
        "failure_reason": "Designated marker not observed within 120s",
    })
    res_to = client.post("/api/mobile/companion/evidence/import", json=timeout_ev, headers=headers)
    assert res_to.status_code == 201, res_to.get_data(as_text=True)
    body_to = res_to.get_json()
    assert body_to["status"] == "timeout"
    assert body_to["delivery_latency_ms"] is None

    # Clock skew detection withholds untrusted latency cleanly
    ch2 = client.post("/api/mobile/companion/challenges", json={"device_id": cid}, headers=headers).get_json()
    skew_ev = _sign_evidence(priv, {
        **base_ev,
        "test_id": ch2["test_id"],
        "challenge_nonce": ch2["nonce"],
        "marker": ch2["marker"],
        "observed_at_ms": now_ms,
        "device_clock_ms": now_ms + 900_000,  # +15 min skew!
        "status": "passed",
    })
    res_sk = client.post("/api/mobile/companion/evidence/import", json=skew_ev, headers=headers)
    assert res_sk.status_code == 201, res_sk.get_data(as_text=True)
    body_sk = res_sk.get_json()
    assert body_sk["clock_consistent"] is False
    assert body_sk["delivery_latency_ms"] is None

    # Revoked device permanently blocked from Live Mode and Offline Import
    client.post(f"/api/mobile/companion/devices/{cid}/revoke", json={}, headers=headers)
    assert client.post("/api/mobile/companion/challenges", json={"device_id": cid}, headers=headers).status_code == 409


def test_optional_live_mode_still_preserved(live_client):
    """Ensure optional Live Mode Bearer token endpoint continues working alongside Offline QR mode."""
    client, headers, db, _ = live_client
    reg = client.post(
        "/api/mobile/companion/devices",
        json={"name": "Live Bridge Phone", "expected_marker": "AEROTEST-LIVE-9999"},
        headers=headers,
    ).get_json()
    cid = reg["device"]["id"]
    tok = reg["one_time_token"]

    # Bad token rejected
    bad = client.post(
        "/api/mobile/companion/report",
        json={"device_id": cid, "package": "com.google.android.gm", "marker": "AEROTEST-LIVE-9999"},
        headers={**headers, "Authorization": "Bearer wrong_token_value_1234567890"},
    )
    assert bad.status_code == 403

    # Valid token accepted & tagged live_companion_push (distinct from offline_imported_device_evidence)
    ok = client.post(
        "/api/mobile/companion/report",
        json={"device_id": cid, "package": "com.google.android.gm", "marker": "AEROTEST-LIVE-9999"},
        headers={**headers, "Authorization": f"Bearer {tok}"},
    )
    assert ok.status_code == 201
    ev = ok.get_json()
    assert ev["verification_origin"] == "live_companion_push"
    assert ev["matched"] is True


def test_companion_evidence_reconciles_with_allure_and_extentreports(live_client):
    """Verify accepted companion evidence is included in native Allure & ExtentReports and passes verify_report()."""
    client, headers, db, _ = live_client
    from backend import agentlog, execution

    run = db.new_run("Companion Report Integration", dict(engine="python", url="http://127.0.0.1:5099/"))
    rid = run["run_id"]
    run["story"]["body"] = {"acceptance": ["AC-1"]}
    run["documents"]["body"] = {
        "cases": [{"id": "TC-001", "title": "Base web check", "requirement": "AC-1", "scenario": "S1",
                   "priority": "P1", "severity": "S2", "suite": "Smoke", "technique": "Positive"}]
    }
    now = time.time()
    aid = db.uid()
    folder = db.FILES / rid / aid
    (folder / "allure-results").mkdir(parents=True, exist_ok=True)
    result_rec = {"test": "TC-001", "status": "passed", "at": now, "duration": 0.25}
    (folder / "execution.log").write_text(json.dumps(result_rec) + "\n", encoding="utf-8")
    (folder / "allure-results" / "tc001-result.json").write_text(json.dumps({
        "uuid": "tc001", "name": "test_requirement[TC-001]", "fullName": "test_requirement[TC-001]",
        "start": round((now - 0.25) * 1000), "stop": round(now * 1000), "status": "passed", "stage": "finished",
    }), encoding="utf-8")
    agentlog.record(run, "agent04", "started")
    ctx_ids = agentlog.context_ids(run)
    run["attempts"].append(dict(
        id=aid, status="completed", engine="python", started=now - 1.0, ended=now, revision=1,
        results={"TC-001": result_rec}, cases=run["documents"]["body"]["cases"],
        frames=[], logs=[json.dumps(result_rec)], log_context=ctx_ids,
    ))
    agentlog.record(run, "agent05", "started", attempt=aid)
    db.save(run, "run.updated")

    # Register & import signed companion evidence linked to this run
    priv, pub_pem = _make_ecdsa_pair()
    cid = client.post("/api/mobile/companion/devices", json={"name": "moto g(60)", "public_key_pem": pub_pem}, headers=headers).get_json()["device"]["id"]
    ch = client.post("/api/mobile/companion/challenges", json={"run_id": rid, "device_id": cid}, headers=headers).get_json()
    now_ms = round(time.time() * 1000)
    ev = _sign_evidence(priv, {
        "schema": "aerotest.mobile.evidence.v1",
        "run_id": rid,
        "test_id": ch["test_id"],
        "challenge_nonce": ch["nonce"],
        "device_id": cid,
        "source_package": "com.google.android.gm",
        "marker": ch["marker"],
        "observed_at_ms": now_ms,
        "device_clock_ms": now_ms,
        "status": "passed",
        "failure_reason": "",
    })
    assert client.post("/api/mobile/companion/evidence/import", json=ev, headers=headers).status_code == 201

    # Generate native ExtentReports + Allure and verify full reconciliation match!
    r_loaded = db.read(rid)
    execution.report(r_loaded)
    attempt = r_loaded["attempts"][-1]
    assert attempt["validation"]["checks"]["Allure results"] == "match"
    assert attempt["validation"]["checks"]["ExtentReports results"] == "match"
    assert any(cm["test"] == ch["test_id"] for cm in attempt.get("companion_notifications", []))
    extent_html = (folder / "extent.html").read_text(encoding="utf-8")
    assert ch["test_id"] in extent_html


def test_apk_artifact_inspection_metadata_and_download(live_client, tmp_path, monkeypatch):
    """Verify AEROTEST OPS exposes APK version, size, SHA-256, signing status, and download once APK is placed."""
    client, headers, _, mc = live_client
    fake_apk = tmp_path / "aerotest-companion-signed.apk"
    fake_meta = tmp_path / "aerotest-companion-build-meta.json"
    monkeypatch.setattr(mc, "SIGNED_APK_PATH", fake_apk)
    monkeypatch.setattr(mc, "APK_META_PATH", fake_meta)

    # Before APK is placed -> apk_built=False and download returns 404
    st0 = client.get("/api/mobile/companion/devices", headers=headers).get_json()
    assert st0["apk_built"] is False
    assert client.get("/api/mobile/companion/download/apk", headers=headers).status_code == 404

    # Place a valid signed-structure APK + matching build-meta.json
    with zipfile.ZipFile(fake_apk, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("AndroidManifest.xml", b"binary-manifest-placeholder")
        zf.writestr("META-INF/CERT.RSA", b"signature-block-placeholder")
    import hashlib
    sha = hashlib.sha256(fake_apk.read_bytes()).hexdigest()
    fake_meta.write_text(json.dumps({
        "package_name": "com.aerotest.companion",
        "version_name": "2.0.0",
        "version_code": 2,
        "min_sdk": 30,
        "target_sdk": 34,
        "sha256": sha,
        "signing_mode": "ephemeral_ci_testing_keystore",
        "built_at_utc": "2026-12-28T15:30:00Z",
    }), encoding="utf-8")

    st1 = client.get("/api/mobile/companion/devices", headers=headers).get_json()
    assert st1["apk_built"] is True
    assert st1["apk_signed"] is True
    assert st1["apk_version_name"] == "2.0.0"
    assert st1["apk_sha256"] == sha
    assert st1["apk_size"] == fake_apk.stat().st_size

    dl = client.get("/api/mobile/companion/download/apk", headers=headers)
    assert dl.status_code == 200
    assert dl.headers.get("X-AEROTEST-SHA256") == sha
    assert dl.headers.get("X-AEROTEST-APK-VERSION") == "2.0.0"
    assert dl.mimetype == "application/vnd.android.package-archive"


