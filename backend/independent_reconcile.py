"""Independent local SQLite and JUnit XML reconciliation (never copies AEROTEST outcomes).

Clearly distinguishes Independently Verified Locally vs External Enterprise Verification.
MySQL remains an optional unconfigured adapter unless explicitly provisioned.
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import closing
from pathlib import Path

from defusedxml import ElementTree
from flask import request

from . import db
from .automation import safe_env
from .db import Problem, require
from .request_fields import object_fields


def _indep_dir():
    return db.DB.parent / "independent"


def _reconcile_rows(expected_map, observed_list, source_name):
    """Compare expected {test_id: status} vs observed [(test_id, status)] with full discrepancy detection."""
    expected_counts = Counter(expected_map.items())
    observed_counts = Counter(observed_list)
    by_test = Counter(t for t, _ in observed_list)
    duplicates = sorted(t for t, n in by_test.items() if n > 1)
    missing = sorted(t for t in expected_map if t not in by_test)
    extra = sorted(t for t in by_test if t not in expected_map)
    mismatches = []
    for t, exp_status in expected_map.items():
        obs_statuses = [s for tid, s in observed_list if tid == t]
        if obs_statuses and any(s != exp_status for s in obs_statuses):
            mismatches.append(dict(test=t, expected=exp_status, observed=obs_statuses))
    exact = (expected_counts == observed_counts) and bool(expected_map) and not duplicates
    status = "Verified" if exact else ("Mismatch" if (mismatches or missing or extra or duplicates) else "Partial")
    return dict(
        source=source_name,
        status=status,
        expected_count=len(expected_map),
        observed_count=len(observed_list),
        duplicates=duplicates,
        missing=missing,
        extra=extra,
        mismatches=mismatches,
        counts=dict(Counter(s for _, s in observed_list)),
    )


def read_sqlite_outcomes(db_path, attempt_id):
    p = Path(db_path).resolve()
    require(p.is_file() and not p.is_symlink(), "Independent SQLite database not found", 404)
    with closing(sqlite3.connect(p.as_uri() + "?mode=ro", uri=True, timeout=3)) as con:
        con.execute("PRAGMA trusted_schema=OFF")
        rows = con.execute("SELECT test, status FROM outcomes WHERE attempt=? LIMIT 500", (attempt_id,)).fetchall()
    return [(str(t), str(s)) for t, s in rows]


def read_junit_outcomes(xml_path):
    p = Path(xml_path).resolve()
    require(p.is_file() and not p.is_symlink() and p.stat().st_size <= 5_000_000,
            "Independent JUnit XML file not found or exceeds 5 MB", 404)
    doc = ElementTree.parse(p)
    rows = []
    for tc in doc.iter("testcase"):
        name = tc.attrib.get("name", "").strip()
        require(name, "JUnit testcase missing name attribute")
        if tc.find("failure") is not None or tc.find("error") is not None:
            st = "failed"
        elif tc.find("skipped") is not None:
            st = "skipped"
        else:
            st = "passed"
        rows.append((name, st))
    return rows


def run_independent_harness(run_id, attempt_id=None):
    """Execute independent_verify.py in a separate subprocess against the run's local target URL."""
    r = db.read(run_id)
    attempts = r.get("attempts") or []
    a = next((x for x in reversed(attempts) if not attempt_id or x["id"] == attempt_id), None)
    require(a, "Select a completed attempt to verify independently", 404)
    inputs = r.get("inputs") or {}
    config = a.get("config") or {}
    url = config.get("url") or inputs.get("url")
    require(url and url == inputs.get("url") and inputs.get("confirmed")
            and re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):[1-9]\d{0,4}/[^?#\\]*", url),
            "Local independent verification runs only against authorized loopback synthetic targets", 403)
    policy = None
    if config.get("scoped") or inputs.get("scope_digest"):
        from .web_access import consent
        policy = consent(r, auto_local=True)
        require(policy and policy.get("mode") == "local" and not policy.get("login")
                and all(rule["method"] == "GET" for rule in policy["routes"]),
                "Independent checks require a read-only local fixture", 403)

    bindings = a.get("bindings") or {}
    cases_payload = []
    for cid in a.get("results", {}):
        c = next((x for x in a.get("cases", []) if x["id"] == cid), {})
        cases_payload.append(dict(
            id=cid,
            input=c.get("data", ""),
            expected=c.get("expected", ""),
            expected_ui_text=c.get("expected_ui_text", ""),
            actions=bindings.get(cid) or [],
        ))
    require(cases_payload, "No recorded cases found in attempt", 409)

    base = _indep_dir()
    sqlite_file = base / "outcomes.sqlite"
    junit_file = base / "junit" / f"{a['id']}.xml"

    with tempfile.TemporaryDirectory(dir=db.ROOT, prefix=".indep-") as tmp:
        spec_file = Path(tmp) / "spec.json"
        spec_file.write_text(json.dumps(dict(attempt_id=a["id"], url=url, cases=cases_payload,
                                             policy=policy)), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-B", str(db.ROOT / "independent_verify.py"),
             "--spec", str(spec_file), "--sqlite", str(sqlite_file), "--junit", str(junit_file)],
            cwd=db.ROOT,
            env=dict(safe_env(), AEROTEST_SQLITE_PATH=str(db.DB)),
            capture_output=True,
            text=True,
            timeout=120,
        )
        require(proc.returncode == 0, "Independent verification harness failed: " + (proc.stderr or proc.stdout)[-200:], 502)

    return compare_attempt(run_id, a["id"], sqlite_path=str(sqlite_file), junit_path=str(junit_file),
                           verification_scope="Independently verified locally")


def compare_attempt(run_id, attempt_id=None, *, sqlite_path=None, junit_path=None,
                    verification_scope="Independently verified locally"):
    r = db.read(run_id)
    a = next((x for x in reversed(r.get("attempts") or []) if not attempt_id or x["id"] == attempt_id), None)
    require(a, "Unknown attempt", 404)
    expected = {k: v["status"] for k, v in (a.get("results") or {}).items()}
    base = _indep_dir()
    sq = sqlite_path or os.getenv("AEROTEST_VALIDATION_DB") or (str(base / "outcomes.sqlite") if (base / "outcomes.sqlite").is_file() else "")
    ju = junit_path or (str(Path(os.getenv("AEROTEST_JUNIT_DIR")) / f"{a['id']}.xml") if os.getenv("AEROTEST_JUNIT_DIR") else
                        (str(base / "junit" / f"{a['id']}.xml") if (base / "junit" / f"{a['id']}.xml").is_file() else ""))

    sqlite_res = (_reconcile_rows(expected, read_sqlite_outcomes(sq, a["id"]), "SQLite")
                  if sq and Path(sq).is_file() else dict(source="SQLite", status="Unconfigured"))
    junit_res = (_reconcile_rows(expected, read_junit_outcomes(ju), "JUnit")
                 if ju and Path(ju).is_file() else dict(source="JUnit", status="Unconfigured"))
    mysql_cfg = bool(os.getenv("AEROTEST_MYSQL_DSN"))
    mysql_res = dict(source="MySQL", status="Configured (probe required)" if mysql_cfg else "Optional / Unconfigured",
                     optional=True, note="MySQL is optional and not required for local Windows verification.")

    active_statuses = [x["status"] for x in (sqlite_res, junit_res) if x["status"] != "Unconfigured"]
    overall = ("Unconfigured" if not active_statuses else
               "Mismatch" if "Mismatch" in active_statuses else
               "Verified" if all(s == "Verified" for s in active_statuses) else "Partial")
    return dict(
        run_id=run_id,
        attempt_id=a["id"],
        overall=overall,
        verification_scope=verification_scope,
        external_enterprise_verified=bool(os.getenv("AEROTEST_VALIDATION_DB") or os.getenv("AEROTEST_JUNIT_DIR")),
        sqlite=sqlite_res,
        junit=junit_res,
        mysql=mysql_res,
        checked_at=time.time(),
    )


def register(api):
    @api.post("/reconcile/run-independent")
    def api_run_independent():
        fields = object_fields()
        return run_independent_harness(fields["run_id"], fields.get("attempt_id"))

    @api.post("/reconcile/compare")
    def api_compare():
        fields = object_fields()
        return compare_attempt(fields["run_id"], fields.get("attempt_id"))

    @api.get("/reconcile/status")
    def api_status():
        base = _indep_dir()
        return dict(
            local_sqlite_ready=(base / "outcomes.sqlite").is_file(),
            local_junit_count=len(list((base / "junit").glob("*.xml"))) if (base / "junit").is_dir() else 0,
            external_sqlite_configured=bool(os.getenv("AEROTEST_VALIDATION_DB")),
            external_junit_configured=bool(os.getenv("AEROTEST_JUNIT_DIR")),
            mysql_optional_configured=bool(os.getenv("AEROTEST_MYSQL_DSN")),
            mysql_status="Optional — Unconfigured" if not os.getenv("AEROTEST_MYSQL_DSN") else "Configured",
        )
