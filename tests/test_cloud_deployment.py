"""Regression tests for Cloud Runtime Profile, Owner Auth, Public Showcase, and Security Boundaries."""
import importlib
import os
import sys
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash


@pytest.fixture()
def cloud_client(tmp_path, monkeypatch):
    monkeypatch.setenv("AEROTEST_RUNTIME_PROFILE", "cloud")
    monkeypatch.setenv("AEROTEST_DEPLOYMENT_MODE", "protected_cloud")
    monkeypatch.setenv("AEROTEST_COOKIE_SECURE", "false")
    monkeypatch.setenv("AEROTEST_SESSION_SECRET", "cloud-test-session-secret-32-chars-minimum")
    monkeypatch.setenv("AEROTEST_OWNER_USERNAME", "cloud_owner")
    monkeypatch.setenv("AEROTEST_OWNER_PASSWORD_HASH", generate_password_hash("StrongCloudPass!2026"))
    monkeypatch.setenv("AEROTEST_STORAGE_PERSISTENT", "false")
    monkeypatch.setenv("AEROTEST_MAX_CONCURRENT_RUNS", "2")
    monkeypatch.setenv("AEROTEST_SQLITE_PATH", str(tmp_path / "cloud.db"))
    monkeypatch.setenv("AEROTEST_ARTIFACTS_DIR", str(tmp_path / "artifacts"))

    # Reload db, cloud, api, app cleanly for isolated cloud test
    import backend.cloud as cloud_mod
    import backend.db as db_mod
    import backend.api as api_mod
    import app as app_mod

    cloud_mod._LOGIN_FAILURES.clear()
    monkeypatch.setattr(db_mod, "DB", tmp_path / "cloud.db")
    monkeypatch.setattr(db_mod, "AGENT_LOGS", tmp_path / "agent-logs")
    monkeypatch.setattr(db_mod, "FILES", tmp_path / "artifacts")
    db_mod.initialize()

    test_app = app_mod.Flask(
        "aerotest_cloud_test",
        static_folder=str(Path(app_mod.__file__).parent / "static"),
        template_folder=str(Path(app_mod.__file__).parent / "templates"),
    )
    api_mod.install(test_app)
    # Register public routes from app.py
    test_app.add_url_rule("/", view_func=app_mod.index)
    test_app.add_url_rule("/showcase", view_func=app_mod.showcase)
    test_app.add_url_rule("/live", view_func=app_mod.live_workspace)
    test_app.add_url_rule("/api/health", view_func=app_mod.api_health)
    test_app.add_url_rule("/api/ready", view_func=app_mod.api_ready)

    with test_app.test_client() as client:
        yield client


def test_public_routes_accessible_without_auth(cloud_client):
    assert cloud_client.get("/").status_code == 200
    sc = cloud_client.get("/showcase")
    assert sc.status_code == 200
    assert b"Sanitized Sample Reports" in sc.data

    h = cloud_client.get("/api/health")
    assert h.status_code == 200
    data = h.get_json()
    assert data["profile"] == "cloud"
    assert data["deployment"]["mode"] == "protected_cloud"
    assert data["deployment"]["storage"]["persistent"] is False

    r = cloud_client.get("/api/ready")
    assert r.status_code == 200
    rdata = r.get_json()
    assert rdata["ready"] is True
    assert rdata["checks"]["owner_auth_configured"] is True
    assert rdata["checks"]["remote_terminal_disabled"] is True

    pub = cloud_client.get("/api/public/showcase")
    assert pub.status_code == 200
    assert pub.get_json()["companion"]["package_name"] == "com.aerotest.companion"

    rep = cloud_client.get("/api/public/reports/sample-validation-summary.json")
    assert rep.status_code == 200
    assert rep.get_json()["discrepancies"] == 0


def test_unauthenticated_access_blocked_fail_closed(cloud_client):
    live = cloud_client.get("/live")
    assert live.status_code == 200
    assert b"Owner Sign-In Required" in live.data

    for ep in ("/api/runs", "/api/session", "/api/websites", "/api/credentials", "/api/center", "/api/mobile/devices"):
        res = cloud_client.get(ep)
        assert res.status_code == 401, f"{ep} should require auth, got {res.status_code}"

    res_post = cloud_client.post(
        "/api/runs",
        json={"name": "Unauthorized Run"},
        headers={"Origin": "http://localhost"},
    )
    assert res_post.status_code == 401


def test_owner_auth_flow_and_cloud_hard_blocks(cloud_client):
    # Wrong password rejected
    bad = cloud_client.post(
        "/api/auth/login",
        json={"username": "cloud_owner", "password": "wrong-password"},
        headers={"Origin": "http://localhost"},
    )
    assert bad.status_code == 401

    # Valid owner login succeeds
    ok = cloud_client.post(
        "/api/auth/login",
        json={"username": "cloud_owner", "password": "StrongCloudPass!2026"},
        headers={"Origin": "http://localhost"},
    )
    assert ok.status_code == 200
    body = ok.get_json()
    assert body["authenticated"] is True
    csrf = body["csrf"]

    # /live now loads Live Workspace instead of login gate
    live = cloud_client.get("/live")
    assert live.status_code == 200
    assert b"Owner Sign-In Required" not in live.data

    # Create synthetic run with CSRF
    created = cloud_client.post(
        "/api/runs",
        json={"name": "Cloud Verified Run", "source_mode": "prompt", "prompt": "Synthetic test", "engine": "python"},
        headers={"Origin": "http://localhost", "X-CSRF-Token": csrf},
    )
    assert created.status_code == 201
    rid = created.get_json()["run_id"]

    # Missing CSRF blocked on state-changing request
    no_csrf = cloud_client.post(
        "/api/runs",
        json={"name": "Missing CSRF"},
        headers={"Origin": "http://localhost"},
    )
    assert no_csrf.status_code == 403

    # Remote diagnostic terminal permanently disabled in Cloud mode
    term = cloud_client.post(
        f"/api/studio/runs/{rid}",
        json={"kind": "terminal", "command": "python --version"},
        headers={"Origin": "http://localhost", "X-CSRF-Token": csrf},
    )
    assert term.status_code == 403

    # LAN Wireless ADB runtime honestly reports cloud_lan_unavailable
    mob = cloud_client.get("/api/mobile/devices")
    assert mob.status_code == 200
    assert mob.get_json()["runtime"]["cloud_lan_unavailable"] is True

    # Logout revokes session immediately
    out = cloud_client.post(
        "/api/auth/logout",
        json={},
        headers={"Origin": "http://localhost", "X-CSRF-Token": csrf},
    )
    assert out.status_code == 200
    assert cloud_client.get("/api/runs").status_code == 401


def test_login_rate_limiting(cloud_client):
    for _ in range(5):
        r = cloud_client.post(
            "/api/auth/login",
            json={"username": "cloud_owner", "password": "bad"},
            headers={"Origin": "http://localhost"},
        )
        assert r.status_code == 401
    blocked = cloud_client.post(
        "/api/auth/login",
        json={"username": "cloud_owner", "password": "StrongCloudPass!2026"},
        headers={"Origin": "http://localhost"},
    )
    assert blocked.status_code == 429
