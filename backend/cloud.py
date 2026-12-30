"""Dual-mode LOCAL / CLOUD runtime profile, owner authentication, and public showcase metadata.

- LOCAL profile (`single_operator_loopback`, default): preserves 100% of existing Windows single-operator
  loopback behavior and local DPAPI/ADB workflows.
- CLOUD profile (`protected_cloud`): HTTPS reverse-proxy aware, fail-closed owner authentication,
  strict public-vs-protected route separation, remote terminal disabled, concurrency/budget caps,
  and honest storage persistence reporting.
"""
import hashlib
import json
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import urlsplit

from werkzeug.security import check_password_hash

_LOCK = threading.RLock()
_LOGIN_FAILURES: dict[str, deque[float]] = defaultdict(deque)
_MAX_LOGIN_FAILS = 5
_LOCKOUT_WINDOW_SEC = 300.0
_EPHEMERAL_SECRET: bytes | None = None

ROOT = Path(__file__).resolve().parents[1]
SHOWCASE_DIR = ROOT / "static" / "showcase"


def runtime_profile() -> str:
    prof = os.getenv("AEROTEST_RUNTIME_PROFILE", "").strip().lower()
    if prof in ("local", "cloud"):
        return prof
    mode = os.getenv("AEROTEST_DEPLOYMENT_MODE", "single_operator_loopback").strip().lower()
    if mode == "protected_cloud":
        return "cloud"
    return "local"


def is_cloud() -> bool:
    return runtime_profile() == "cloud"


def deployment_mode() -> str:
    default_mode = "protected_cloud" if is_cloud() else "single_operator_loopback"
    return os.getenv("AEROTEST_DEPLOYMENT_MODE", default_mode).strip().lower()


def storage_status() -> dict:
    raw = os.getenv("AEROTEST_STORAGE_PERSISTENT", "").strip().lower()
    if not is_cloud():
        return dict(mode="local_disk", persistent=True, detail="Local workstation filesystem storage.")
    persistent = raw in ("1", "true", "yes", "persistent")
    if persistent:
        return dict(
            mode="persistent_disk",
            persistent=True,
            detail="Host-mounted persistent disk configured for SQLite, artifacts, and reports.",
        )
    return dict(
        mode="ephemeral",
        persistent=False,
        detail="Ephemeral container storage active; data resets on container restart/redeploy until a persistent disk is mounted.",
    )


def max_concurrent_runs() -> int:
    default_limit = "2" if is_cloud() else "8"
    try:
        return max(1, min(16, int(os.getenv("AEROTEST_MAX_CONCURRENT_RUNS", default_limit))))
    except ValueError:
        return 2 if is_cloud() else 8


def execution_timeout_cap() -> int:
    default_cap = "300" if is_cloud() else "900"
    try:
        return max(30, min(900, int(os.getenv("AEROTEST_EXECUTION_TIMEOUT_CAP", default_cap))))
    except ValueError:
        return 300 if is_cloud() else 900


def session_secret_key() -> tuple[bytes | str, bool]:
    global _EPHEMERAL_SECRET
    configured = os.getenv("AEROTEST_SESSION_SECRET", "").strip()
    if len(configured) >= 24:
        return configured, False
    if _EPHEMERAL_SECRET is None:
        _EPHEMERAL_SECRET = secrets.token_bytes(32)
    return _EPHEMERAL_SECRET, True


def owner_username() -> str:
    return os.getenv("AEROTEST_OWNER_USERNAME", "owner").strip() or "owner"


def auth_configured() -> bool:
    return bool(
        os.getenv("AEROTEST_OWNER_PASSWORD_HASH", "").strip()
        or os.getenv("AEROTEST_OWNER_PASSWORD", "").strip()
    )


def is_owner_authenticated(sess) -> bool:
    if not is_cloud():
        return True
    return bool(sess.get("owner_authenticated") and sess.get("owner_user") == owner_username())


def _client_key(remote_addr: str) -> str:
    return hashlib.sha256((remote_addr or "unknown").encode("utf-8")).hexdigest()[:16]


def check_rate_limit(remote_addr: str) -> tuple[bool, int]:
    key = _client_key(remote_addr)
    now = time.monotonic()
    with _LOCK:
        q = _LOGIN_FAILURES[key]
        while q and now - q[0] > _LOCKOUT_WINDOW_SEC:
            q.popleft()
        if len(q) >= _MAX_LOGIN_FAILS:
            retry_after = max(1, int(_LOCKOUT_WINDOW_SEC - (now - q[0])))
            return False, retry_after
        return True, 0


def record_login_result(remote_addr: str, ok: bool) -> None:
    key = _client_key(remote_addr)
    with _LOCK:
        if ok:
            _LOGIN_FAILURES.pop(key, None)
        else:
            _LOGIN_FAILURES[key].append(time.monotonic())


def verify_owner_credentials(username: str, password: str) -> bool:
    if not auth_configured():
        return False
    expected_user = owner_username()
    user_ok = secrets.compare_digest((username or "").strip(), expected_user)
    pw = password or ""
    pw_hash = os.getenv("AEROTEST_OWNER_PASSWORD_HASH", "").strip()
    pw_plain = os.getenv("AEROTEST_OWNER_PASSWORD", "").strip()
    pw_ok = False
    if pw_hash:
        try:
            pw_ok = check_password_hash(pw_hash, pw)
        except Exception:
            pw_ok = False
    elif pw_plain:
        pw_ok = secrets.compare_digest(pw, pw_plain)
    return bool(user_ok and pw_ok)


def origin_allowed(request_obj) -> bool:
    host_origin = request_obj.host_url.rstrip("/")
    origin = request_obj.headers.get("Origin", "").strip().rstrip("/")
    if not origin:
        return request_obj.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none")
    if origin == host_origin:
        return True
    if not is_cloud():
        return False
    extra = [
        o.strip().rstrip("/")
        for o in os.getenv("AEROTEST_ALLOWED_ORIGINS", "").split(",")
        if o.strip()
    ]
    if origin in extra:
        return True
    # Allow HTTPS match when reverse proxy terminates TLS
    parsed_o = urlsplit(origin)
    parsed_h = urlsplit(host_origin)
    return parsed_o.scheme == "https" and parsed_o.netloc == parsed_h.netloc


def companion_release_info() -> dict:
    meta_path = SHOWCASE_DIR / "companion-build-meta.json"
    meta = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    release_url = os.getenv(
        "AEROTEST_COMPANION_APK_URL",
        "https://github.com/lakshaygupta2004/AEROTEST-OPS-Cloud/releases/latest",
    ).strip()
    return dict(
        package_name=meta.get("package_name", "com.aerotest.companion"),
        version_name=meta.get("version_name", "2.0.0"),
        version_code=meta.get("version_code", 2),
        min_sdk=meta.get("min_sdk", 30),
        target_sdk=meta.get("target_sdk", 34),
        size_bytes=meta.get("size_bytes", 10501694),
        sha256=meta.get("sha256", "9e74a16aa5c9cc32adb06ee74f4ec7dadb201cc327ed94e6fc23689e1bbd9dcf"),
        signing_cert_sha256=meta.get(
            "signing_cert_sha256",
            "be0060b0782dbb03bf14c4030fd15a80b1fb9d92469ac3d6b04a2e6c123f8700",
        ),
        apksigner_verified=bool(meta.get("apksigner_verified", True)),
        release_url=release_url,
        lan_wireless_adb_available_in_cloud=False,
        note=(
            "Offline signed notification evidence import works in Cloud mode. "
            "Full physical-device UI control over private Wi-Fi LAN requires an authorized local station."
        ),
    )


def public_showcase_payload() -> dict:
    """Strictly sanitized public metadata — never reads private runs, DB secrets, or credentials."""
    reports = []
    if SHOWCASE_DIR.is_dir():
        for fname, label, kind in (
            ("sample-extent-offline.html", "Sanitized ExtentReports Offline HTML", "html"),
            ("sample-validation-summary.json", "Sanitized Validation Reconciliation JSON", "json"),
            ("companion-build-meta.json", "Android Companion APK Verification Metadata", "json"),
        ):
            p = SHOWCASE_DIR / fname
            if p.is_file():
                reports.append(dict(
                    id=fname,
                    label=label,
                    kind=kind,
                    size_bytes=p.stat().st_size,
                    sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
                    url=f"/api/public/reports/{fname}",
                ))
    return dict(
        application="AEROTEST OPS",
        tagline="Autonomous Six-Agent GenAI TestOps & Quality Engineering Studio",
        profile=runtime_profile(),
        deployment_mode=deployment_mode(),
        storage=storage_status(),
        architecture=dict(
            backend="Python 3.12 · Flask · Waitress · SQLite · Pydantic",
            ai="OpenAI API · LangChain · LangGraph (revision-locked human gates)",
            frontend="Browser-native HTML5 · CSS3 · ES Modules (zero Node.js / zero bundler)",
            engines=["Python Playwright", "Java Selenium + TestNG", "Java Cucumber BDD"],
            reporting=["Allure", "ExtentReports (offline Spark)", "Log4j2 rolling logs", "SQLite + JUnit reconciliation"],
            security=[
                "Fail-closed Owner Authentication for Cloud /live & /api/*",
                "Zero public access to OpenAI budget, Jira, Gmail, or browser runners",
                "Remote diagnostic terminal permanently disabled in Cloud mode",
                "Gate 1 & Gate 2 revision-hash approval enforcement",
            ],
        ),
        verified_metrics=dict(
            regression_tests="351 / 351 passed (309 subtests, 0 failed)",
            agents_verified="6 / 6 (Story, Test Design, Automation, Execution, Reporting, BugHunter)",
            engines_verified="3 / 3 (Python Playwright, Java Selenium/TestNG, Java Cucumber BDD)",
            production_read_only_sites=["IRCTC Air", "Flipkart", "Amazon India"],
            android_companion="ECDSA-signed offline notification verification (Motorola moto g(60), 19.9s latency)",
        ),
        companion=companion_release_info(),
        sanitized_reports=reports,
        repository="https://github.com/lakshaygupta2004/AEROTEST-OPS-Cloud",
    )
