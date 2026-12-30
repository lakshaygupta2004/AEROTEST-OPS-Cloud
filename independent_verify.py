"""Independent local verification harness (separate subprocess, never copies AEROTEST outcomes).

Executes reviewed test requirements independently against an authorized local synthetic
target using Playwright Chromium, writes an independent read-only SQLite outcomes database
AND an independent JUnit XML report for reconciliation.
"""
import argparse
import json
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from playwright.sync_api import sync_playwright
from backend.target_scope import install_guard, SCOPED_CHROMIUM_ARGS
from backend.web_policy import web_guard


def run_independent(spec_path: Path, db_path: Path, junit_path: Path):
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    attempt_id = spec["attempt_id"]
    url = spec["url"]
    cases = spec["cases"]
    observed = []

    with sync_playwright() as pw:
        policy = spec.get("policy")
        browser = pw.chromium.launch(args=SCOPED_CHROMIUM_ARGS if policy else [])
        try:
            context = browser.new_context(service_workers="block", accept_downloads=False)
            if policy:
                relay = web_guard(context, url, policy, discovery=True)
            else:
                install_guard(context, url)
            page = context.new_page()
            page.set_default_timeout(8000)
            for case in cases:
                cid = case["id"]
                t0 = time.monotonic()
                status = "failed"
                detail = ""
                try:
                    page.goto(url, wait_until="domcontentloaded")
                    actions = case.get("actions") or []
                    if actions:
                        checked = False
                        for act in actions:
                            op, sel, val = act["operation"], act["selector"], act.get("value", "")
                            if policy:
                                sel, allowed = policy["controls"][sel]
                                if op not in allowed or relay.block:
                                    raise ValueError("Control outside the approved scope")
                            if op == "fill":
                                page.locator(sel).fill(val)
                            elif op == "click":
                                page.locator(sel).click()
                            elif op == "select":
                                page.locator(sel).select_option(val)
                            elif op == "wait_visible":
                                page.locator(sel).wait_for(state="visible")
                            elif op == "expect_text":
                                actual = page.locator(sel).inner_text().strip()
                                if actual != val:
                                    raise AssertionError(f"Expected {val!r}, observed {actual!r}")
                                checked = True
                            else:
                                raise ValueError("Unsupported independent action")
                        if not checked or (policy and relay.block):
                            raise ValueError("Missing independent assertion or blocked request")
                        status = "passed"
                    else:
                        # Requirement-level quantity fixture verification without reading AEROTEST results
                        inp = str(case.get("input", ""))
                        exp = str(case.get("expected_ui_text") or case.get("expected") or "").strip()
                        page.locator("#quantity").fill(inp)
                        page.locator("#check").click()
                        actual = page.locator("#result").inner_text().strip()
                        if actual == exp:
                            status = "passed"
                        else:
                            detail = f"Expected {exp!r}, independently observed {actual!r}"
                except Exception as exc:
                    status = "failed"
                    detail = str(exc)[:300]
                observed.append(dict(
                    attempt=attempt_id,
                    test=cid,
                    status=status,
                    elapsed=round(time.monotonic() - t0, 3),
                    detail=detail,
                ))
        finally:
            browser.close()

    # 1. Write independent SQLite outcomes table (strict schema: outcomes(attempt, test, status))
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS outcomes(attempt TEXT, test TEXT, status TEXT, observed_at REAL, verifier TEXT)")
        con.execute("DELETE FROM outcomes WHERE attempt=?", (attempt_id,))
        now = time.time()
        for row in observed:
            con.execute(
                "INSERT INTO outcomes(attempt, test, status, observed_at, verifier) VALUES(?,?,?,?,?)",
                (row["attempt"], row["test"], row["status"], now, "independent_playwright_v1"),
            )
        con.commit()
    finally:
        con.close()

    # 2. Write independent JUnit XML file (<attempt_id>.xml)
    junit_path.parent.mkdir(parents=True, exist_ok=True)
    suite = ET.Element("testsuite", name=f"independent-{attempt_id}", tests=str(len(observed)),
                       failures=str(sum(1 for r in observed if r["status"] == "failed")),
                       skipped=str(sum(1 for r in observed if r["status"] == "skipped")))
    for row in observed:
        tc = ET.SubElement(suite, "testcase", name=row["test"], time=str(row["elapsed"]))
        if row["status"] == "failed":
            fail = ET.SubElement(tc, "failure", message=row["detail"] or "Independent check failed")
            fail.text = row["detail"]
        elif row["status"] == "skipped":
            ET.SubElement(tc, "skipped")
    ET.ElementTree(suite).write(junit_path, encoding="utf-8", xml_declaration=True)
    print(json.dumps(dict(attempt=attempt_id, count=len(observed),
                          passed=sum(1 for r in observed if r["status"] == "passed"),
                          failed=sum(1 for r in observed if r["status"] == "failed"))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", required=True)
    parser.add_argument("--sqlite", required=True)
    parser.add_argument("--junit", required=True)
    args = parser.parse_args()
    run_independent(Path(args.spec), Path(args.sqlite), Path(args.junit))
