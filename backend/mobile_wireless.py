"""Pure-Python wireless Android automation (uiautomator2 + adbutils).

Zero Node.js, zero npm, zero mandatory Appium Server, zero USB cable.
Uses Android 11+ Wireless Debugging (adb pair + adb connect) over approved LAN/loopback IPs.
Pairing codes are transient in memory only and are never stored or logged.
Notification checks inspect only designated synthetic markers/correlation IDs.
"""
import base64
import io
import ipaddress
import json
import os
import re
import subprocess
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from flask import Response, request

from . import db
from .db import Problem, check, connection, require, uid
from .request_fields import object_fields

_LOCK = threading.RLock()
_STOP_EVENTS = {}
_SENSITIVE_NOTIF = re.compile(
    r"(?i)\b(?:otp|one[- ]time|verification code|passcode|2fa|auth(?:entication)? code|pin is|cvv|password)\b|\b\d{4,8}\b"
)


def _adb_bin():
    try:
        import adbutils
        p = adbutils.adb_path()
        if p and Path(p).is_file():
            return p
    except Exception:
        pass
    import shutil
    return shutil.which("adb")


def runtime_info():
    import importlib.util
    from . import cloud
    adb_exe = _adb_bin()
    in_cloud = cloud.is_cloud()
    return dict(
        uiautomator2=bool(importlib.util.find_spec("uiautomator2")),
        adbutils=bool(importlib.util.find_spec("adbutils")),
        adb_available=False if in_cloud else bool(adb_exe),
        adb_path=None if in_cloud else (Path(adb_exe).name if adb_exe else None),
        node_required=False,
        usb_required=False,
        appium_required=False,
        cloud_lan_unavailable=in_cloud,
        cloud_note=(
            "Cloud container cannot reach a physical phone on a private Wi-Fi LAN. "
            "Use the Offline Signed Android Companion APK workflow for cloud notification verification, "
            "or run AEROTEST OPS on an authorized local station for LAN device control."
            if in_cloud else ""
        ),
    )


def _validate_lan_host(host, port):
    require(isinstance(host, str) and host.strip(), "Enter the device Wi-Fi IP address")
    host = host.strip()
    try:
        ip = ipaddress.IPv4Address(host)
    except ValueError:
        raise Problem("Enter a valid IPv4 address on your local Wi-Fi or loopback network") from None
    require(ip.is_private or ip.is_loopback, "Only local LAN or loopback Android addresses are permitted", 403)
    try:
        port = int(port)
    except (TypeError, ValueError):
        raise Problem("Enter a valid port number (1024-65535)") from None
    require(1024 <= port <= 65535, "Use an unprivileged port between 1024 and 65535")
    return str(ip), port


def _load_devices():
    with connection() as cx:
        rows = cx.execute("SELECT body FROM profiles WHERE kind='mobile_device' ORDER BY rowid DESC").fetchall()
    return [json.loads(r[0]) for r in rows]


def _get_device(did):
    with connection() as cx:
        row = cx.execute("SELECT body FROM profiles WHERE kind='mobile_device' AND id=?", (did,)).fetchone()
    require(row, "Unknown mobile device", 404)
    return json.loads(row[0])


def _save_device(dev):
    with connection() as cx:
        cx.execute("INSERT OR REPLACE INTO profiles VALUES(?,?,?)", (dev["id"], "mobile_device", json.dumps(dev)))
    return dev


def _active_device():
    devices = _load_devices()
    selected = next((d for d in devices if d.get("active")), None)
    return selected or (devices[0] if devices else None)


def _discover_adb():
    adb_exe = _adb_bin()
    if not adb_exe:
        return []
    try:
        out = subprocess.run([adb_exe, "devices", "-l"], capture_output=True, text=True, timeout=8)
    except Exception:
        return []
    found = []
    for line in out.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] in ("device", "offline", "unauthorized"):
            meta = dict(serial=parts[0], state=parts[1], transport="wifi" if ":" in parts[0] else "emulator" if parts[0].startswith("emulator-") else "other")
            for tok in parts[2:]:
                if ":" in tok:
                    k, _, v = tok.partition(":")
                    if k in ("model", "device", "product"):
                        meta[k] = v
            found.append(meta)
    return found


def _adb_run(args, *, stdin_text=None, timeout=15):
    adb_exe = _adb_bin()
    require(adb_exe, "ADB platform tools unavailable (install adbutils or Android platform-tools)", 503)
    try:
        # Use binary mode so Windows never converts LF (\n) to CRLF (\r\n) on stdin;
        # trailing \r breaks Android adb pair SPAKE2 password verification!
        stdin_bytes = (stdin_text.replace("\r\n", "\n").encode("utf-8") if stdin_text is not None else None)
        proc = subprocess.run(
            [adb_exe, *args],
            input=stdin_bytes,
            capture_output=True,
            timeout=timeout,
        )
        out = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
        err = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
        return proc.returncode, out, err
    except subprocess.TimeoutExpired:
        raise Problem("Device connection timed out. Check Wi-Fi and Wireless Debugging on the phone.", 504) from None
    except OSError:
        raise Problem("Unable to run local ADB binary", 503) from None


def _connect_u2(serial):
    try:
        import uiautomator2 as u2
    except ModuleNotFoundError:
        raise Problem("Install uiautomator2 in the project Python environment", 503) from None
    try:
        dev = u2.connect(serial)
        _ = dev.info
        return dev
    except Exception as exc:
        raise Problem("Unable to connect to Android UIAutomator2 agent on device: " + type(exc).__name__, 502) from None


def _probe_device_metadata(serial):
    def prop(name):
        code, out, _ = _adb_run(["-s", serial, "shell", "getprop", name], timeout=8)
        return out.strip() if code == 0 else ""

    code, size_out, _ = _adb_run(["-s", serial, "shell", "wm", "size"], timeout=8)
    res = ""
    if code == 0:
        m = re.search(r"(\d+x\d+)", size_out)
        res = m.group(1) if m else ""
    return dict(
        manufacturer=prop("ro.product.manufacturer") or "Unknown",
        model=prop("ro.product.model") or "Android Device",
        android_version=prop("ro.build.version.release") or "Unknown",
        sdk=prop("ro.build.version.sdk") or "",
        resolution=res or "Unknown",
    )


def pair_wireless(did, pair_port, pairing_code):
    """Pair Android 11+ device over Wi-Fi. Pairing code is NEVER logged or stored."""
    dev = _get_device(did)
    host, pport = _validate_lan_host(dev["host"], pair_port)
    require(isinstance(pairing_code, str) and re.fullmatch(r"\d{6}", pairing_code.strip()),
            "Enter the 6-digit Wireless Debugging pairing code")
    code_val = pairing_code.strip()
    rc, out, err = _adb_run(["pair", f"{host}:{pport}"], stdin_text=code_val + "\n", timeout=20)
    # Never echo pairing code back in any message
    combined = (out + " " + err).replace(code_val, "[redacted]").strip()
    ok = rc == 0 and "successfully paired" in combined.lower()
    if not ok:
        # Do not forward raw ADB diagnostics or retry a one-time code.
        if "protocol fault" in combined.lower():
            raise Problem("ADB lost the pairing response. Check Paired devices on the phone. If this PC appears, use Reconnect. Otherwise reopen Pair device with pairing code and enter both the new port and code while the dialog stays open.", 502)
        raise Problem("Wireless pairing failed. Check the registered IP and enter the port and code together from a fresh pairing dialog.", 502)
    dev["paired_at"] = time.time()
    dev["status"] = "paired"
    _save_device(dev)
    return dict(ok=True, status="paired", device=dev)


def connect_wireless(did, connect_port=None):
    dev = _get_device(did)
    port = connect_port if connect_port is not None else dev["port"]
    host, port = _validate_lan_host(dev["host"], port)
    serial = f"{host}:{port}"
    # ADB may retain a stale offline transport after Wi-Fi changes.
    for attempt in range(2):
        try:
            _, out, err = _adb_run(["connect", serial], timeout=15)
            rc, state, detail = _adb_run(["-s", serial, "get-state"], timeout=8)
        except Problem:
            dev.update(status="offline", last_checked=time.time())
            _save_device(dev)
            raise
        if rc == 0 and state.strip() == "device":
            break
        diagnostic = " ".join((out, err, state, detail)).lower()
        auth = "unauthorized" in diagnostic or "authenticate" in diagnostic
        if attempt == 0 and not auth and "offline" in diagnostic:
            _adb_run(["disconnect", serial], timeout=6)
            continue
        dev.update(status="unauthorized" if auth else "offline", last_checked=time.time())
        _save_device(dev)
        if auth:
            raise Problem("ADB authorization failed. Unlock the phone and pair this computer again using Wireless debugging.", 502)
        if "offline" in diagnostic:
            raise Problem("ADB still reports the phone offline. Check Paired devices on the phone, pair again if needed, then use the current Wireless debugging IP address & port.", 502)
        raise Problem("ADB could not reach the phone. Check both devices are on the same Wi-Fi. Copy the port from the main Wireless debugging screen, separate from the pairing dialog.", 502)
    meta = _probe_device_metadata(serial)
    dev.update(port=port, serial=serial, status="connected", last_checked=time.time(), **meta)
    _save_device(dev)
    return dev


def disconnect_wireless(did):
    dev = _get_device(did)
    serial = dev.get("serial") or f"{dev['host']}:{dev['port']}"
    _adb_run(["disconnect", serial], timeout=10)
    dev["status"] = "disconnected"
    dev["last_checked"] = time.time()
    _save_device(dev)
    return dev


def _parse_notifications_dumpsys(raw_text, target_package, marker, exact_title=""):
    """Extract ONLY notifications matching target_package AND designated synthetic marker/title.

    Unrelated notifications, OTPs, and personal content are strictly ignored and discarded.
    """
    matches = []
    # Split NotificationRecord blocks from dumpsys notification --noredact
    blocks = re.split(r"(?=NotificationRecord\()", raw_text)
    for blk in blocks:
        if "NotificationRecord(" not in blk:
            continue
        pkg_m = re.search(r"pkg=([a-zA-Z0-9._-]+)", blk)
        if not pkg_m or pkg_m.group(1) != target_package:
            continue
        # Extract android.title and android.text
        t_m = re.search(r"android\.title=String\s*\(([^)\r\n]{1,200})\)", blk)
        x_m = re.search(r"android\.text=String\s*\(([^)\r\n]{1,400})\)", blk)
        title = (t_m.group(1) if t_m else "").strip()
        text = (x_m.group(1) if x_m else "").strip()
        haystack = f"{title} {text}"
        # Strict marker/title filter: never surface non-matching notifications!
        if marker and marker not in haystack:
            continue
        if exact_title and exact_title not in title and exact_title not in text:
            continue
        if not marker and not exact_title:
            continue
        post_m = re.search(r"postTime=(\d+)", blk)
        key_m = re.search(r"key=([^\s\r\n]+)", blk)
        # Double-guard: never record anything resembling an OTP/secret outside the synthetic marker
        safe_title = title if (marker and marker in title) or title == exact_title else "[designated-match]"
        safe_text = text if (marker and marker in text and not _SENSITIVE_NOTIF.search(text.replace(marker, ""))) else "[redacted-non-marker-content]"
        matches.append(dict(
            package=target_package,
            key=key_m.group(1) if key_m else "",
            title=safe_title,
            text=safe_text,
            post_time_ms=int(post_m.group(1)) if post_m else None,
            marker_matched=bool(marker and marker in haystack),
        ))
    return matches


def verify_notification(data, *, serial=None):
    """Observe designated synthetic Android notification via wireless ADB/uiautomator2."""
    dev = _active_device()
    if not serial:
        require(dev and dev.get("status") == "connected", "Connect a wireless Android device first", 503)
        serial = dev["serial"]
    package = data.get("package") or (dev.get("default_package") if dev else "") or "com.google.android.gm"
    require(isinstance(package, str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z0-9_]+)+", package),
            "Enter a valid Android package name (e.g. com.google.android.gm)")
    marker = (data.get("correlation_id") or data.get("marker") or "").strip()
    exact_title = (data.get("title") or "").strip()
    require(bool(marker) or bool(exact_title), "Provide a designated synthetic marker or correlation ID")
    if marker:
        require(re.fullmatch(r"[A-Za-z0-9._:-]{4,80}", marker), "Use an alphanumeric synthetic correlation marker")
    timeout = max(2, min(120, int(data.get("timeout", 25))))
    action = data.get("action", "observe")
    require(action in ("observe", "tap", "dismiss"), "Choose observe, tap, or dismiss")
    sent_at = data.get("sent_at")
    started = time.time()
    matches = []
    disconnected = False
    deadline = time.monotonic() + timeout
    while True:
        rc, out, err = _adb_run(["-s", serial, "shell", "dumpsys", "notification", "--noredact"], timeout=12)
        if rc != 0:
            disconnected = True
            break
        matches = _parse_notifications_dumpsys(out, package, marker, exact_title)
        if matches or time.monotonic() >= deadline:
            break
        time.sleep(1.5)

    arrived_at = time.time() if matches else None
    latency_ms = None
    if matches and sent_at:
        try:
            latency_ms = max(0, round((arrived_at - float(sent_at)) * 1000))
        except (TypeError, ValueError):
            latency_ms = None
    duplicate_count = len(matches)
    interaction_ok = None
    if matches and action in ("tap", "dismiss") and not disconnected:
        u2_dev = _connect_u2(serial)
        u2_dev.open_notification()
        time.sleep(0.6)
        needle = marker or exact_title
        node = u2_dev(textContains=needle)
        if node.exists(timeout=4):
            if action == "tap":
                node.click()
                interaction_ok = True
            else:
                bounds = node.info.get("bounds", {})
                if bounds:
                    cy = (bounds["top"] + bounds["bottom"]) // 2
                    u2_dev.swipe(bounds["left"] + 20, cy, bounds["right"] + 300, cy, 0.25)
                    interaction_ok = True
                else:
                    interaction_ok = False
        else:
            interaction_ok = False

    status = ("disconnected" if disconnected else
              "passed" if matches and (action == "observe" or interaction_ok) else
              "timeout" if not matches else "failed")
    record = dict(
        id=uid(),
        at=time.time(),
        serial=serial,
        device_name=dev["name"] if dev else serial,
        package=package,
        marker=marker or exact_title,
        action=action,
        status=status,
        received=bool(matches),
        count=duplicate_count,
        duplicate=duplicate_count > 1,
        arrival_at=arrived_at,
        latency_ms=latency_ms,
        elapsed_ms=round((time.time() - started) * 1000),
        interaction_ok=interaction_ok,
        disconnected=disconnected,
        matches=matches,
        transport="wireless_uiautomator2",
        smtp_separate_note="Device observation is verified independently from Gmail SMTP submission.",
    )
    with connection() as cx:
        cx.execute("INSERT OR REPLACE INTO profiles VALUES(?,?,?)", (record["id"], "mobile_run", json.dumps(record)))
    return record


def _list_history(limit=30):
    with connection() as cx:
        rows = cx.execute("SELECT body FROM profiles WHERE kind='mobile_run' ORDER BY rowid DESC LIMIT ?", (limit,)).fetchall()
    return [json.loads(r[0]) for r in rows]


def _extract_hierarchy_locators(xml_text):
    items = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items
    for node in root.iter("node"):
        rid = node.attrib.get("resource-id", "")
        text = node.attrib.get("text", "")
        desc = node.attrib.get("content-desc", "")
        cls = node.attrib.get("class", "")
        clickable = node.attrib.get("clickable") == "true"
        bounds = node.attrib.get("bounds", "")
        if not (rid or text or desc or clickable):
            continue
        # Never expose sensitive password or OTP values from hierarchy
        if node.attrib.get("password") == "true" or _SENSITIVE_NOTIF.search(text):
            text = "[redacted]"
        locator = (f'resourceId="{rid}"' if rid else
                   f'description="{desc}"' if desc else
                   f'text="{text}"' if text else f'className="{cls}"')
        items.append(dict(locator=locator, resource_id=rid, text=text[:80], content_desc=desc[:80],
                          class_name=cls.split(".")[-1], clickable=clickable, bounds=bounds))
        if len(items) >= 150:
            break
    return items


def register(api):
    @api.get("/mobile/devices")
    def list_devices():
        devices = _load_devices()
        discovered = _discover_adb()
        online = {d["serial"]: d["state"] for d in discovered}
        for d in devices:
            s = d.get("serial") or f"{d['host']}:{d['port']}"
            if s in online:
                d["live_state"] = online[s]
                d["status"] = "connected" if online[s] == "device" else online[s]
            elif d.get("status") == "connected":
                d["live_state"] = d["status"] = "offline"
        active = next((d for d in devices if d.get("active")), devices[0] if devices else None)
        return dict(runtime=runtime_info(), devices=devices, discovered=discovered, active=active)

    @api.post("/mobile/devices")
    def add_device():
        fields = object_fields()
        name = check(str(fields.get("name", "")).strip())
        require(0 < len(name) <= 60, "Enter a device name (1-60 chars)")
        host, port = _validate_lan_host(fields.get("host"), fields.get("port", 5555))
        pkg = str(fields.get("default_package", "com.google.android.gm")).strip()
        require(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z0-9_]+)+", pkg), "Invalid default package")
        devices = _load_devices()
        dev = dict(
            id=uid(),
            name=name,
            host=host,
            port=port,
            serial=f"{host}:{port}",
            default_package=pkg,
            status="registered",
            active=not devices,
            manufacturer="Unknown",
            model="Pending connection",
            android_version="Unknown",
            resolution="Unknown",
            created_at=time.time(),
        )
        _save_device(dev)
        return dev, 201

    @api.delete("/mobile/devices/<did>")
    def delete_device(did):
        dev = _get_device(did)
        if dev.get("status") == "connected":
            try:
                disconnect_wireless(did)
            except Exception:
                pass
        with connection() as cx:
            cx.execute("DELETE FROM profiles WHERE kind='mobile_device' AND id=?", (did,))
        return dict(ok=True)

    @api.post("/mobile/devices/<did>/select")
    def select_device(did):
        _get_device(did)
        for d in _load_devices():
            d["active"] = (d["id"] == did)
            _save_device(d)
        return _get_device(did)

    @api.post("/mobile/devices/<did>/pair")
    def pair_device(did):
        from . import cloud
        require(not cloud.is_cloud(), "LAN Wireless ADB pairing requires a local station on the same Wi-Fi; use Offline Signed Companion APK in Cloud mode", 403)
        fields = object_fields()
        return pair_wireless(did, fields.get("pair_port"), fields.get("pairing_code"))

    @api.post("/mobile/devices/<did>/connect")
    def connect_device(did):
        from . import cloud
        require(not cloud.is_cloud(), "LAN Wireless ADB connection requires a local station on the same Wi-Fi; use Offline Signed Companion APK in Cloud mode", 403)
        fields = object_fields()
        return connect_wireless(did, fields.get("port"))

    @api.post("/mobile/devices/<did>/disconnect")
    def disconnect_device(did):
        return disconnect_wireless(did)

    @api.get("/mobile/studio/screen")
    def studio_screen():
        did = request.args.get("device_id")
        dev = _get_device(did) if did else _active_device()
        require(dev and dev.get("status") == "connected", "Connect a wireless Android device first", 503)
        quality = max(20, min(95, int(request.args.get("quality", 70))))
        redact_top = request.args.get("redact_top") == "1"
        adb_exe = _adb_bin()
        require(adb_exe, "ADB unavailable", 503)
        proc = subprocess.run([adb_exe, "-s", dev["serial"], "exec-out", "screencap", "-p"], capture_output=True, timeout=12)
        require(proc.returncode == 0 and proc.stdout.startswith(b"\x89PNG"), "Screen capture unavailable. Check device lock/connection.", 502)
        raw = proc.stdout
        mime = "image/png"
        try:
            from PIL import Image, ImageDraw
            img = Image.open(io.BytesIO(raw))
            if redact_top:
                draw = ImageDraw.Draw(img)
                draw.rectangle([0, 0, img.width, int(img.height * 0.12)], fill=(16, 24, 38))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="JPEG", quality=quality)
            raw = buf.getvalue()
            mime = "image/jpeg"
        except Exception:
            pass
        return Response(raw, mimetype=mime, headers={"Cache-Control": "no-store"})

    @api.post("/mobile/studio/action")
    def studio_action():
        fields = object_fields()
        did = fields.get("device_id")
        dev = _get_device(did) if did else _active_device()
        require(dev and dev.get("status") == "connected", "Connect a wireless Android device first", 503)
        action = fields.get("action")
        u2 = _connect_u2(dev["serial"])
        if action == "tap":
            u2.click(int(fields["x"]), int(fields["y"]))
        elif action == "swipe":
            u2.swipe(int(fields["x1"]), int(fields["y1"]), int(fields["x2"]), int(fields["y2"]), float(fields.get("duration", 0.3)))
        elif action == "scroll":
            d = fields.get("direction", "down")
            require(d in ("up", "down", "left", "right"), "Invalid scroll direction")
            w, h = u2.window_size()
            pts = {"down": (w//2, int(h*0.75), w//2, int(h*0.25)), "up": (w//2, int(h*0.25), w//2, int(h*0.75)),
                   "left": (int(w*0.8), h//2, int(w*0.2), h//2), "right": (int(w*0.2), h//2, int(w*0.8), h//2)}[d]
            u2.swipe(*pts, 0.3)
        elif action == "text":
            txt = check(str(fields.get("text", "")))
            require(0 < len(txt) <= 200, "Enter synthetic text (1-200 chars)")
            u2.send_keys(txt)
        elif action == "key":
            k = fields.get("key", "")
            require(k in ("back", "home", "enter", "recent"), "Unsupported key")
            u2.press(k)
        elif action == "open_notifications":
            u2.open_notification()
        elif action == "orientation":
            ori = fields.get("orientation", "natural")
            require(ori in ("natural", "left", "right"), "Unsupported orientation")
            u2.set_orientation(ori)
        elif action == "launch_app":
            pkg = str(fields.get("package", "")).strip()
            require(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z0-9_]+)+", pkg), "Invalid package name")
            u2.app_start(pkg)
        elif action == "app_info":
            pkg = str(fields.get("package", "")).strip()
            require(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z0-9_]+)+", pkg), "Invalid package name")
            return dict(ok=True, info=u2.app_info(pkg), current=u2.app_current())
        elif action == "stop":
            for ev in _STOP_EVENTS.values():
                ev.set()
            return dict(ok=True, stopped=True)
        else:
            raise Problem("Unsupported mobile studio action")
        return dict(ok=True, action=action, current=u2.app_current())

    @api.get("/mobile/studio/hierarchy")
    def studio_hierarchy():
        did = request.args.get("device_id")
        dev = _get_device(did) if did else _active_device()
        require(dev and dev.get("status") == "connected", "Connect a wireless Android device first", 503)
        u2 = _connect_u2(dev["serial"])
        xml_text = u2.dump_hierarchy(compressed=True)
        return dict(locators=_extract_hierarchy_locators(xml_text), xml_length=len(xml_text), current=u2.app_current())

    @api.post("/mobile/notifications/verify")
    def verify_notif():
        fields = object_fields()
        return verify_notification(fields)

    @api.get("/mobile/history")
    def mobile_history():
        return dict(runs=_list_history())

    @api.get("/mobile/reports/<hid>")
    def mobile_report(hid):
        with connection() as cx:
            row = cx.execute("SELECT body FROM profiles WHERE kind='mobile_run' AND id=?", (hid,)).fetchone()
        require(row, "Unknown mobile run report", 404)
        return Response(row[0], mimetype="application/json",
                        headers={"Content-Disposition": f'attachment; filename="mobile-report-{hid}.json"'})

    from . import mobile_qr
    mobile_qr.register_qr(api)
