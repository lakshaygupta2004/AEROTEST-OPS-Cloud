"""Focused regression tests for Agent 02/03 reliability, RFC 9309 robots.txt,
visible-HTML challenge detection, multi-case assertion validation, and step-scoped AI Repair."""
import copy
import json
from unittest.mock import MagicMock, patch

import pytest

from backend import (
    api,
    assertions,
    automation as auto,
    db,
    diagnostics,
    direct_access,
    intelligence as ai,
    web_policy,
)


def test_response_schema_binds_acceptance_ids_and_dom_operations():
    story = {"acceptance": ["Homepage loads cleanly.", "Search displays results."]}
    gen_schema = ai.response_schema(ai.GeneratedDesign, {"story": story})
    assert gen_schema["$defs"]["GeneratedCase"]["properties"]["requirement"]["enum"] == story["acceptance"]

    dom = [
        {"selector": "stationFrom", "operations": ["fill", "press", "assert_ui"]},
        {"selector": "Search", "operations": ["click", "assert_ui"]},
    ]
    plan_schema = ai.response_schema(ai.Plan, {"scoped": True, "dom": dom, "required_ids": ["TC001", "TC002"]})
    assert plan_schema["$defs"]["Binding"]["properties"]["id"]["enum"] == ["TC001", "TC002"]
    assert plan_schema["$defs"]["Action"]["properties"]["selector"]["enum"] == ["Search", "stationFrom"]
    assert plan_schema["$defs"]["Action"]["properties"]["operation"]["enum"] == ["assert_ui", "click", "fill", "press"]


def test_bind_literals_never_corrupts_structured_assertion_actions():
    plan = {"tests": [{"id": "TC001", "actions": [{"selector": "root", "operation": "expect_text", "value": "old"}]}]}
    literals = {"TC001": [{"kind": "visible", "target": "Flight search interface"}]}
    auto._bind_literals(plan, literals)
    assert isinstance(plan["tests"][0]["actions"][0]["value"], str)
    assert plan["tests"][0]["actions"][0]["value"] == "old"

    literals_str = {"TC001": "Ready"}
    auto._bind_literals(plan, literals_str)
    assert plan["tests"][0]["actions"][0]["value"] == "Ready"


def test_agent03_bounded_correction_retry(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-isolated-dummy")
    monkeypatch.setenv("AEROTEST_TARGETS", "http://127.0.0.1:5199/")
    monkeypatch.delenv("AEROTEST_OWNER_SCOPES", raising=False)
    case = {
        "id": "TC001",
        "requirement": "Homepage loads",
        "scenario": "Open homepage",
        "title": "Homepage",
        "preconditions": "Open",
        "steps": ["Check form visible"],
        "expected": "Search form visible",
        "expected_ui_text": "",
        "assertions": [{"kind": "visible", "target": "Search form"}],
        "data": "",
        "suite": "Smoke",
        "technique": "Positive",
        "priority": "P1",
        "severity": "S2",
    }
    r = {
        "inputs": {"url": "http://127.0.0.1:5199/", "confirmed": True, "engine": "python", "source_mode": "prompt"},
        "documents": {"body": {"cases": [case]}},
        "usage": [],
    }
    dom = [{"selector": "#form", "role": "form", "type": "form", "enabled": True}]
    bad_plan = {"tests": [{"id": "TC001", "actions": [{"selector": "#form", "operation": "expect_text", "value": "x"}]}]}
    good_plan = {"tests": [{"id": "TC001", "actions": [{"selector": "#form", "operation": "assert_ui", "value": "1"}]}]}
    calls = []

    def fake_ask(run, agent, task, data, schema, stream=False):
        calls.append(data)
        return copy.deepcopy(bad_plan if len(calls) == 1 else good_plan)

    fake_ask.__module__ = "backend.intelligence"
    with patch.object(auto, "inspect", return_value=dom), patch.object(ai, "ask", fake_ask):
        out = auto.generate(r)
    assert len(calls) == 2
    assert "previous_validation_feedback" in calls[1]
    assert "assert_ui" in calls[1]["previous_validation_feedback"]
    assert "test_run.py" in out["files"]


def test_rfc9309_robots_wildcard_enforcement():
    lines = [
        "User-agent: *",
        "Disallow: */s?k=*&rh=n*p_*p_*p_",
        "Disallow: /dp/product-availability/",
        "Disallow: /viewcart",
        "Allow: /assets/*.js$",
    ]
    policy = direct_access.RobotsPolicy(lines)
    assert policy.can_fetch("AEROTEST-OPS", "/") is True
    assert policy.can_fetch("AEROTEST-OPS", "/assets/main.js") is True
    assert policy.can_fetch("AEROTEST-OPS", "/viewcart") is False
    assert policy.can_fetch("AEROTEST-OPS", "/dp/product-availability/B001") is False
    assert policy.can_fetch("AEROTEST-OPS", "/prefix/s?k=laptop&rh=n1p_2p_3p_4") is False

    delayed = direct_access.RobotsPolicy(["User-agent: *", "Crawl-delay: 5"])
    assert delayed.crawl_delay_found is True


def test_visible_html_challenge_ignores_script_flags_and_blocks_real_captcha():
    url = "https://example.org/"
    policy = dict(
        website_id="a" * 32, reference="DIRECT-READ-ONLY", mode="external_read_only",
        expires=9999999999, limit=20, interval_ms=500, ip="8.8.8.8",
        routes=[dict(method="GET", path="/", resource="document")],
        controls={"root": ["body", ["wait_visible"]]}, views={"/": "root"},
    )

    def run_body(html_bytes):
        relay = web_policy.WebRelay(url, policy, None, True)
        route = MagicMock()
        q = route.request
        q.url, q.method, q.resource_type, q.redirected_from, q.post_data_buffer = url, "GET", "document", None, None
        conn = MagicMock()
        resp = conn.getresponse.return_value
        resp.status = 200
        resp.getheader.side_effect = lambda name, default=None: "text/html" if name == "Content-Type" else default
        resp.read.return_value = html_bytes
        with patch("backend.web_policy.http.client.HTTPSConnection", return_value=conn):
            relay.handle(route)
        return relay.block

    # Feature flag inside <script> must NOT false-positive
    assert run_body(b'<html><script>window.__CFG={"isReCaptchaEnabled":true};</script><body><h1>Shop</h1></body></html>') is None
    # Genuine visible challenge and CAPTCHA widgets MUST still block strictly
    assert run_body(b'<html><body><h1>Verify you are human</h1></body></html>') == "challenge"
    assert run_body(b'<html><body><div class="g-recaptcha" data-sitekey="abc"></div></body></html>') == "challenge"
    assert run_body(b'<html><body><div class="cf-turnstile"></div></body></html>') == "challenge"
    assert run_body(b'<html><body><p>Access Denied</p></body></html>') == "challenge"


def test_reviewed_literals_reports_all_invalid_structured_cases():
    cases = [
        {"id": "TC001", "requirement": "R1", "assertions": [{"kind": "exact", "target": "Banner", "value": None}]},
        {"id": "TC002", "requirement": "R2", "assertions": [{"kind": "count", "target": "Items", "value": "abc"}]},
    ]
    with pytest.raises(assertions.UnresolvedAssertion) as exc:
        assertions.reviewed_literals({}, cases)
    msg = str(exc.value)
    assert "TC001" in msg and "TC002" in msg


def test_ai_repair_updates_only_actual_failed_step():
    plan = {
        "tests": [
            {
                "id": "T1",
                "actions": [
                    {"selector": "#btn", "operation": "click", "value": "-"},
                    {"selector": "#out", "operation": "expect_text", "value": "OK"},
                ],
            },
            {
                "id": "T2",
                "actions": [
                    {"selector": "#btn", "operation": "click", "value": "-"},
                    {"selector": "#other", "operation": "click", "value": "-"},
                    {"selector": "#out", "operation": "expect_text", "value": "OK"},
                ],
            },
        ]
    }
    approved_dom = [
        {"selector": "#btn", "role": "button", "type": "button", "enabled": True},
        {"selector": "#other", "role": "button", "type": "button", "enabled": True},
        {"selector": "#out", "role": "output", "type": "output", "enabled": True},
    ]
    new_dom = [
        {"selector": "#btn-v2", "role": "button", "type": "button", "enabled": True},
        {"selector": "#other", "role": "button", "type": "button", "enabled": True},
        {"selector": "#out", "role": "output", "type": "output", "enabled": True},
    ]
    attempt = {
        "id": "att1",
        "hash": "h1",
        "config": {"timeout": 5},
        "frames": [],
        "cases": [{"id": "T1", "expected": "OK"}, {"id": "T2", "expected": "OK"}],
        "bindings": {t["id"]: t["actions"] for t in plan["tests"]},
        "results": {
            "T1": {"status": "failed", "step": 1, "retry": 0, "diagnostic": {"operation": "click", "step": 1, "locator": "#btn", "match_count": 0}},
            # T2 PASSED step 1 (#btn) and failed at step 2 (#other)!
            "T2": {"status": "failed", "step": 2, "retry": 0, "diagnostic": {"operation": "click", "step": 2, "locator": "#other", "match_count": 0}},
        },
    }
    r = {
        "run_id": "a" * 32,
        "inputs": {"url": "http://127.0.0.1:5199/", "confirmed": True, "engine": "python", "source_mode": "prompt"},
        "documents": {"body": {"cases": [{"id": "T1", "expected": "OK"}, {"id": "T2", "expected": "OK"}]}},
        "automation": {"hash": "h1", "revision": 1, "body": {"dom": approved_dom, "files": {"bindings.json": json.dumps(plan)}}},
        "attempts": [attempt],
        "repairs": [],
    }
    with patch.object(api, "eligible"), patch.object(auto, "inspect", return_value=new_dom), \
         patch.object(auto, "validate"), patch.object(api, "save"), \
         patch.object(api.ai, "ask", return_value={"selector": "#btn", "replacement": "#btn-v2", "diagnosis": "Renamed"}):
        api.repair(r, "propose", {})
    proposal = r["repairs"][-1]
    assert len(proposal["diff"]) == 1
    assert proposal["diff"][0]["test"] == "T1" and proposal["diff"][0]["step"] == 1
    # T2 step 1 was NOT the failing step, so it must remain untouched!
    t2_step1 = next(t for t in proposal["plan"]["tests"] if t["id"] == "T2")["actions"][0]
    assert t2_step1["selector"] == "#btn"


def test_diagnostics_maps_new_contract_errors():
    for msg, expected_code in [
        ("Reference an exact acceptance criterion", "invalid_data"),
        ("Bind every reviewed assertion once in order, finishing with the last check", "automation_contract"),
        ("Use only approved assertions", "automation_contract"),
        ("Provider response was truncated by the token cap. Review the budget or simplify the request before retrying.", "provider_output"),
        ("Add cases for acceptance criterion 2, 3", "design_coverage"),
    ]:
        detail = diagnostics.capture(db.Problem(msg), {}, "agent03")
        assert detail["code"] == expected_code


def test_java_template_wraps_webdriver_exception_for_allure_reconciliation():
    from pathlib import Path
    src = (Path(db.ROOT) / "backend/Scenario.java.txt").read_text(encoding="utf-8")
    assert "if (e instanceof AssertionError) throw e;" in src
    assert "throw new AssertionError(e.getClass().getSimpleName(), e);" in src


def test_acceptance_quote_enum_guard_and_normalization():
    from backend import pipeline
    quoted = ['"The search input is visible."', '"The submit button is visible."']
    schema = ai.response_schema(ai.GeneratedDesign, {"story": {"acceptance": quoted}})
    # Literal quotes inside acceptance criteria must not break OpenAI strict enum compilation
    assert "enum" not in schema["$defs"]["GeneratedCase"]["properties"]["requirement"]
    r = {"story": {"body": {"acceptance": quoted}}}
    design = {
        "cases": [
            {
                "id": "C1", "requirement": "The search input is visible", "scenario": "S1", "title": "T1",
                "preconditions": "Open", "steps": ["Check"], "expected": "Visible", "expected_ui_text": "",
                "assertions": [{"kind": "visible", "target": "Search input"}], "data": "",
                "suite": "Smoke", "technique": "Positive", "priority": "P1", "severity": "S2",
            },
            {
                "id": "C2", "requirement": "The submit button is visible.", "scenario": "S2", "title": "T2",
                "preconditions": "Open", "steps": ["Check"], "expected": "Visible", "expected_ui_text": "",
                "assertions": [{"kind": "visible", "target": "Submit button"}], "data": "",
                "suite": "Smoke", "technique": "Positive", "priority": "P1", "severity": "S2",
            },
        ]
    }
    validated = pipeline.validate_design(r, design)
    assert [c["requirement"] for c in validated["cases"]] == quoted


def test_web_runner_waits_for_load_on_direct_read_only():
    from pathlib import Path
    runner = (Path(db.ROOT) / "backend/web_runner.txt").read_text(encoding="utf-8")
    assert "DIRECT-READ-ONLY" in runner and "wait_until='load'" in runner

