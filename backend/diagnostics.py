"""Allowlisted failure metadata; never format exception text, source code or locals.

UI contract: run.error remains a string; run.error_details, incident.diagnostic,
agent log diagnostic and failure event diagnostic share the same correlation ID.
"""
from datetime import datetime, timezone
from pathlib import Path
import re
import uuid

from .db import Problem

_ROOT = Path(__file__).resolve().parents[1]
_SOURCE_FILES = frozenset(
    f"{directory}/{path.name}"
    for directory in ("backend", "tests")
    for path in (_ROOT / directory).glob("*.py")
    if re.fullmatch(r"[a-z_]+\.py", path.name)
)
_FIELDS = frozenset((
    "input", "output", "pricing", "model", "usage", "input_tokens", "output_tokens",
    "total_tokens", "run_id", "stage", "single", "scope", "agents", "attempts",
    "inputs", "status", "documents", "automation", "story", "approvals", "revision",
    "hash", "body", "cases", "tests", "results", "id", "durationMs", "thread",
    "acceptance", "source_mode", "prompt", "url", "issue", "confirmed",
))
_CLASSES = frozenset((
    "Exception", "RuntimeError", "KeyError", "IndexError", "AttributeError",
    "TypeError", "ValueError", "ValidationError", "OSError", "FileNotFoundError",
    "PermissionError", "TimeoutError", "ConnectionError", "OperationalError",
    "DatabaseError", "IntegrityError", "Problem", "GraphStateError",
    "APIConnectionError", "APITimeoutError", "RateLimitError", "AuthenticationError",
    "APIStatusError", "GraphRecursionError",
))
_CATALOG = {
    "ui_assertion": ("Expected UI Text needs clarification in Agent 02.",
                     "Review the flagged cases, enter the exact visible text, save and approve a fresh Gate 1 revision."),
    "unexpected": ("An internal pipeline operation failed.",
                   "Use the correlation ID and source location to investigate; retry manually after correcting the cause."),
    "missing_key": ("A required mapping key is missing.",
                    "Check the configuration and stored data shape at the source location, then retry the failed stage manually."),
    "missing_field": ("A required object field is unavailable.",
                      "Check the input schema and installed dependency versions before retrying manually."),
    "invalid_data": ("Pipeline data does not match the expected schema.",
                     "Review the current inputs and configuration; correct the data and obtain any required approvals before retrying."),
    "graph_state": ("The pipeline checkpoint is missing or has an invalid state.",
                    "Start the failed stage explicitly instead of resuming the missing checkpoint; current revision approvals remain required."),
    "storage": ("Pipeline storage could not be accessed.",
                "Check local database and artifact permissions, disk space and database availability before retrying."),
    "connection": ("An upstream service could not be reached.",
                   "Check the configured provider, quota, network and service availability, then retry manually."),
    "timeout": ("A pipeline operation timed out.",
                "Check service availability and execution time limits before retrying manually."),
    "precondition": ("A pipeline precondition was not satisfied.",
                     "Review inputs, configuration, preceding stages and current revision approvals before retrying."),
    "approval": ("The current revision requires human approval.",
                 "Review and explicitly approve the current document or automation revision before retrying."),
    "cancelled": ("The pipeline was cancelled.",
                  "Restart the desired stage manually when ready; existing approval requirements still apply."),
    "provider_config": ("The provider configuration is incomplete or invalid.",
                        "Check host-side provider credentials, model and pricing configuration without sharing secrets, then retry manually."),
    "provider_request": ("The provider rejected the request.",
                         "Check model access, service availability and structured-output support before retrying manually."),
    "provider_usage": ("The provider returned missing or invalid usage accounting.",
                       "Reconcile provider usage before retrying to avoid untracked or duplicate charges."),
    "provider_output": ("The provider response did not match the required output schema.",
                        "Usage was recorded. Review the schema and remaining budget before retrying deliberately."),
    "usage_ledger": ("The run usage ledger is missing or invalid.",
                     "Restore and reconcile the run usage ledger before retrying."),
    "budget": ("The configured token budget is insufficient.",
               "Review the run token budget and usage before retrying manually."),
    "selection": ("No valid tests matched the execution selection.",
                  "Select at least one test from the current approved automation revision before retrying."),
    "compilation": ("Automation compilation failed.",
                    "Review the generated project and local toolchain; changes require a new automation approval before execution."),
    "report": ("Report generation or its dependencies failed.",
               "Check local reporting tools and the completed attempt artifacts, then retry report generation manually."),
    "website_authorization": ("Target website automation requires explicit owner authorization or an approved read-only grant.",
                              "Agent 01 and Agent 02 design work can continue without external website access. For live execution on restricted HTTPS sites, configure an approved scope in Credential Vault → Advanced Authorization Settings."),
    "website_confirmation": ("Target website permission has not been confirmed in Agent 01.",
                             "Check the inline permission confirmation in Agent 01, save inputs, and retry Agent 03."),
    "website_unreachable": ("The target website could not be reached or returned an HTTP error during DOM inspection.",
                            "Confirm the target URL is running and reachable, or continue design-only work in Agent 01 and Agent 02."),
    "website_restricted": ("Automation stopped because the target website presented a CAPTCHA, anti-bot challenge, or restricted access control.",
                           "AEROTEST OPS does not bypass CAPTCHA or security controls. Continue test design or use an authorized test environment."),
    "invalid_url": ("The target URL is invalid or uses an unsupported scheme or format.",
                    "Enter a valid HTTP (local loopback port 1024-65535) or HTTPS URL without embedded credentials or query parameters."),
    "missing_requirements": ("No testing requirements or authorized source were provided for Agent 01.",
                             "Enter requirements, select an authorized Jira story, or upload a requirements file in Agent 01, save inputs, and retry."),
    "unobserved_control": ("An Agent 03 action did not match exactly one observed control.",
                           "Review the rendered controls and permitted page resources. Missing dynamic controls cannot be guessed."),
    "automation_contract": ("Generated automation did not satisfy every approved test case or observed DOM control.",
                            "Review test case steps and observable expectations in Agent 02, then retry Agent 03."),
    "design_coverage": ("Generated test cases did not cover every acceptance criterion from Agent 01.",
                        "Review the acceptance criteria in Agent 01 or retry Agent 02 so every criterion has at least one test case."),
}
_PROBLEMS = {
    "Cancelled": "cancelled",
    "Configure OPENAI_API_KEY on the host": "provider_config",
    "Provider connection or rate limit": "connection",
    "Provider connection or rate limit. Check connectivity and quota before retrying.": "connection",
    "Provider authentication or permission denied. Check the host configuration.": "provider_config",
    "Provider rejected the request. Check model access, service availability and structured-output support.": "provider_request",
    "Configure a valid OpenAI model name": "provider_config",
    "AEROTEST_DEFAULT_TOKEN_BUDGET must be a positive integer": "provider_config",
    "Provider omitted usage": "provider_usage",
    "Provider omitted usage. Reconcile provider usage before retrying.": "provider_usage",
    "Provider returned invalid usage. Reconcile provider usage before retrying.": "provider_usage",
    "Provider returned invalid structured output. Usage was recorded; review the schema and retry deliberately.": "provider_output",
    "Provider response was truncated by the token cap. Review the budget or simplify the request before retrying.": "provider_output",
    "Run usage ledger is missing or invalid. Restore the run before retrying.": "usage_ledger",
    "Reference an exact acceptance criterion": "invalid_data",
    "Bind every reviewed assertion once in order, finishing with the last check": "automation_contract",
    "Use only approved assertions": "automation_contract",
    "Resolve external evidence dependency before automation": "ui_assertion",
    "Token budget insufficient": "budget",
    "Runner timed out": "timeout",
    "Maven compilation failed": "compilation",
    "Report dependency or generation failed": "report",
    "Approve current documents revision first": "approval",
    "Approve current automation revision first": "approval",
    "No matching prior attempt": "selection",
    "No matching tests or invalid selection": "selection",
    "Unknown run": "graph_state",
    "Enter testing requirements": "missing_requirements",
    "Import a source file first": "missing_requirements",
    "Select an authorized Jira story": "missing_requirements",
    "Confirm the authorized website scope first": "website_confirmation",
    "Confirm target website permission in Agent 01 before DOM inspection or execution": "website_confirmation",
    "Review the website scope and confirm it in Agent 01": "website_confirmation",
    "Register this exact URL in Websites & Vault and obtain owner approval": "website_authorization",
    "External website execution requires owner authorization or a configured read-only grant": "website_authorization",
    "External execution requires exact owner and operator approval": "website_authorization",
    "An approved HTTPS website policy is required": "website_authorization",
    "Inactive website profile": "website_authorization",
    "Website scope is inactive or expired. Review Websites & Vault.": "website_authorization",
    "Authorization revoked. Review the current scope.": "website_authorization",
    "Invalid or expired website scope. Review owner settings.": "website_authorization",
    "Target local page unavailable": "website_unreachable",
    "Target unavailable or redirected": "website_unreachable",
    "Target presents a CAPTCHA or human-verification challenge; automation stopped": "website_restricted",
    "Scoped inspection blocked. Check session, permitted routes and readiness controls.": "website_restricted",
    "Enter a valid HTTP or HTTPS target URL": "invalid_url",
    "Use an authorized URL without credentials or parameters": "invalid_url",
    "Plain HTTP is restricted to local loopback ports (1024-65535); use HTTPS for remote websites": "invalid_url",
    "Use a unique observed selector": "unobserved_control",
    "Bind every approved case once": "automation_contract",
    "A final assertion is required": "automation_contract",
    "Operation outside the observed website contract": "automation_contract",
}


from .direct_access import MESSAGES as _ACCESS_MESSAGES
_PROBLEMS['No safe identifiable controls discovered on target page'] = 'direct_empty'
for _reason, _message in _ACCESS_MESSAGES.items():
    _code = 'direct_' + _reason
    _PROBLEMS[_message] = _code
    _CATALOG[_code] = (_message, "Check the permitted target and network settings or use an authorized test environment.")


class GraphStateError(RuntimeError):
    """The persisted graph state is absent or cannot be safely resumed."""


def _identifier(value):
    return value if type(value) is str and re.fullmatch(r"[a-f0-9]{32}", value) else None


def _field(value):
    return value if type(value) is str and value in _FIELDS else None


def _location(frame):
    try:
        path = Path(frame.f_code.co_filename).resolve().relative_to(_ROOT)
        # Generated artifacts and dependency paths can contain user-controlled names.
        relative = str(path).replace("\\", "/")
        if relative in _SOURCE_FILES:
            return relative
    except (OSError, ValueError):
        pass
    return "<external>"


def sanitize(detail):
    """Rebuild only the diagnostic schema, including fixed catalog text, at log boundaries."""
    detail = detail if type(detail) is dict else {}
    code = detail.get("code")
    if type(code) is not str or code not in _CATALOG:
        code = "unexpected"
    message, recovery = _CATALOG[code]
    frames = []
    stack = detail.get("stack")
    stack = stack if type(stack) is list else []
    for frame in stack[-24:]:
        if not isinstance(frame, dict):
            continue
        file = frame.get("file")
        if type(file) is not str or file not in _SOURCE_FILES:
            file = "<external>"
        line = frame.get("line")
        frames.append({"file": file, "line": line if type(line) is int and line > 0 else None})
    timestamp = detail.get("timestamp")
    if type(timestamp) is not str or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+00:00", timestamp):
        timestamp = datetime.now(timezone.utc).isoformat()
    agent = detail.get("agent")
    if type(agent) is not str or agent not in {f"agent0{i}" for i in range(1, 7)}:
        agent = "pipeline"
    exception = detail.get("exception_class")
    if type(exception) is not str or exception not in _CLASSES:
        exception = "Exception"
    missing = detail.get("missing_key")
    missing = missing if type(missing) is int and 0 <= missing <= 6 else _field(missing)
    return dict(timestamp=timestamp, run=_identifier(detail.get("run")),
                attempt=_identifier(detail.get("attempt")), agent=agent,
                correlation=_identifier(detail.get("correlation")) or uuid.uuid4().hex,
                code=code, exception_class=exception, missing_key=missing,
                missing_field=_field(detail.get("missing_field")),
                source=next((frame for frame in reversed(frames) if frame["file"] != "<external>"),
                            frames[-1] if frames else None),
                stack=frames, message=message, suggested_recovery=recovery)


def capture(exc, run, agent="pipeline", cancelled=False):
    """Capture structure only. Even Problem text is untrusted unless exactly allowlisted."""
    code = "unexpected"
    missing_key = missing_field = None
    if isinstance(exc, GraphStateError):
        code = "graph_state"
    elif isinstance(exc, KeyError):
        code = "missing_key"
        if exc.args:
            value = exc.args[0]
            missing_key = value if type(value) is int and 0 <= value <= 6 else _field(value)
    elif isinstance(exc, AttributeError):
        code, missing_field = "missing_field", _field(exc.name)
    elif isinstance(exc, TimeoutError):
        code = "timeout"
    elif isinstance(exc, ConnectionError):
        code = "connection"
    elif isinstance(exc, OSError) or type(exc).__name__ in ("OperationalError", "DatabaseError", "IntegrityError"):
        code = "storage"
    elif isinstance(exc, (TypeError, ValueError, IndexError)) or type(exc).__name__ == "ValidationError":
        code = "invalid_data"
    elif isinstance(exc, Problem) and getattr(exc, "ui_assertion", False):
        code = "ui_assertion"
    elif isinstance(exc, Problem):
        msg = exc.args[0] if exc.args and type(exc.args[0]) is str else ""
        if msg.startswith("Add cases for acceptance criterion "):
            code = "design_coverage"
        else:
            code = _PROBLEMS.get(msg, "precondition")
    if cancelled:
        code = "cancelled"
    frames = []
    tb = exc.__traceback__
    while tb is not None:
        frames.append({"file": _location(tb.tb_frame), "line": tb.tb_lineno})
        tb = tb.tb_next
    run = run if isinstance(run, dict) else {}
    attempts = run.get("attempts")
    attempts = attempts if isinstance(attempts, list) else []
    attempt = attempts[-1].get("id") if attempts and isinstance(attempts[-1], dict) else None
    return sanitize(dict(code=code, exception_class=type(exc).__name__, agent=agent,
                         run=run.get("run_id"), attempt=attempt, stack=frames,
                         missing_key=missing_key, missing_field=missing_field))


def summary(detail):
    """A backwards-compatible, actionable run.error string with no exception payload."""
    source = detail["source"]
    where = f" at {source['file']}:{source['line']}" if source else ""
    missing = detail["missing_key"]
    key = f" Missing key: {missing}." if missing is not None else ""
    return (f"{detail['exception_class']}{where}: {detail['message']}{key} "
            f"{detail['suggested_recovery']} Correlation: {detail['correlation']}")
