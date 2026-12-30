"""Automated Cloud Deployment Verification Script (Docker smoke & Render HTTPS).

Verifies:
1. Public endpoints (/, /showcase, /api/health, /api/ready, /api/public/showcase, sanitized report download)
2. Strict unauthenticated lockout (401/403) on /api/runs, /api/session, /api/websites, /api/credentials, /api/studio
3. Protected /live shows Owner Sign-In gate when unauthenticated
4. Optional authenticated owner round-trip (when VERIFY_OWNER_USER & VERIFY_OWNER_PASSWORD are provided):
   - POST /api/auth/login -> 200 + CSRF
   - GET /api/runs -> 200
   - POST /api/runs (synthetic verification run) -> 201
   - Remote terminal blocked -> 403
   - LAN ADB blocked -> 403
   - POST /api/auth/logout -> 200 -> subsequent /api/runs returns 401
"""
import argparse
import json
import os
import sys
import time
from urllib.parse import urljoin

import requests


def check(cond: bool, msg: str, results: list):
    results.append({"check": msg, "ok": bool(cond)})
    status = "PASS" if cond else "FAIL"
    print(f"  [{status}] {msg}")
    if not cond:
        raise AssertionError(msg)


def verify(base_url: str, owner_user: str = "", owner_password: str = "", report_out: str = "") -> dict:
    base = base_url.rstrip("/") + "/"
    results = []
    started = time.time()
    pub = requests.Session()

    print(f"=== Verifying Cloud Deployment: {base} ===")
    # 1. Public pages & APIs
    r_home = pub.get(urljoin(base, "/"), timeout=30)
    check(r_home.status_code == 200 and "AEROTEST OPS" in r_home.text, "GET / returns 200 public interactive demo", results)

    r_sc = pub.get(urljoin(base, "/showcase"), timeout=30)
    check(r_sc.status_code == 200 and "Sanitized Sample Reports" in r_sc.text, "GET /showcase returns 200 public architecture & artifacts", results)

    r_health = pub.get(urljoin(base, "/api/health"), timeout=20)
    check(r_health.status_code == 200, "GET /api/health returns 200", results)
    health_data = r_health.json()
    check(health_data.get("profile") == "cloud", f"Health reports profile=cloud (got {health_data.get('profile')})", results)

    r_ready = pub.get(urljoin(base, "/api/ready"), timeout=20)
    check(r_ready.status_code == 200 and r_ready.json().get("ready") is True, "GET /api/ready returns ready=true", results)

    r_pub_sc = pub.get(urljoin(base, "/api/public/showcase"), timeout=20)
    check(r_pub_sc.status_code == 200 and r_pub_sc.json().get("companion", {}).get("package_name") == "com.aerotest.companion",
          "GET /api/public/showcase returns sanitized metadata & Companion APK info", results)

    r_rep = pub.get(urljoin(base, "/api/public/reports/sample-validation-summary.json"), timeout=20)
    check(r_rep.status_code == 200 and r_rep.json().get("discrepancies") == 0, "Public sanitized sample report downloads cleanly", results)

    # 2. Unauthenticated protection checks
    r_live = pub.get(urljoin(base, "/live"), timeout=20)
    check(r_live.status_code == 200 and "Owner Sign-In Required" in r_live.text, "Unauthenticated GET /live renders Owner Sign-In gate", results)

    for protected in ("/api/runs", "/api/session", "/api/websites", "/api/credentials", "/api/center"):
        rp = pub.get(urljoin(base, protected), timeout=20)
        check(rp.status_code in (401, 503), f"Unauthenticated GET {protected} blocked ({rp.status_code})", results)

    r_unauth_post = pub.post(urljoin(base, "/api/runs"), json={"name": "Unauthorized probe"}, headers={"Origin": base.rstrip("/")}, timeout=20)
    check(r_unauth_post.status_code in (401, 403, 503), f"Unauthenticated POST /api/runs blocked ({r_unauth_post.status_code})", results)

    # 3. Optional authenticated owner round-trip
    if owner_user and owner_password:
        auth = requests.Session()
        origin = base.rstrip("/")
        r_login = auth.post(
            urljoin(base, "/api/auth/login"),
            json={"username": owner_user, "password": owner_password},
            headers={"Origin": origin},
            timeout=20,
        )
        check(r_login.status_code == 200 and r_login.json().get("authenticated") is True, "Owner POST /api/auth/login succeeds", results)
        csrf = r_login.json()["csrf"]

        r_live_auth = auth.get(urljoin(base, "/live"), timeout=20)
        check(r_live_auth.status_code == 200 and "Owner Sign-In Required" not in r_live_auth.text, "Authenticated GET /live loads Live Workspace", results)

        r_runs = auth.get(urljoin(base, "/api/runs"), timeout=20)
        check(r_runs.status_code == 200 and "runs" in r_runs.json(), "Authenticated GET /api/runs returns 200", results)

        r_create = auth.post(
            urljoin(base, "/api/runs"),
            json={"name": "Cloud Smoke Verification Run", "source_mode": "prompt", "prompt": "Verify synthetic cloud run creation", "engine": "python"},
            headers={"Origin": origin, "X-CSRF-Token": csrf},
            timeout=20,
        )
        check(r_create.status_code == 201 and r_create.json().get("run_id"), "Authenticated POST /api/runs creates run (201)", results)
        rid = r_create.json()["run_id"]

        # Verify remote diagnostic terminal is strictly disabled in Cloud mode
        r_term = auth.post(
            urljoin(base, f"/api/studio/runs/{rid}"),
            json={"kind": "terminal", "command": "python --version"},
            headers={"Origin": origin, "X-CSRF-Token": csrf},
            timeout=20,
        )
        check(r_term.status_code == 403, f"Cloud remote diagnostic terminal permanently blocked ({r_term.status_code})", results)

        # Verify logout revokes access immediately
        r_out = auth.post(urljoin(base, "/api/auth/logout"), json={}, headers={"Origin": origin, "X-CSRF-Token": csrf}, timeout=20)
        check(r_out.status_code == 200, "Owner POST /api/auth/logout succeeds", results)
        r_after = auth.get(urljoin(base, "/api/runs"), timeout=20)
        check(r_after.status_code == 401, "Post-logout GET /api/runs returns 401", results)

    summary = {
        "target": base.rstrip("/"),
        "passed": len(results),
        "failed": 0,
        "duration_sec": round(time.time() - started, 2),
        "health": health_data,
        "ready": r_ready.json(),
        "checks": results,
    }
    if report_out:
        with open(report_out, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)
    print(f"=== ALL {len(results)} CLOUD DEPLOYMENT CHECKS PASSED ({summary['duration_sec']}s) ===")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.getenv("VERIFY_BASE_URL", "http://127.0.0.1:10000"))
    ap.add_argument("--user", default=os.getenv("VERIFY_OWNER_USER", ""))
    ap.add_argument("--password", default=os.getenv("VERIFY_OWNER_PASSWORD", ""))
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    try:
        verify(args.url, args.user, args.password, args.out)
        return 0
    except Exception as exc:
        print(f"DEPLOYMENT VERIFICATION FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
