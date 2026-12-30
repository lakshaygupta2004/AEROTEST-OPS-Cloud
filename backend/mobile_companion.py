"""Zero-Debugging Android Companion backend (Offline QR Challenge + Optional Live Mode).

Purpose:
- Recommended alternative when managed corporate networks / Zscaler block peer-to-peer
  wireless ADB TCP ports.
- Verifies designated synthetic Android notifications (`AEROTEST-*` markers) using Android's
  native NotificationListenerService with zero USB debugging, zero wireless debugging,
  zero Node.js, and zero root access.

Two modes:
1. Offline QR Mode (Recommended — Zero Phone-to-Laptop Network Needed):
   - AEROTEST OPS generates a bounded JSON QR challenge (`aerotest.mobile.challenge.v1`).
   - Companion APK scans the QR, observes only the designated package + marker, records
     timestamp & status, optionally signs with Android Keystore ECDSA P-256, and exports
     a minimal JSON evidence file (`aerotest.mobile.evidence.v1`).
   - Operator imports the JSON evidence into AEROTEST OPS via company-approved transfer.
   - Backend validates schema, challenge identity, expiry, device enrollment, replay/duplicate
     prevention, clock consistency, and ECDSA signature before attaching to run/reports/logs.
2. Optional Live Mode (Preserved):
   - Authenticated Bearer token submission (`POST /api/mobile/companion/report`) ONLY when
     an approved, separately configured HTTPS/authenticated bridge exists.
   - Main Flask host remains loopback-only (`127.0.0.1`) by default.

Security & Privacy Invariants:
- Never collects OTPs, personal messages, authentication codes, or unrelated emails.
- Never includes credentials or private report contents in QR challenges.
- One-time Bearer tokens are shown once and stored only as SHA-256 hashes.
- Clearly distinguishes `offline_imported_device_evidence`, `live_companion_push`, and
  `live_connected_device` (wireless ADB); never treats SMTP acceptance as device receipt.
"""
import base64
import hashlib
import hmac
import io
import json
import re
import secrets
import time
import zipfile
from pathlib import Path
from flask import Response, request, send_file

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from . import db
from .db import Problem, check, connection, read, require, save, uid
from .request_fields import object_fields

CHALLENGE_SCHEMA = "aerotest.mobile.challenge.v1"
EVIDENCE_SCHEMA = "aerotest.mobile.evidence.v1"
MAX_CLOCK_SKEW_MS = 120_000  # 2 minutes clock-consistency threshold for latency calculation
COMPANION_DIR = db.ROOT / "data" / "companion"
SIGNED_APK_PATH = COMPANION_DIR / "aerotest-companion-signed.apk"
APK_META_PATH = COMPANION_DIR / "aerotest-companion-build-meta.json"
SOURCE_ZIP_PATH = COMPANION_DIR / "AEROTEST-Companion-Android-Source.zip"

_PKG_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z0-9_]+)+$")
_MARKER_RE = re.compile(r"^AEROTEST-[A-Za-z0-9._:-]{4,72}$")
_TEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{3,64}$")
_NONCE_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_SENSITIVE_FIELDS = frozenset({
    "body", "email_body", "message_body", "otp", "password", "token", "secret",
    "sender", "from", "recipient", "to", "cookie", "authorization",
})


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _normalize_public_key(raw: str):
    """Parse PEM or raw SPKI Base64 ECDSA P-256 public key and return (pem_str, fingerprint)."""
    txt = (raw or "").strip()
    if not txt:
        return None, None
    try:
        if "BEGIN PUBLIC KEY" in txt:
            pub = serialization.load_pem_public_key(txt.encode("utf-8"))
        else:
            der = base64.b64decode(re.sub(r"\s+", "", txt), validate=True)
            pub = serialization.load_der_public_key(der)
    except Exception:
        raise Problem("Invalid ECDSA P-256 public key (provide SPKI PEM or Base64 DER)", 400) from None
    if not isinstance(pub, ec.EllipticCurvePublicKey) or not isinstance(pub.curve, ec.SECP256R1):
        raise Problem("Device signing key must be ECDSA P-256 (secp256r1 / Android Keystore)", 400)
    pem = pub.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    der_canon = pub.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    fp = hashlib.sha256(der_canon).hexdigest()[:16].upper()
    return pem, fp


def canonical_evidence_bytes(payload: dict) -> bytes:
    """Canonical signing preimage shared identically between Android KeystoreSigner and Python verifier."""
    fields = {
        "schema": str(payload.get("schema", "")),
        "run_id": str(payload.get("run_id", "")),
        "test_id": str(payload.get("test_id", "")),
        "challenge_nonce": str(payload.get("challenge_nonce", "")),
        "device_id": str(payload.get("device_id", "")),
        "source_package": str(payload.get("source_package", "")),
        "marker": str(payload.get("marker", "")),
        "observed_at_ms": payload.get("observed_at_ms"),
        "device_clock_ms": payload.get("device_clock_ms"),
        "status": str(payload.get("status", "")),
        "failure_reason": str(payload.get("failure_reason") or ""),
    }
    return json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify_ecdsa_signature(public_key_pem: str, payload: dict, signature_b64: str) -> bool:
    """Verify SHA256withECDSA DER signature produced by Android Keystore or cryptography."""
    require(isinstance(signature_b64, str) and len(signature_b64.strip()) >= 40,
            "Missing ECDSA evidence signature for enrolled device", 400)
    try:
        pub = serialization.load_pem_public_key(public_key_pem.encode("utf-8"))
        sig = base64.b64decode(re.sub(r"\s+", "", signature_b64), validate=True)
        pub.verify(sig, canonical_evidence_bytes(payload), ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def _load_kind(kind: str):
    with connection() as cx:
        rows = cx.execute("SELECT body FROM profiles WHERE kind=? ORDER BY rowid DESC", (kind,)).fetchall()
    return [json.loads(r[0]) for r in rows]


def _get_kind(kind: str, item_id: str, label: str):
    with connection() as cx:
        row = cx.execute("SELECT body FROM profiles WHERE kind=? AND id=?", (kind, item_id)).fetchone()
    require(row, f"Unknown {label}", 404)
    return json.loads(row[0])


def _save_kind(kind: str, item_id: str, rec: dict):
    with connection() as cx:
        cx.execute("INSERT OR REPLACE INTO profiles VALUES(?,?,?)", (item_id, kind, json.dumps(rec)))
    return rec


def _load_companions():
    return _load_kind("mobile_companion")


def _get_companion(cid: str):
    return _get_kind("mobile_companion", cid, "companion device")


def _save_companion(rec: dict):
    return _save_kind("mobile_companion", rec["id"], rec)


def _public_companion(rec: dict):
    return {k: v for k, v in rec.items() if k != "token_hash"}


def _inspect_apk(path: Path) -> dict:
    """Inspect a placed APK artifact for ZIP integrity, AndroidManifest, and V1/V2+ signature presence."""
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    valid_zip = False
    has_manifest = False
    has_sig = False
    try:
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            names = zf.namelist()
            valid_zip = zf.testzip() is None
            has_manifest = "AndroidManifest.xml" in names
            has_v1 = any(n.startswith("META-INF/") and n.upper().endswith((".RSA", ".DSA", ".EC")) for n in names)
            has_v2_magic = b"APK Sig Block 42" in raw
            has_sig = has_v1 or has_v2_magic
    except Exception:
        valid_zip = False

    meta = {}
    if APK_META_PATH.is_file():
        try:
            loaded = json.loads(APK_META_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and (not loaded.get("sha256") or loaded.get("sha256") == sha):
                meta = loaded
        except Exception:
            meta = {}

    return dict(
        valid_apk=valid_zip and has_manifest,
        signed=has_sig,
        sha256=sha,
        size=len(raw),
        package_name=str(meta.get("package_name") or "com.aerotest.companion"),
        version_name=str(meta.get("version_name") or "2.0.0"),
        version_code=int(meta.get("version_code") or 2),
        min_sdk=int(meta.get("min_sdk") or 30),
        target_sdk=int(meta.get("target_sdk") or 34),
        signing_mode=str(meta.get("signing_mode") or ("apk_signature_present" if has_sig else "unsigned")),
        built_at_utc=meta.get("built_at_utc"),
        builder=meta.get("builder"),
    )


def _artifact_status():
    apk_present = SIGNED_APK_PATH.is_file()
    apk_info = _inspect_apk(SIGNED_APK_PATH) if apk_present else {}
    apk_ok = bool(apk_present and apk_info.get("valid_apk"))
    zip_ok = SOURCE_ZIP_PATH.is_file()
    zip_sha = hashlib.sha256(SOURCE_ZIP_PATH.read_bytes()).hexdigest() if zip_ok else None
    return dict(
        source_dir="mobile_companion_android",
        apk_built=apk_ok,
        apk_filename=SIGNED_APK_PATH.name if apk_ok else None,
        apk_size=apk_info.get("size", 0) if apk_ok else 0,
        apk_sha256=apk_info.get("sha256") if apk_ok else None,
        apk_version_name=apk_info.get("version_name", "2.0.0"),
        apk_version_code=apk_info.get("version_code", 2),
        apk_package_name=apk_info.get("package_name", "com.aerotest.companion"),
        apk_min_sdk=apk_info.get("min_sdk", 30),
        apk_target_sdk=apk_info.get("target_sdk", 34),
        apk_signed=bool(apk_info.get("signed")) if apk_ok else False,
        apk_signing_mode=apk_info.get("signing_mode") if apk_ok else None,
        apk_built_at_utc=apk_info.get("built_at_utc") if apk_ok else None,
        apk_build_status=(
            ("Signed APK Verified & Ready" if apk_info.get("signed") else "APK Present (Signature Missing)")
            if apk_ok else "Awaiting Approved CI / Personal Build (No Android SDK on Managed Laptop)"
        ),
        source_zip_ready=zip_ok,
        source_zip_filename=SOURCE_ZIP_PATH.name if zip_ok else None,
        source_zip_size=SOURCE_ZIP_PATH.stat().st_size if zip_ok else 0,
        source_zip_sha256=zip_sha,
        status_note=(
            f"Installable APK ready: {apk_info.get('package_name')} v{apk_info.get('version_name')} ({apk_info.get('size', 0):,} bytes, SHA-256 {apk_info.get('sha256')})."
            if apk_ok else
            "Android SDK and Gradle are not installed on this managed company laptop (Java 25 is incompatible with AGP 8.5.2). "
            "Download the sanitized Android Companion source ZIP (includes Gradle 8.7 wrapper, GitHub Actions CI workflow, and build-companion-apk.ps1) to build a signed APK on an approved CI runner or personal laptop, then place aerotest-companion-signed.apk in data/companion/."
        ),
    )


def _generate_challenge_qr_png(challenge_payload: dict) -> bytes:
    """Render offline challenge JSON into a local PNG QR code (zero external services)."""
    try:
        import qrcode
    except ModuleNotFoundError:
        raise Problem("Install qrcode[pil] in the project Python environment", 503) from None
    encoded = json.dumps(challenge_payload, separators=(",", ":"), sort_keys=True)
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=7,
        border=3,
    )
    qr.add_data(encoded)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _attach_evidence_to_run(ev: dict):
    """Link accepted mobile companion evidence to the run, Centralized Logs, and Mobile Run History.

    Never mutates sealed historical `manifest.json` files or finalized attempts.
    """
    # Save in mobile_run profiles (with distinct primary key) so Mobile Run History shows it
    history_id = "comp_" + ev["id"]
    history_entry = dict(
        id=history_id,
        evidence_id=ev["id"],
        at=ev["imported_at"],
        run_id=ev["run_id"],
        test_id=ev["test_id"],
        device=ev["device_name"],
        device_id=ev["device_id"],
        package=ev["source_package"],
        marker=ev["marker"],
        status=ev["status"],
        matched=ev["status"] == "passed",
        observed_at_ms=ev.get("observed_at_ms"),
        latency_ms=ev.get("delivery_latency_ms"),
        clock_consistent=ev.get("clock_consistent"),
        signature_status=ev.get("signature_status"),
        verification_origin=ev["verification_origin"],
        failure_reason=ev.get("failure_reason") or "",
        smtp_separate_proof=True,
    )
    _save_kind("mobile_run", history_id, history_entry)

    rid = ev.get("run_id") or ""
    if not re.fullmatch(r"[a-f0-9]{32}", rid):
        return False
    try:
        r = read(rid)
    except Problem:
        return False
    existing = r.setdefault("mobile_companion_evidence", [])
    if not any(x.get("id") == ev["id"] for x in existing):
        existing.insert(0, ev)
        r["mobile_companion_evidence"] = existing[:50]
    from . import agentlog
    status_code = "companion_verified" if ev["status"] == "passed" else "companion_failed"
    agentlog.record(r, "mobile", status_code, test=ev["test_id"])
    save(r, "mobile.companion_evidence_accepted", {
        "evidence_id": ev["id"],
        "test_id": ev["test_id"],
        "marker": ev["marker"],
        "status": ev["status"],
        "verification_origin": ev["verification_origin"],
    })
    return True


def create_qr_challenge(fields: dict) -> dict:
    """Create a bounded offline QR notification test challenge (zero secrets)."""
    run_id = str(fields.get("run_id") or "").strip()
    if run_id:
        require(re.fullmatch(r"[a-f0-9]{32}", run_id), "Invalid run identifier")
        read(run_id)  # Ensure run exists
    else:
        run_id = "unbound"

    device_id = str(fields.get("device_id") or "").strip()
    device_name = "Any registered companion device"
    if device_id:
        dev = _get_companion(device_id)
        require(not dev.get("revoked"), "Selected companion device has been revoked", 409)
        require(dev.get("enabled", True), "Selected companion device is currently disabled", 409)
        device_name = dev["name"]

    pkg = str(fields.get("source_package") or "com.google.android.gm").strip()
    require(_PKG_RE.fullmatch(pkg), "Enter a valid Android application package (e.g. com.google.android.gm)")

    marker = str(fields.get("marker") or "").strip()
    if not marker:
        marker = "AEROTEST-SYNC-" + secrets.token_hex(4).upper()
    require(_MARKER_RE.fullmatch(marker), "Marker must start with AEROTEST- followed by 4-72 safe characters")

    test_id = str(fields.get("test_id") or f"MOB-NOTIF-{secrets.token_hex(3).upper()}").strip()
    require(_TEST_ID_RE.fullmatch(test_id), "Invalid test identifier")

    try:
        ttl_seconds = int(fields.get("ttl_seconds", 600))
    except (TypeError, ValueError):
        raise Problem("Invalid expiry duration") from None
    ttl_seconds = max(60, min(1800, ttl_seconds))

    try:
        timeout_seconds = int(fields.get("timeout_seconds", 120))
    except (TypeError, ValueError):
        raise Problem("Invalid observation timeout") from None
    timeout_seconds = max(15, min(600, timeout_seconds))

    now_ms = round(time.time() * 1000)
    expires_ms = now_ms + ttl_seconds * 1000
    nonce = secrets.token_urlsafe(18)  # 24 URL-safe chars, high entropy
    ch_id = uid()

    qr_payload = dict(
        schema=CHALLENGE_SCHEMA,
        run_id=run_id,
        test_id=test_id,
        marker=marker,
        source_package=pkg,
        nonce=nonce,
        issued_at_ms=now_ms,
        expires_at_ms=expires_ms,
        timeout_seconds=timeout_seconds,
        mode="offline_qr",
    )
    if device_id:
        qr_payload["device_id"] = device_id

    rec = dict(
        id=ch_id,
        run_id=run_id,
        test_id=test_id,
        marker=marker,
        source_package=pkg,
        nonce=nonce,
        device_id=device_id,
        device_name=device_name,
        issued_at_ms=now_ms,
        expires_at_ms=expires_ms,
        timeout_seconds=timeout_seconds,
        email_sent_at_ms=None,
        status="active",
        consumed_at=None,
        evidence_id=None,
        qr_payload=qr_payload,
    )
    _save_kind("mobile_challenge", ch_id, rec)

    if run_id != "unbound":
        try:
            r = read(run_id)
            from . import agentlog
            agentlog.record(r, "mobile", "companion_challenge", test=test_id)
            save(r, "mobile.companion_challenge_created", {"challenge_id": ch_id, "test_id": test_id, "marker": marker})
        except Problem:
            pass

    return rec


def _find_challenge_by_nonce(nonce: str):
    for ch in _load_kind("mobile_challenge"):
        if ch.get("nonce") and hmac.compare_digest(str(ch["nonce"]), nonce):
            return ch
    return None


def import_offline_evidence(payload: dict) -> dict:
    """Strictly validate and import an offline JSON evidence file exported by the Companion APK."""
    require(isinstance(payload, dict), "Evidence must be a JSON object")

    # Reject any unexpected sensitive / private content fields
    forbidden = _SENSITIVE_FIELDS & {str(k).lower() for k in payload.keys()}
    require(not forbidden, f"Evidence rejected: disallowed sensitive fields ({', '.join(sorted(forbidden))})", 400)

    schema = str(payload.get("schema", "")).strip()
    require(schema == EVIDENCE_SCHEMA, f"Unsupported evidence schema (expected {EVIDENCE_SCHEMA})", 400)

    run_id = str(payload.get("run_id", "")).strip()
    test_id = str(payload.get("test_id", "")).strip()
    nonce = str(payload.get("challenge_nonce", "")).strip()
    device_id = str(payload.get("device_id", "")).strip()
    source_pkg = str(payload.get("source_package", "")).strip()
    marker = str(payload.get("marker", "")).strip()
    status = str(payload.get("status", "")).strip().lower()
    failure_reason = str(payload.get("failure_reason") or "").strip()[:240]

    require(run_id == "unbound" or bool(re.fullmatch(r"[a-f0-9]{32}", run_id)), "Invalid run_id in evidence")
    require(_TEST_ID_RE.fullmatch(test_id), "Invalid test_id in evidence")
    require(_NONCE_RE.fullmatch(nonce), "Invalid challenge_nonce in evidence")
    require(bool(device_id) and len(device_id) <= 64, "Missing device_id in evidence")
    require(_PKG_RE.fullmatch(source_pkg), "Invalid source_package in evidence")
    require(_MARKER_RE.fullmatch(marker), "Evidence must contain a valid AEROTEST-* marker")
    require(status in ("passed", "failed", "timeout"), "Verification status must be passed, failed, or timeout")

    # 1. Challenge identity lookup
    challenge = _find_challenge_by_nonce(nonce)
    require(challenge is not None, "Unknown challenge nonce: no matching AEROTEST QR challenge exists", 404)

    # 2. Replay & duplicate prevention
    require(not challenge.get("consumed_at"), "Replay rejected: evidence has already been imported for this QR challenge", 409)

    existing_evidence = _load_kind("mobile_companion_evidence")
    for prev in existing_evidence:
        if prev.get("challenge_nonce") == nonce:
            raise Problem("Duplicate evidence rejected: challenge nonce already recorded", 409)
        if prev.get("run_id") == run_id and prev.get("test_id") == test_id and prev.get("marker") == marker:
            raise Problem("Duplicate evidence rejected: run/test/marker already recorded", 409)

    # 3. Verify challenge fields match strictly
    require(challenge["run_id"] == run_id, "Evidence run_id does not match the QR challenge", 409)
    require(challenge["test_id"] == test_id, "Evidence test_id does not match the QR challenge", 409)
    require(challenge["marker"] == marker, "Evidence marker does not match the QR challenge", 409)
    require(challenge["source_package"] == source_pkg, "Evidence source_package does not match the QR challenge", 409)

    # 4. Device enrollment & authorization check
    dev = _get_companion(device_id)
    require(not dev.get("revoked"), "Companion device has been revoked; evidence rejected", 403)
    require(dev.get("enabled", True), "Companion device is disabled; enable it before importing evidence", 403)
    if challenge.get("device_id"):
        require(challenge["device_id"] == device_id, "Evidence device_id does not match the device bound to this challenge", 403)

    # 5. Timestamps, expiry, and clock-consistency checks
    now_ms = round(time.time() * 1000)
    observed_at_ms = payload.get("observed_at_ms")
    device_clock_ms = payload.get("device_clock_ms")

    if status == "passed":
        require(isinstance(observed_at_ms, (int, float)) and observed_at_ms > 1_600_000_000_000,
                "Passed evidence requires a valid observed_at_ms timestamp")
        observed_at_ms = int(observed_at_ms)
    elif observed_at_ms is not None:
        require(isinstance(observed_at_ms, (int, float)) and observed_at_ms >= 0, "Invalid observed_at_ms")
        observed_at_ms = int(observed_at_ms) if observed_at_ms > 0 else None

    if device_clock_ms is not None:
        require(isinstance(device_clock_ms, (int, float)) and device_clock_ms > 1_600_000_000_000,
                "Invalid device_clock_ms timestamp")
        device_clock_ms = int(device_clock_ms)

    # Check challenge expiry against observation timestamp (or current time if not observed)
    expires_ms = int(challenge["expires_at_ms"])
    issued_ms = int(challenge["issued_at_ms"])
    if status == "passed" and observed_at_ms is not None:
        require(observed_at_ms <= expires_ms + MAX_CLOCK_SKEW_MS,
                "Evidence rejected: notification was observed after the QR challenge expired", 409)
        require(observed_at_ms >= issued_ms - MAX_CLOCK_SKEW_MS,
                "Evidence rejected: observed timestamp precedes QR challenge creation", 409)
    else:
        # Allow importing timeout/failed evidence up to 24h after challenge expiry so offline transfer works
        require(now_ms <= expires_ms + 86_400_000,
                "Evidence rejected: QR challenge is too old to import", 409)

    # Clock consistency & honest delivery latency calculation
    clock_skew_ms = None
    clock_consistent = True
    clock_note = "Device clock consistent with host clock."
    if device_clock_ms is not None:
        clock_skew_ms = device_clock_ms - now_ms
        # Note: offline export may happen minutes before import; compare against [issued_ms - skew, now_ms + skew]
        if device_clock_ms < issued_ms - MAX_CLOCK_SKEW_MS or device_clock_ms > now_ms + MAX_CLOCK_SKEW_MS:
            clock_consistent = False
            clock_note = f"Clock skew detected ({clock_skew_ms} ms relative to host); latency withheld to avoid distortion."

    delivery_latency_ms = None
    ref_ms = challenge.get("email_sent_at_ms") or issued_ms
    if status == "passed" and observed_at_ms is not None and clock_consistent:
        delta = observed_at_ms - int(ref_ms)
        if 0 <= delta <= 3_600_000:
            delivery_latency_ms = delta
        else:
            clock_consistent = False
            clock_note = "Observed notification timestamp fell outside valid host reference window; latency withheld."

    # 6. Cryptographic Android Keystore ECDSA P-256 signature verification
    sig_b64 = str(payload.get("signature_b64") or "").strip()
    sig_alg = str(payload.get("signature_alg") or "").strip()
    if dev.get("public_key_pem"):
        require(sig_b64, "Device has an enrolled Android Keystore public key; signed evidence is required", 400)
        if sig_alg:
            require(sig_alg in ("SHA256withECDSA", "ECDSA-P256-SHA256"), "Unsupported evidence signature algorithm", 400)
        ok_sig = verify_ecdsa_signature(dev["public_key_pem"], payload, sig_b64)
        require(ok_sig, "Evidence ECDSA signature verification failed (tampered payload or mismatched device key)", 403)
        signature_status = "verified"
    else:
        signature_status = "unsigned_device_no_key" if not sig_b64 else "signature_present_unverified_no_enrolled_key"

    device_meta = payload.get("device_meta") if isinstance(payload.get("device_meta"), dict) else {}
    safe_meta = {
        k: check(str(device_meta[k])[:60])
        for k in ("manufacturer", "model", "android_version")
        if device_meta.get(k)
    }

    ev_id = uid()
    record = dict(
        id=ev_id,
        schema=EVIDENCE_SCHEMA,
        run_id=run_id,
        test_id=test_id,
        challenge_id=challenge["id"],
        challenge_nonce=nonce,
        device_id=device_id,
        device_name=dev["name"],
        device_meta=safe_meta,
        source_package=source_pkg,
        marker=marker,
        status=status,
        failure_reason=failure_reason,
        observed_at_ms=observed_at_ms,
        device_clock_ms=device_clock_ms,
        challenge_issued_at_ms=issued_ms,
        email_sent_at_ms=challenge.get("email_sent_at_ms"),
        delivery_latency_ms=delivery_latency_ms,
        clock_consistent=clock_consistent,
        clock_note=clock_note,
        signature_status=signature_status,
        public_key_fingerprint=dev.get("public_key_fingerprint"),
        verification_origin="offline_imported_device_evidence",
        verification_origin_label="Offline Imported Device Evidence (Zero-Debugging Companion)",
        smtp_separate_proof=True,
        imported_at=time.time(),
        checks=dict(
            schema="valid",
            challenge_identity="matched",
            expiry="valid",
            device_reference="registered_active",
            replay_protection="unique_consumed",
            clock_consistency="consistent" if clock_consistent else "skew_detected",
            signature=signature_status,
        ),
    )

    # Mark challenge consumed (single-use replay protection)
    challenge["consumed_at"] = record["imported_at"]
    challenge["status"] = status
    challenge["evidence_id"] = ev_id
    _save_kind("mobile_challenge", challenge["id"], challenge)

    # Save evidence record & update companion device stats
    _save_kind("mobile_companion_evidence", ev_id, record)
    dev["last_seen"] = record["imported_at"]
    if safe_meta:
        dev["device_meta"] = safe_meta
    dev["events"] = [record, *dev.get("events", [])][:25]
    _save_companion(dev)

    # Link to Run / Agent 04 / Agent 05 / Centralized Logs / Record Explorer
    record["linked_to_run"] = _attach_evidence_to_run(record)
    return record


def verify_companion_report(cid: str, bearer_token: str, payload: dict) -> dict:
    """Optional Live Mode: authenticate companion bearer token and record a marker-only event."""
    rec = _get_companion(cid)
    require(not rec.get("revoked"), "Companion device token has been revoked", 403)
    require(rec.get("enabled", True), "Companion monitoring is currently disabled", 403)
    require(isinstance(bearer_token, str) and len(bearer_token) >= 24, "Missing companion bearer token", 401)
    require(hmac.compare_digest(rec["token_hash"], _hash_token(bearer_token)), "Invalid companion token", 403)

    package = str(payload.get("package", "")).strip()
    marker = str(payload.get("marker", "")).strip()
    require(_PKG_RE.fullmatch(package), "Invalid source package")
    require(_MARKER_RE.fullmatch(marker),
            "Companion accepts only designated AEROTEST-* synthetic markers")
    if rec.get("expected_marker"):
        require(marker == rec["expected_marker"], "Marker does not match configured test marker", 409)
    arrived_ms = int(payload.get("arrived_at_ms", round(time.time() * 1000)))
    sent_at = payload.get("sent_at")
    latency_ms = max(0, round(arrived_ms - float(sent_at) * 1000)) if sent_at else None
    run_id = str(payload.get("run_id") or "unbound").strip()
    test_id = str(payload.get("test_id") or f"MOB-LIVE-{uid()[:6].upper()}").strip()

    event = dict(
        id=uid(),
        run_id=run_id,
        test_id=test_id,
        companion_id=cid,
        device_id=cid,
        device_name=rec["name"],
        package=package,
        source_package=package,
        marker=marker,
        status="passed",
        matched=True,
        arrived_at_ms=arrived_ms,
        observed_at_ms=arrived_ms,
        received_at=time.time(),
        imported_at=time.time(),
        latency_ms=latency_ms,
        delivery_latency_ms=latency_ms,
        clock_consistent=True,
        signature_status="bearer_token_authenticated",
        transport="zero_debug_companion_live",
        verification_origin="live_companion_push",
        verification_origin_label="Live Companion Push (Authenticated HTTPS Bridge)",
        smtp_separate_proof=True,
        scope="NotificationListenerService marker verification only (not UI automation)",
    )
    rec["last_seen"] = time.time()
    rec["events"] = [event, *rec.get("events", [])][:25]
    _save_companion(rec)
    _save_kind("mobile_companion_evidence", event["id"], event)
    _attach_evidence_to_run(event)
    return event


def register(api):
    @api.get("/mobile/companion/devices")
    def companion_list():
        return dict(
            devices=[_public_companion(d) for d in _load_companions()],
            **_artifact_status(),
        )

    @api.post("/mobile/companion/devices")
    def companion_register():
        fields = object_fields()
        name = check(str(fields.get("name", "")).strip())
        require(0 < len(name) <= 60, "Enter a companion device label")
        marker = str(fields.get("expected_marker", "")).strip()
        if marker:
            require(_MARKER_RE.fullmatch(marker), "Marker must start with AEROTEST-")
        pub_pem, pub_fp = _normalize_public_key(str(fields.get("public_key_pem") or fields.get("public_key") or ""))
        token = "atc_" + secrets.token_urlsafe(32)
        rec = dict(
            id=uid(),
            name=name,
            expected_marker=marker,
            public_key_pem=pub_pem,
            public_key_fingerprint=pub_fp,
            enabled=True,
            revoked=False,
            created_at=time.time(),
            last_seen=None,
            token_hash=_hash_token(token),
            events=[],
        )
        _save_companion(rec)
        # Return token ONCE on creation; never stored in plaintext or returned again.
        return dict(device=_public_companion(rec), one_time_token=token), 201

    @api.post("/mobile/companion/devices/<cid>/enroll-key")
    def companion_enroll_key(cid):
        rec = _get_companion(cid)
        require(not rec.get("revoked"), "Revoked device cannot enroll a key", 409)
        fields = object_fields()
        raw_key = str(fields.get("public_key_pem") or fields.get("public_key") or "").strip()
        require(raw_key, "Provide the Android Keystore ECDSA P-256 public key (PEM or Base64)")
        pub_pem, pub_fp = _normalize_public_key(raw_key)
        rec["public_key_pem"] = pub_pem
        rec["public_key_fingerprint"] = pub_fp
        rec["key_enrolled_at"] = time.time()
        _save_companion(rec)
        return _public_companion(rec)

    @api.post("/mobile/companion/devices/<cid>/toggle")
    def companion_toggle(cid):
        rec = _get_companion(cid)
        require(not rec.get("revoked"), "Revoked device cannot be re-enabled", 409)
        fields = object_fields()
        rec["enabled"] = bool(fields.get("enabled", not rec.get("enabled", True)))
        if "expected_marker" in fields:
            m = str(fields["expected_marker"]).strip()
            if m:
                require(_MARKER_RE.fullmatch(m), "Marker must start with AEROTEST-")
            rec["expected_marker"] = m
        _save_companion(rec)
        return _public_companion(rec)

    @api.post("/mobile/companion/devices/<cid>/revoke")
    def companion_revoke(cid):
        rec = _get_companion(cid)
        rec["revoked"] = True
        rec["enabled"] = False
        rec["revoked_at"] = time.time()
        _save_companion(rec)
        return _public_companion(rec)

    @api.get("/mobile/companion/challenges")
    def companion_challenges_list():
        run_id = request.args.get("run_id", "").strip()
        items = _load_kind("mobile_challenge")
        if run_id:
            items = [c for c in items if c.get("run_id") == run_id]
        now_ms = round(time.time() * 1000)
        for c in items:
            if c.get("status") == "active" and now_ms > int(c.get("expires_at_ms", 0)):
                c["status"] = "expired"
        return dict(challenges=items[:30])

    @api.post("/mobile/companion/challenges")
    def companion_challenge_create():
        return create_qr_challenge(object_fields()), 201

    @api.post("/mobile/companion/challenges/<ch_id>/mark-email-sent")
    def companion_challenge_mark_email(ch_id):
        ch = _get_kind("mobile_challenge", ch_id, "mobile challenge")
        ch["email_sent_at_ms"] = round(time.time() * 1000)
        _save_kind("mobile_challenge", ch_id, ch)
        return ch

    @api.get("/mobile/companion/challenges/<ch_id>/qr")
    def companion_challenge_qr(ch_id):
        ch = _get_kind("mobile_challenge", ch_id, "mobile challenge")
        png = _generate_challenge_qr_png(ch["qr_payload"])
        return Response(
            png,
            mimetype="image/png",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
            },
        )

    @api.get("/mobile/companion/evidence")
    def companion_evidence_list():
        run_id = request.args.get("run_id", "").strip()
        items = _load_kind("mobile_companion_evidence")
        if run_id:
            items = [e for e in items if e.get("run_id") == run_id]
        return dict(evidence=items[:50])

    @api.post("/mobile/companion/evidence/import")
    def companion_evidence_import():
        if "file" in request.files:
            f = request.files["file"]
            raw = f.read(128 * 1024)
            require(len(raw) < 128 * 1024, "Evidence JSON file exceeds 128 KiB limit", 413)
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise Problem("Uploaded evidence file is not valid UTF-8 JSON", 400) from None
        else:
            data = object_fields()
            if "evidence" in data and isinstance(data["evidence"], dict):
                data = data["evidence"]
        return import_offline_evidence(data), 201

    @api.get("/mobile/companion/evidence/<eid>/report")
    def companion_evidence_report(eid):
        ev = _get_kind("mobile_companion_evidence", eid, "companion evidence")
        return Response(
            json.dumps(ev, indent=2, sort_keys=True),
            mimetype="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="companion-evidence-{eid}.json"',
                "Cache-Control": "no-store",
            },
        )

    @api.get("/mobile/companion/download/apk")
    def companion_download_apk():
        require(SIGNED_APK_PATH.is_file(),
                "No signed APK is built on this managed laptop (Android SDK/Gradle unavailable). Download the sanitized Android source package instead.", 404)
        info = _inspect_apk(SIGNED_APK_PATH)
        require(info["valid_apk"], "Placed APK file is not a valid Android package", 409)
        resp = send_file(SIGNED_APK_PATH, as_attachment=True, download_name=SIGNED_APK_PATH.name,
                         mimetype="application/vnd.android.package-archive")
        resp.headers["X-AEROTEST-SHA256"] = info["sha256"]
        resp.headers["X-AEROTEST-APK-VERSION"] = info["version_name"]
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @api.get("/mobile/companion/download/source")
    def companion_download_source():
        if not SOURCE_ZIP_PATH.is_file():
            android_dir = db.ROOT / "mobile_companion_android"
            if android_dir.is_dir():
                import zipfile
                SOURCE_ZIP_PATH.parent.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(SOURCE_ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as zf:
                    for p in sorted(android_dir.rglob("*")):
                        if p.is_file() and ".gradle" not in p.parts and "build" not in p.parts:
                            zf.write(p, f"mobile_companion_android/{p.relative_to(android_dir).as_posix()}")
        require(SOURCE_ZIP_PATH.is_file(), "Standalone companion source package has not been generated yet.", 404)
        sha = hashlib.sha256(SOURCE_ZIP_PATH.read_bytes()).hexdigest()
        resp = send_file(SOURCE_ZIP_PATH, as_attachment=True, download_name=SOURCE_ZIP_PATH.name,
                         mimetype="application/zip")
        resp.headers["X-AEROTEST-SHA256"] = sha
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @api.post("/mobile/companion/report")
    def companion_report():
        fields = object_fields()
        auth = request.headers.get("Authorization", "")
        token = auth[7:].strip() if auth.startswith("Bearer ") else str(fields.get("token", "")).strip()
        cid = str(fields.get("device_id", "")).strip()
        return verify_companion_report(cid, token, fields), 201
