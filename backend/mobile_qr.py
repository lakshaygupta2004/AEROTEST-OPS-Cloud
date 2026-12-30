"""Native Android 11+ ADB Wi-Fi QR-code pairing (pure Python, zero Node.js, zero USB).

Implements the official Android ADB Wi-Fi QR payload protocol:
    WIFI:T:ADB;S:studio-<random-name>;P:<random-secret>;;

Security invariants:
- Cryptographically secure random alphanumeric service name and secret via `secrets`.
- Pairing secret and QR payload stay strictly in process memory and are NEVER logged,
  persisted, or returned in JSON status responses.
- QR PNG responses carry Cache-Control: no-store, no-cache, must-revalidate.
- Only the exact randomized `_adb-tls-pairing._tcp` service name encoded in the active
  QR session is matched; arbitrary discovered devices are never selected.
- Pairing secret is passed to `adb pair` strictly over subprocess stdin (never argv).
- Separate `_adb-tls-connect._tcp` service is resolved for the paired device IP and
  verified online (`adb get-state == 'device'`) before marking Connected.
"""
import io
import ipaddress
import re
import secrets
import socket
import string
import threading
import time
from flask import Response

from . import mobile_wireless as mw
from .db import Problem, require, uid
from .request_fields import object_fields

_ALNUM = string.ascii_letters + string.digits
_QR_LOCK = threading.RLock()
_QR_SESSIONS = {}

STATE_LABELS = {
    "generating_qr": "Generating QR",
    "ready_to_scan": "Ready to scan",
    "waiting_for_device": "Waiting for device",
    "device_discovered": "Device discovered",
    "pairing_in_progress": "Pairing in progress",
    "establishing_connection": "Establishing connection",
    "connected": "Connected",
    "expired": "Expired",
    "network_unreachable": "Network unreachable",
    "pairing_failed": "Pairing failed",
}


def build_qr_payload(service_name: str, secret: str) -> str:
    """Build official Android ADB Wi-Fi QR payload string."""
    require(bool(re.fullmatch(r"studio-[A-Za-z0-9]{8,32}", service_name)), "Invalid QR service name")
    require(bool(re.fullmatch(r"[A-Za-z0-9]{8,32}", secret)), "Invalid QR pairing secret")
    return f"WIFI:T:ADB;S:{service_name};P:{secret};;"


def generate_qr_png(payload: str) -> bytes:
    """Render QR code locally as PNG bytes in memory using python-qrcode + Pillow."""
    try:
        import qrcode
    except ModuleNotFoundError:
        raise Problem("Install qrcode[pil] in the project Python environment", 503) from None
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=3,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def parse_mdns_services(raw_text: str) -> list[dict]:
    """Parse `adb mdns services` output into structured entries."""
    services = []
    for line in (raw_text or "").splitlines():
        line = line.strip()
        if not line or line.lower().startswith("list of "):
            continue
        parts = line.split()
        if len(parts) < 3:
            continue
        name = parts[0].strip()
        reg_type = parts[1].strip().rstrip(".")
        endpoint = parts[2].strip()
        m = re.fullmatch(r"(\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5})", endpoint)
        if not m:
            continue
        host, port = m.group(1), int(m.group(2))
        try:
            ip = ipaddress.IPv4Address(host)
            if not (ip.is_private or ip.is_loopback) or not (1024 <= port <= 65535):
                continue
        except ValueError:
            continue
        services.append(dict(name=name, type=reg_type, host=str(ip), port=port, endpoint=f"{ip}:{port}"))
    return services


def list_mdns_services() -> tuple[bool, list[dict], str]:
    """Query local ADB mDNS daemon. Returns (mdns_ok, services, diagnostic_detail)."""
    try:
        rc_chk, out_chk, err_chk = mw._adb_run(["mdns", "check"], timeout=6)
        if rc_chk != 0:
            return False, [], "Local ADB mDNS discovery daemon is unavailable. Use Manual Pairing or check local firewall."
        rc, out, err = mw._adb_run(["mdns", "services"], timeout=6)
        if rc != 0:
            return False, [], "ADB mDNS query failed. Verify local network permissions."
        return True, parse_mdns_services(out), (out_chk or "mDNS ready").strip()
    except Problem as exc:
        return False, [], str(exc)


def _local_ipv4() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            return sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def _purge_sessions(now=None):
    now = now or time.time()
    with _QR_LOCK:
        for sid, sess in list(_QR_SESSIONS.items()):
            # Purge completed/expired/cancelled sessions older than 5 minutes
            if sess["state"] in ("connected", "expired", "pairing_failed", "network_unreachable") or sess["cancelled"]:
                if now - sess["updated_at"] > 300:
                    _QR_SESSIONS.pop(sid, None)
            elif now >= sess["expires_at"]:
                sess["state"] = "expired"
                sess["detail"] = "QR pairing session expired before a matching device was discovered. Click Regenerate QR to try again."
                sess["updated_at"] = now
                sess["secret"] = ""
                sess["png"] = b""
                sess["stop"].set()


def _public_session(sess: dict) -> dict:
    """Return safe public status ONLY — never exposes secret, QR payload, or PNG bytes."""
    remaining = max(0, int(round(sess["expires_at"] - time.time())))
    if sess["state"] in ("connected", "expired", "pairing_failed", "network_unreachable") or sess["cancelled"]:
        remaining = 0
    return dict(
        session_id=sess["id"],
        service_name=sess["service_name"],
        state=sess["state"],
        state_label=STATE_LABELS.get(sess["state"], sess["state"]),
        detail=sess["detail"],
        diagnostics=sess["diagnostics"],
        expires_at=sess["expires_at"],
        remaining_seconds=remaining,
        cancelled=sess["cancelled"],
        mdns_ok=sess["mdns_ok"],
        laptop_ip=sess["laptop_ip"],
        discovered_endpoint=sess.get("discovered_endpoint"),
        device=sess.get("device"),
        u2_ready=sess.get("u2_ready"),
        has_qr=bool(sess.get("png")) and sess["state"] in ("generating_qr", "ready_to_scan", "waiting_for_device"),
    )


def _auto_register_connected_device(serial: str, host: str, port: int, meta: dict, u2_ready: bool) -> dict:
    """Auto-register or update a QR-paired device and make it active, preserving prior devices."""
    devices = mw._load_devices()
    # Match existing remembered device by model+manufacturer+host or serial
    existing = next(
        (d for d in devices if d.get("host") == host or (meta.get("model") and meta["model"] != "Android Device" and d.get("model") == meta["model"] and d.get("manufacturer") == meta.get("manufacturer"))),
        None,
    )
    for d in devices:
        if d.get("active"):
            d["active"] = False
            mw._save_device(d)

    if existing:
        existing.update(
            host=host,
            port=port,
            serial=serial,
            status="connected",
            active=True,
            paired_via="qr",
            paired_at=time.time(),
            last_checked=time.time(),
            u2_ready=u2_ready,
            **meta,
        )
        return mw._save_device(existing)

    alias = f"{meta.get('manufacturer', '').strip()} {meta.get('model', 'Android Device')}".strip()
    dev = dict(
        id=uid(),
        name=alias[:60] or "Android Device",
        host=host,
        port=port,
        serial=serial,
        default_package="com.google.android.gm",
        status="connected",
        active=True,
        paired_via="qr",
        paired_at=time.time(),
        last_checked=time.time(),
        created_at=time.time(),
        u2_ready=u2_ready,
        **meta,
    )
    return mw._save_device(dev)


def _resolve_tls_connect(paired_host: str, stop_evt: threading.Event, wait_seconds: float = 14.0):
    """Resolve the separate _adb-tls-connect._tcp service (or auto-connected ADB TLS serial) for the exact paired IP."""
    deadline = time.monotonic() + wait_seconds
    while not stop_evt.is_set() and time.monotonic() < deadline:
        # 1. Check separate _adb-tls-connect._tcp mDNS service matching exact paired IP
        ok, services, _ = list_mdns_services()
        if ok:
            conn_match = next(
                (sv for sv in services if sv["type"] == "_adb-tls-connect._tcp" and sv["host"] == paired_host),
                None,
            )
            if conn_match:
                return conn_match["endpoint"], conn_match["host"], conn_match["port"], False
        # 2. Check if ADB daemon already auto-attached the TLS device for this host
        for d in mw._discover_adb():
            if d["state"] == "device" and (d["serial"].startswith(paired_host + ":") or "_adb-tls-connect._tcp" in d["serial"]):
                port = int(d["serial"].rsplit(":", 1)[1]) if d["serial"].startswith(paired_host + ":") and d["serial"].rsplit(":", 1)[1].isdigit() else 5555
                return d["serial"], paired_host, port, True
        stop_evt.wait(0.8)
    return None, paired_host, None, False


def _run_qr_worker(sid: str):
    """Background discovery -> exact match -> stdin pair -> TLS connect -> UIAutomator2 init."""
    with _QR_LOCK:
        sess = _QR_SESSIONS.get(sid)
        if not sess:
            return
        stop_evt = sess["stop"]

    def set_state(state: str, detail: str, **extra):
        with _QR_LOCK:
            if sid not in _QR_SESSIONS:
                return
            s = _QR_SESSIONS[sid]
            s["state"] = state
            s["detail"] = detail
            s["updated_at"] = time.time()
            s.update(extra)

    # Initial mDNS health check
    mdns_ok, _, mdns_detail = list_mdns_services()
    if not mdns_ok:
        set_state(
            "network_unreachable",
            "Local ADB mDNS service discovery is unavailable. Switch to 'Pair with Code (Manual Fallback)' or check network permissions.",
            mdns_ok=False,
            diagnostics=[
                mdns_detail,
                "QR pairing relies on local mDNS broadcasts and cannot bypass Wi-Fi client isolation, corporate firewall restrictions, or disabled mDNS.",
            ],
        )
        return

    set_state("ready_to_scan", "Open Settings → Developer options → Wireless debugging → Pair device with QR code and scan.", mdns_ok=True)
    # After 2 seconds move to waiting_for_device while actively polling mDNS
    first_poll = True
    while not stop_evt.is_set():
        with _QR_LOCK:
            sess = _QR_SESSIONS.get(sid)
            if not sess or sess["cancelled"]:
                return
            if time.time() >= sess["expires_at"]:
                sess["state"] = "expired"
                sess["detail"] = "QR code expired. Click Regenerate QR to create a fresh one-time pairing session."
                sess["secret"] = ""
                sess["png"] = b""
                sess["updated_at"] = time.time()
                return
            expected_name = sess["service_name"]

        ok, services, detail = list_mdns_services()
        if not ok:
            set_state(
                "network_unreachable",
                "mDNS discovery stopped responding. Check Wi-Fi connectivity or use Manual Pairing.",
                mdns_ok=False,
                diagnostics=[detail, "Ensure phone and laptop are on the same non-isolated Wi-Fi or personal hotspot."],
            )
            return

        # Match ONLY the exact randomized service name encoded in this session's QR
        match = next(
            (sv for sv in services if sv["type"] == "_adb-tls-pairing._tcp" and sv["name"] == expected_name),
            None,
        )
        if match:
            paired_host, pair_port = match["host"], match["port"]
            set_state(
                "device_discovered",
                f"Matched QR pairing service on {paired_host}:{pair_port}. Starting secure pairing...",
                discovered_endpoint=match["endpoint"],
            )
            with _QR_LOCK:
                secret = _QR_SESSIONS[sid]["secret"]
                # Clear QR image immediately once discovered (one-time use!)
                _QR_SESSIONS[sid]["png"] = b""
                _QR_SESSIONS[sid]["secret"] = ""
            if not secret or stop_evt.is_set():
                return

            set_state("pairing_in_progress", f"Pairing securely with {paired_host}:{pair_port} via native ADB...")
            try:
                # Pass pairing secret ONLY via stdin — never in argv, never logged!
                rc, out, err = mw._adb_run(["pair", f"{paired_host}:{pair_port}"], stdin_text=secret + "\n", timeout=20)
            except Problem as exc:
                set_state(
                    "network_unreachable" if exc.status == 504 else "pairing_failed",
                    "Pairing timed out or network blocked peer-to-peer connection. Verify both devices share a non-isolated Wi-Fi."
                    if exc.status == 504 else "Native ADB pairing failed. Regenerate QR and scan again.",
                    diagnostics=[
                        f"Laptop IP: {sess['laptop_ip']} · Discovered phone IP: {paired_host}",
                        "QR pairing cannot bypass corporate Wi-Fi AP/client isolation or firewall blocks.",
                    ],
                )
                return
            finally:
                secret = ""

            combined = (out + " " + err).lower()
            if rc != 0 or "successfully paired" not in combined:
                set_state(
                    "pairing_failed",
                    "ADB rejected or could not complete wireless pairing. Regenerate QR and retry.",
                    diagnostics=[
                        f"Discovered pairing endpoint {paired_host}:{pair_port} did not complete pairing.",
                        "Keep the phone screen unlocked on Wireless Debugging until pairing finishes.",
                    ],
                )
                return

            # Step 9: Resolve separate _adb-tls-connect._tcp service for this paired device
            set_state("establishing_connection", f"Paired with {paired_host}! Resolving TLS connection service...")
            serial, host, cport, already_online = _resolve_tls_connect(paired_host, stop_evt, wait_seconds=14.0)
            if stop_evt.is_set():
                return
            if not serial:
                set_state(
                    "network_unreachable",
                    f"Device paired at {paired_host}, but its Wireless Debugging TLS connection port could not be discovered.",
                    diagnostics=[
                        "Verify Wireless Debugging stayed enabled on the phone.",
                        "If corporate Wi-Fi blocks peer-to-peer ports or mDNS, connect both devices to a personal hotspot or enter the 5-digit Connect port manually.",
                    ],
                )
                return

            if not already_online:
                try:
                    c_rc, c_out, c_err = mw._adb_run(["connect", serial], timeout=15)
                except Problem:
                    set_state("network_unreachable", f"Timed out connecting to {serial}. Check local Wi-Fi isolation.")
                    return
                c_txt = (c_out + " " + c_err).lower()
                if c_rc != 0 or ("connected to" not in c_txt and "already connected" not in c_txt):
                    set_state("network_unreachable", f"Paired successfully, but ADB could not reach {serial}.")
                    return

            # Strictly verify online ADB state ('device') — never mark offline as connected!
            st_rc, st_out, _ = mw._adb_run(["-s", serial, "get-state"], timeout=8)
            if st_rc != 0 or st_out.strip() != "device":
                mw._adb_run(["disconnect", serial], timeout=6)
                set_state(
                    "network_unreachable",
                    f"Device at {serial} reported offline/unauthorized state. Keep Wireless Debugging active and retry.",
                )
                return

            meta = mw._probe_device_metadata(serial)
            u2_ready = False
            try:
                mw._connect_u2(serial)
                u2_ready = True
            except Problem:
                u2_ready = False

            dev = _auto_register_connected_device(serial, host, cport or 5555, meta, u2_ready)
            set_state(
                "connected",
                f"Connected to {dev['manufacturer']} {dev['model']} (Android {dev['android_version']}) at {serial}.",
                device=dev,
                u2_ready=u2_ready,
                diagnostics=[
                    f"UIAutomator2 initialized: {'Yes' if u2_ready else 'Pending first screen action'}",
                    "Device saved for one-click reconnection.",
                ],
            )
            return

        if first_poll:
            first_poll = False
            stop_evt.wait(1.0)
            if not stop_evt.is_set():
                with _QR_LOCK:
                    if sid in _QR_SESSIONS and _QR_SESSIONS[sid]["state"] == "ready_to_scan":
                        _QR_SESSIONS[sid]["state"] = "waiting_for_device"
                        _QR_SESSIONS[sid]["detail"] = "Waiting for your Android phone to scan the QR code and advertise its pairing service..."
                        _QR_SESSIONS[sid]["updated_at"] = time.time()
        else:
            stop_evt.wait(0.8)


def create_qr_session(*, ttl_seconds: int = 120, start_worker: bool = True) -> dict:
    """Create a fresh one-time in-memory native Android ADB QR pairing session."""
    _purge_sessions()
    ttl = max(30, min(300, int(ttl_seconds)))
    # Cancel any prior active QR sessions so only one pairing flow runs at a time
    with _QR_LOCK:
        for existing in _QR_SESSIONS.values():
            if existing["state"] in ("generating_qr", "ready_to_scan", "waiting_for_device", "device_discovered"):
                existing["cancelled"] = True
                existing["secret"] = ""
                existing["png"] = b""
                existing["stop"].set()

    service_name = "studio-" + "".join(secrets.choice(_ALNUM) for _ in range(12))
    secret = "".join(secrets.choice(_ALNUM) for _ in range(12))
    payload = build_qr_payload(service_name, secret)
    png_bytes = generate_qr_png(payload)
    now = time.time()
    sid = uid()
    laptop_ip = _local_ipv4()
    sess = dict(
        id=sid,
        service_name=service_name,
        secret=secret,
        png=png_bytes,
        state="generating_qr",
        detail="Generating native Android ADB Wi-Fi QR code...",
        diagnostics=[
            f"Laptop local IPv4: {laptop_ip}",
            "Phone and laptop must share the same non-isolated Wi-Fi or personal hotspot. QR pairing cannot bypass Wi-Fi client isolation or corporate firewall blocks.",
        ],
        created_at=now,
        updated_at=now,
        expires_at=now + ttl,
        cancelled=False,
        mdns_ok=True,
        laptop_ip=laptop_ip,
        discovered_endpoint=None,
        device=None,
        u2_ready=None,
        stop=threading.Event(),
    )
    with _QR_LOCK:
        _QR_SESSIONS[sid] = sess
    if start_worker:
        t = threading.Thread(target=_run_qr_worker, args=(sid,), daemon=True, name=f"adb-qr-{sid[:8]}")
        t.start()
    else:
        sess["state"] = "ready_to_scan"
        sess["detail"] = "Ready to scan."
    return _public_session(sess)


def get_qr_session(sid: str) -> dict:
    _purge_sessions()
    with _QR_LOCK:
        sess = _QR_SESSIONS.get(sid)
        require(sess, "Unknown or cleaned-up QR pairing session", 404)
        return _public_session(sess)


def get_qr_png(sid: str) -> bytes:
    _purge_sessions()
    with _QR_LOCK:
        sess = _QR_SESSIONS.get(sid)
        require(sess and not sess["cancelled"] and sess.get("png") and time.time() < sess["expires_at"],
                "QR code expired or unavailable. Generate a new QR code.", 410)
        return sess["png"]


def cancel_qr_session(sid: str) -> dict:
    with _QR_LOCK:
        sess = _QR_SESSIONS.get(sid)
        require(sess, "Unknown QR pairing session", 404)
        sess["cancelled"] = True
        sess["secret"] = ""
        sess["png"] = b""
        sess["stop"].set()
        if sess["state"] not in ("connected",):
            sess["state"] = "expired"
            sess["detail"] = "QR pairing cancelled by operator."
        sess["updated_at"] = time.time()
        return _public_session(sess)


def reconnect_remembered_device(did: str) -> dict:
    """Reconnect to a previously paired device, auto-resolving its current Android 11+ mDNS TLS port."""
    dev = mw._get_device(did)
    target_port = dev["port"]
    ok, services, _ = list_mdns_services()
    if ok:
        match = next(
            (sv for sv in services if sv["type"] == "_adb-tls-connect._tcp" and sv["host"] == dev["host"]),
            None,
        )
        if match:
            target_port = match["port"]
    return mw.connect_wireless(did, target_port)


def register_qr(api):
    @api.get("/mobile/devices/<did>/pairing-port")
    def pairing_port(did):
        dev = mw._get_device(did)
        ok, services, _ = list_mdns_services()
        ports = {sv["port"] for sv in services if sv["host"] == dev["host"]
                 and sv["type"] == "_adb-tls-pairing._tcp"}
        return dict(available=ok, port=next(iter(ports)) if ok and len(ports) == 1 else None)


    @api.post("/mobile/qr/start")
    def qr_start():
        fields = object_fields()
        ttl = fields.get("ttl_seconds", 120)
        return create_qr_session(ttl_seconds=ttl), 201

    @api.get("/mobile/qr/<sid>/status")
    def qr_status(sid):
        return get_qr_session(sid)

    @api.get("/mobile/qr/<sid>/image")
    def qr_image(sid):
        raw = get_qr_png(sid)
        return Response(
            raw,
            mimetype="image/png",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    @api.post("/mobile/qr/<sid>/cancel")
    def qr_cancel(sid):
        return cancel_qr_session(sid)

    @api.post("/mobile/devices/<did>/reconnect")
    def device_reconnect(did):
        return reconnect_remembered_device(did)
