"""AEROTEST OPS Flask host supporting LOCAL (Windows/Linux loopback) and CLOUD (protected HTTPS) profiles."""
import importlib.util
import os
import platform
import shutil
import signal
import sys
from datetime import datetime, timezone

from flask import Flask, jsonify, render_template, request, send_from_directory, session
from waitress import serve

from backend import agentlog, cloud, pipeline
from backend.api import install
from backend.db import ALLURE, MAVEN, ROOT, connection, find_chromedrivers

app = Flask(
    __name__,
    static_folder="static",
    template_folder="templates",
)
install(app)


@app.after_request
def add_security_and_cache_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if cloud.is_cloud():
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if not request.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/")
def index():
    return render_template(
        "index.html",
        live=False,
        cloud_mode=cloud.is_cloud(),
        owner_authenticated=cloud.is_owner_authenticated(session),
    )


@app.route("/showcase")
def showcase():
    return render_template(
        "showcase.html",
        showcase=cloud.public_showcase_payload(),
        cloud_mode=cloud.is_cloud(),
        owner_authenticated=cloud.is_owner_authenticated(session),
    )


@app.route("/live")
def live_workspace():
    if cloud.is_cloud() and not cloud.is_owner_authenticated(session):
        return render_template(
            "cloud_login.html",
            auth_configured=cloud.auth_configured(),
            storage=cloud.storage_status(),
            owner_username_hint=cloud.owner_username(),
        )
    return render_template(
        "index.html",
        live=True,
        cloud_mode=cloud.is_cloud(),
        owner_authenticated=cloud.is_owner_authenticated(session),
    )


@app.route("/favicon.ico")
def favicon():
    return send_from_directory(
        os.path.join(app.root_path, "static", "assets", "branding"),
        "favicon.svg",
        mimetype="image/svg+xml",
    )


@app.route("/api/health", methods=["GET"])
def api_health():
    in_cloud = cloud.is_cloud()
    deployment = {
        "mode": cloud.deployment_mode(),
        "account_authentication": in_cloud,
        "multi_user": False,
    }
    if in_cloud:
        deployment["storage"] = cloud.storage_status()
    return jsonify(
        {
            "status": "cloud_host_ready" if in_cloud else "frontend_host_ready",
            "backend_implemented": True if in_cloud else False,
            "profile": cloud.runtime_profile(),
            "deployment": deployment,
            "mode_recommended": "demo",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "host": {
                "python_version": platform.python_version(),
                "platform": platform.system(),
                "flask_host": True,
            },
            "message": (
                "Protected cloud deployment active. Public demo & showcase available; owner sign-in required for Live API."
                if in_cloud else
                "Local live workspace available. Full acceptance pending."
            ),
            "capabilities": {
                "sqlite": True,
                "sse": True,
                "websocket": False,
                "shell": False,
                "providers": "probe required",
            },
        }
    )


@app.route("/api/ready", methods=["GET"])
def api_ready():
    checks = {}
    ok = True
    try:
        with connection() as db:
            checks["sqlite"] = db.execute("select sqlite_version()").fetchone()[0]
    except Exception:
        checks["sqlite"] = "error"
        ok = False
    checks["java"] = bool(shutil.which("java") and shutil.which("javac"))
    checks["maven"] = bool(shutil.which(MAVEN) or os.path.isfile(MAVEN))
    checks["allure"] = bool(shutil.which(ALLURE) or os.path.isfile(ALLURE))
    checks["chromedriver"] = len(find_chromedrivers()) >= 1
    checks["playwright_module"] = bool(importlib.util.find_spec("playwright"))
    checks["openai_configured"] = bool(os.getenv("OPENAI_API_KEY", "").strip())
    checks["jira_configured"] = bool(os.getenv("JIRA_BASE_URL", "").strip() and os.getenv("JIRA_API_TOKEN", "").strip())
    checks["vault_configured"] = bool(os.getenv("AEROTEST_VAULT_KEY", "").strip()) or (sys.platform == "win32")
    if cloud.is_cloud():
        _, ephemeral_secret = cloud.session_secret_key()
        checks["owner_auth_configured"] = cloud.auth_configured()
        checks["session_secret_persistent"] = not ephemeral_secret
        checks["storage"] = cloud.storage_status()
        checks["max_concurrent_runs"] = cloud.max_concurrent_runs()
        checks["remote_terminal_disabled"] = True
    status_code = 200 if ok else 503
    return jsonify(
        ready=ok,
        profile=cloud.runtime_profile(),
        deployment_mode=cloud.deployment_mode(),
        timestamp=datetime.now(timezone.utc).isoformat(),
        checks=checks,
    ), status_code


@app.get("/api/diagnostics/host")
@app.get("/api/integrations/status")
def diagnostics():
    from playwright.sync_api import sync_playwright
    checks = []

    def add(key, status, detail):
        label = {"flask": "Flask Host Server", "python": "Python Runtime", "playwright": "Python Playwright"}.get(key, key.title())
        checks.append(dict(id=key, label=label, status=status, detail=detail, measured=True))

    for key in ("flask", "playwright", "selenium", "langgraph", "openai", "jira"):
        if key in ("openai", "jira"):
            configured = os.getenv("OPENAI_API_KEY" if key == "openai" else "JIRA_API_TOKEN")
            add(key, "unavailable" if configured else "unconfigured", "Connectivity not tested")
        else:
            add(key, "ok" if importlib.util.find_spec(key) else "missing", "Module discovery")
    add("python", "ok", "Python " + platform.python_version())
    with connection() as db:
        add("sqlite", "ok", db.execute("select sqlite_version()").fetchone()[0])
    for key, path in (("java", "javac"), ("maven", MAVEN), ("allure", ALLURE)):
        add(key, "ok" if (shutil.which(path) or os.path.isfile(path)) else "missing", "Executable discovery")
    for key in ("testng", "extentreports"):
        add(key, "ok" if list((ROOT / "backend/target/dependency").glob(key + "-*.jar")) else "missing", "Java artifact discovery")
    try:
        with sync_playwright() as pw:
            add("browsers", "ok" if os.path.isfile(pw.chromium.executable_path) else "missing", "Chromium executable")
    except Exception:
        add("browsers", "unavailable", "Playwright driver unavailable")
    add("restrictions", "ok", "Native ES modules. No standalone Node installation required.")
    add("workspace", "ok" if os.access(ROOT, os.W_OK) else "unavailable", "Write access")
    return jsonify(source="live_host_probe", timestamp=datetime.now(timezone.utc).isoformat(), checks=checks)


def _graceful_shutdown(signum, _frame):
    for ev in list(pipeline.stops.values()):
        ev.set()
    agentlog.close()
    raise SystemExit(0)


if __name__ == "__main__":
    for sig_name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _graceful_shutdown)
            except Exception:
                pass
    if cloud.is_cloud():
        host = os.getenv("AEROTEST_HOST", "0.0.0.0")
        port = int(os.environ.get("PORT") or os.environ.get("AEROTEST_PORT", "10000"))
    else:
        host = os.getenv("AEROTEST_HOST", "127.0.0.1")
        port = int(os.environ.get("AEROTEST_PORT", "5050"))
    serve(app, host=host, port=port, threads=12)
