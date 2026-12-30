"""Read-only tests: Connected is scoped access, Verified is a local capability.

checked/verified apply only to the current configuration and latest test. Cached
results are process-local observations, not continuous health monitoring.
"""
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from openai import APIConnectionError
from requests.exceptions import ConnectionError as RequestConnectionError, Timeout as RequestTimeout

from . import db, intelligence, integrations, validation
from .automation import safe_env

# Only setting names and public capability descriptions are returned to the UI.
CATALOG = {
    "openai": ("OpenAI", "OPENAI_API_KEY", "Read configured model metadata. No inference or billing check."),
    "jira": ("Jira", "JIRA_BASE_URL JIRA_EMAIL JIRA_API_TOKEN JIRA_PROJECT", "Read identity and project. No ticket changes."),
    "vault": ("Credential Vault", "AEROTEST_VAULT_KEY", "Round-trip a disposable value in memory. No stored profile access."),
    "jira_mcp": ("Jira MCP", "JIRA_PROJECT JIRA_BASE_URL JIRA_MCP_URL JIRA_MCP_STORIES_TOOL", "Inspect the read-only tool schema. No story retrieval or REST fallback."),
    "diagnostics": ("Interactive diagnostics", "AEROTEST_ALLOW_INTERACTIVE_TERMINAL", "Check local policy and Python version only. No terminal session."),
    "outlook": ("Outlook MCP", "OUTLOOK_MCP_URL OUTLOOK_REPORT_TO", "Discover draft, send and schedule tools. No mail actions."),
    "sqlite": ("External SQLite", "AEROTEST_VALIDATION_DB", "Read outcomes schema with the fixed read-only query."),
    "junit": ("JUnit XML", "AEROTEST_JUNIT_DIR", "Read one approved XML file and check testcase names."),
    "android": ("Android / Appium", "AEROTEST_APPIUM_SESSION AEROTEST_ANDROID_PACKAGE", "Discover ADB devices and check the configured application. No notifications or permission changes."),
    "playwright": ("Playwright", "", "Launch Chromium and run a local page check."),
    "selenium": ("Selenium", "", "Launch Chrome with the pinned driver and check a local page."),
    "java": ("Java JDK", "", "Run Java and the compiler."),
    "maven": ("Maven", "", "Run Maven version check."),
    "allure": ("Allure", "", "Run the local Allure CLI version check."),
    "extent": ("ExtentReports", "", "Generate a temporary offline Spark report."),
    "log4j": ("Log4j2", "", "Write a temporary agent and combined event.")
}
_LOCK = threading.Lock()
_LAST = {}
TOOLS = db.ROOT/"data/tools/log4j"
TARGET = db.ROOT/"backend/target"


def drivers():
    return db.find_chromedrivers()


def configuration_key(key, dependencies):
    names = CATALOG[key][1].split() + {
        "openai": ["OPENAI_MODEL_PRIMARY", "OPENAI_BASE_URL", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID"],
        "outlook": ["OUTLOOK_MCP_TOKEN", "OUTLOOK_MCP_TOOL", "OUTLOOK_MCP_DRAFT", "OUTLOOK_MCP_SCHEDULE"],
        "android": ["AEROTEST_APPIUM"],
        "jira_mcp": ["JIRA_MCP_TOKEN"],
    }.get(key, [])
    # Keep only a private fingerprint, never setting values, in the probe cache.
    return db.digest([[(name, os.getenv(name)) for name in names], dependencies,
                      db.MAVEN, db.ALLURE, os.getenv("PATH"), os.getenv("JAVA_HOME")])


_OPTIONAL_KEYS = {"vault", "jira_mcp", "diagnostics", "outlook", "sqlite", "junit", "android"}
_DISPLAY_MAP = {
    "Connected": "Connected",
    "Verified": "Tested",
    "Configured": "Ready",
    "Unconfigured": "Not configured",
    "Unavailable": "Blocked",
    "Failed": "Failed",
}


def describe(key):
    label, names, scope = CATALOG[key]
    if key=='outlook' and os.getenv('OUTLOOK_MCP_URL')=='http://127.0.0.1:8001/mcp':
        names='OUTLOOK_MCP_URL OUTLOOK_MCP_TOKEN'
        label='Gmail & Outlook MCP'
        scope='Gmail SMTP over STARTTLS (default), optional Outlook, and local EML. Sending requires a reviewed preview.'
    missing = [n for n in names.split() if not os.getenv(n, "").strip()]
    if key == "vault" and missing:
        from . import local_vault
        if local_vault.vault_status().get("ready"):
            missing = []
            scope = "Local Windows DPAPI-protected Fernet vault active (enterprise vault optional)."
    deps = []
    for exe, path in {
        "java": [("java","java"),("javac","javac")],
        "maven": [("Maven",db.MAVEN),("java","java")],
        "allure": [("Allure CLI",db.ALLURE),("java","java")],
        "extent": [("java","java")], "log4j": [("java","java")], "android": [("adb","adb")]
    }.get(key, []):
        if key == "android":
            from . import mobile_wireless
            if not mobile_wireless._adb_bin():
                deps.append(exe)
            continue
        if not shutil.which(path):
            deps.append(exe)
    if key == "selenium" and len(drivers()) < 1:
        deps.append("Matching ChromeDriver binary")
    if key == "extent" and (not (TARGET/"classes/Report.class").is_file() or
                            not list((TARGET/"dependency").glob("extentreports-*.jar"))):
        deps.append("Maven compile and dependency copy")
    if key == "log4j" and not all((TOOLS/name).is_file() for name in
                                  ("AgentLog.class", "log4j-api.jar", "log4j-core.jar")):
        deps.append("install_logging.py")
    base = "Unconfigured" if missing else "Unavailable" if deps else "Configured"
    from . import cloud
    if key == "diagnostics" and cloud.is_cloud():
        base = "Unavailable"
        deps.append("Disabled remotely in Cloud profile")
    elif key == "diagnostics" and not missing and os.getenv("AEROTEST_ALLOW_INTERACTIVE_TERMINAL", "").lower() != "true":
        base = "Unavailable"
    tier = "optional" if key in _OPTIONAL_KEYS else "required"
    optional_note = ""
    if key == "outlook" and base == "Unconfigured":
        optional_note = "Optional. Check Email & Mobile for the current mailbox session."
    elif key == "android" and base == "Unconfigured":
        optional_note = "Optional legacy Appium adapter. Wireless Python UIAutomator2 is available in Email & Mobile without Node.js."
    elif key == "vault" and base == "Unconfigured":
        optional_note = "Optional for anonymous testing. Initialize local Windows DPAPI vault in Websites & Vault for login tests."
    result = dict(id=key, label=label, capabilities=scope, settings=names.split(), missing=missing,
                  dependencies=deps, configuration=base, status=base, checked=None, verified=None,
                  permissions="Not checked", detail="No connection test in this process.", cache_state="untested",
                  tier=tier, optional_note=optional_note)
    previous = _LAST.get(key)
    if previous:
        if previous.get("_configuration") == configuration_key(key, deps):
            result.update({name: value for name, value in previous.items() if not name.startswith("_")})
            result["cache_state"] = "cached"
        else:
            _LAST[key] = dict(previous, _configuration=None)
            result.update(cache_state="stale", detail="Host configuration changed. Run a new connection test.")
    state = result["status"]
    success = state in ("Connected", "Verified")
    result["connection"] = ("Local only" if state == "Verified" else "Connected" if state == "Connected"
                            else "Disconnected or unavailable" if state in ("Failed", "Unavailable", "Unconfigured") else "Untested")
    result["last_success"] = result["checked"] if success else None
    if key == "diagnostics" and base == "Unavailable":
        action = "Diagnostics disabled. Obtain process-specific operator approval."
    elif missing or deps:
        action = "Provision " + ", ".join(missing + deps)
    elif success:
        action = {
            "jira_mcp": "Select MCP explicitly for approved project keys.",
            "jira": "Keep issue imports and writes approval-gated.",
            "outlook": "Resolve any missing tools and review a sanitized preview before approval.",
            "android": "Request separate device approval for notification tests.",
            "vault": "Confirm custody and site binding before synthetic login.",
            "sqlite": "Compare the approved attempt in Reporting.",
            "junit": "Compare the approved attempt in Reporting.",
            "diagnostics": "Use the allowlist only in an authorized Studio session.",
            "openai": "Check data approval and inference limits before generation."
        }.get(key, "Retest after installation changes.")
    else:
        action = "Review access and diagnostics, then retest." if result["checked"] else "Run the scoped test with approved access."
    result["display_status"] = ("Optional" if tier == "optional" and state == "Unconfigured"
                                else _DISPLAY_MAP.get(state, state))
    result["next_action"] = action
    return result


def probe(key):
    if key == "jira_mcp":
        from .jira_mcp import stories
        stories(os.environ["JIRA_PROJECT"], discovery_only=True)
        return "Connected", "Read-only schema recognized. No story call made."
    if key == "vault":
        from cryptography.fernet import Fernet
        from . import local_vault
        vkey = local_vault.get_vault_key()
        db.require(vkey, "Vault key unavailable", 503)
        vault = Fernet(vkey)
        sample = os.urandom(32)
        if vault.decrypt(vault.encrypt(sample)) != sample:
            return "Failed", "Encryption check failed."
        return "Verified", "In-memory encryption only. Existing records and login untested."
    if key == "diagnostics":
        import sys
        if os.getenv("AEROTEST_ALLOW_INTERACTIVE_TERMINAL", "").lower() != "true":
            return "Unavailable", "Disabled by host policy."
        subprocess.run([sys.executable, "-I", "--version"], env=safe_env(), capture_output=True, timeout=10, check=True)
        return "Verified", "Python version command passed. Interactive session untested."
    if key == "openai":
        model = os.getenv("OPENAI_MODEL_PRIMARY","gpt-4.1")
        if intelligence.client().models.retrieve(model).id != model:
            return "Failed", "Model identifier did not match."
        return "Connected", "Requested model visible. Generation still needs a live run."
    if key == "jira":
        project = os.environ["JIRA_PROJECT"]
        if not re.fullmatch("[A-Z][A-Z0-9_]*",project):
            return "Failed", "Invalid project key."
        intelligence.jira("myself")
        if intelligence.jira("project/"+project)["key"] != project:
            return "Failed", "Project does not match."
        return "Connected", "Identity and project readable. Write access untested."
    if key == "outlook":
        if os.getenv('OUTLOOK_MCP_URL')=='http://127.0.0.1:8001/mcp':
            from .personal_mail import call
            n=len(call('capabilities',{})['templates'])
            db.require(n>=6,'Unexpected connector response')
            return 'Verified',f'Local Gmail/Outlook MCP and {n} templates available. Mailbox sign-in and delivery are separate checks.'
        flags = integrations.send_mail(os.environ["OUTLOOK_MCP_URL"], {}, "probe")
        absent = [k for k in ("draft","mail","queue") if not flags.get(k)]
        return "Connected", "Missing tools: "+", ".join(absent) if absent else "All three tool names advertised. Delivery untested."
    if key == "sqlite":
        validation.external(os.environ["AEROTEST_VALIDATION_DB"], "readiness")
        return "Connected", "Read-only outcomes query succeeded. No attempt compared."
    if key == "junit":
        from defusedxml import ElementTree
        folder = Path(os.environ["AEROTEST_JUNIT_DIR"])
        if not folder.is_dir():
            return "Unavailable", "JUnit directory unavailable."
        file = next((p for p in folder.glob("*.xml") if not p.is_symlink() and p.is_file()), None)
        if not file or file.stat().st_size > 5000000:
            return "Unavailable", "Provide a regular JUnit XML file up to 5 MB."
        cases = list(ElementTree.parse(file).iter("testcase"))
        if not cases or not all(t.get("name") for t in cases):
            return "Failed", "Named testcase elements missing."
        return "Connected", "Named cases readable. No attempt compared."
    if key == "android":
        devices = integrations.devices()
        if len(devices) != 1 or devices[0]["state"] != "device":
            return "Unavailable", "Connect exactly one authorized device."
        state = integrations.mobile(dict(operation="app_state",confirmed=True),readiness=True)
        if state not in (1,2,3,4):
            return "Failed", "App not installed in the configured session."
        return "Connected", devices[0]["kind"]+" detected. Appium reports application installed. Push untested."
    if key == "playwright":
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(env=safe_env())
            try:
                if browser.new_page().evaluate("1+1") != 2:
                    return "Failed", "Chromium evaluation failed."
            finally:
                browser.close()
    elif key == "selenium":
        from selenium import webdriver
        from selenium.webdriver.chrome.service import Service
        options = webdriver.ChromeOptions()
        options.add_argument("--headless=new")
        options.add_argument("--disable-background-networking")
        options.add_argument("--disable-component-update")
        options.add_argument("--no-first-run")
        with webdriver.Chrome(service=Service(str(drivers()[0]),env=safe_env()), options=options) as driver:
            if driver.execute_script("return 1+1") != 2:
                return "Failed", "Chrome evaluation failed."
    else:
        with tempfile.TemporaryDirectory(dir=db.ROOT, prefix=".center-probe-") as tmp:
            folder = Path(tmp)
            def run(*args, data=""):
                subprocess.run(args,cwd=folder,env=dict(safe_env(),ALLURE_NO_ANALYTICS="true"),
                               capture_output=True,timeout=30,input=data.encode(),check=True)
            if key == "extent":
                recorded = str(round(time.time() * 1000))
                (folder/"test.tsv").write_text(f"Probe\tPASS\tlocal\t{recorded}\t{recorded}\n")
                run("java","-cp",os.pathsep.join(map(str,[TARGET/"classes",TARGET/"dependency/*"])),
                    "Report","test.tsv","extent.html",recorded,recorded)
                if 'status="pass"' not in (folder/"extent.html").read_text(encoding="utf8"):
                    return "Failed", "Test result missing from Spark report."
            elif key == "log4j":
                run("java","-cp",os.pathsep.join(map(str,[TOOLS,TOOLS/"*"])),"AgentLog",
                    "1 MB","yyyy-MM-dd","2",data='agent01 {"event":"readiness"}\n')
                for name in ("combined","agent01"):
                    if "readiness" not in (folder/(name+".log")).read_text():
                        return "Failed", "Missing probe event."
            elif key == "java":
                run("java","-version")
                run("javac","-version")
            else:
                run(db.MAVEN if key == "maven" else db.ALLURE,"--version")
    return "Verified", "Local capability test passed."


def register(api):
    @api.get("/integration-center")
    def inventory():
        from . import mobile_wireless, independent_reconcile
        rt = mobile_wireless.runtime_info()
        rec = {
            "sqlite_ready": (db.DB.parent / "independent" / "outcomes.sqlite").is_file(),
            "mysql_configured": bool(os.getenv("AEROTEST_MYSQL_DSN")),
        }
        optional_adapters = [
            dict(id="wireless_android", label="Wireless Android (Python UIAutomator2)", tier="optional",
                 status="Ready" if (rt["uiautomator2"] and rt["adb_available"]) else "Not configured",
                 detail="Zero Node.js, zero Appium, zero USB cable. Pair wirelessly in Email & Mobile."),
            dict(id="gmail_smtp", label="Gmail SMTP (Default Email)", tier="optional",
                 status="Ready", detail="STARTTLS + certificate verification. Sign in per session in Email & Mobile."),
            dict(id="android_companion", label="Zero-Debugging Android Companion", tier="optional",
                 status="Optional", detail="NotificationListenerService Kotlin source in mobile_companion_android/."),
            dict(id="mysql", label="External MySQL Evidence Adapter", tier="optional",
                 status="Configured" if rec["mysql_configured"] else "Optional",
                 detail="Optional — not required for local Windows deployment."),
            dict(id="local_reconcile", label="Independent Local Reconciliation (SQLite + JUnit)", tier="optional",
                 status="Ready" if rec["sqlite_ready"] else "Optional",
                 detail="Runs independent subprocess checks without copying AEROTEST outcomes."),
        ]
        return dict(items=[describe(k) for k in CATALOG], optional_adapters=optional_adapters)

    @api.post("/integration-center/<key>")
    def test_connection(key):
        db.require(key in CATALOG,"Unknown integration",404)
        lock = _LOCK
        db.require(lock.acquire(blocking=False),"A connection test is already running",409)
        try:
            info = describe(key)
            context = configuration_key(key, info["dependencies"])
            status = info["configuration"]
            permission = "Not checked"
            detail = "Resolve missing settings or dependencies first."
            if key == "diagnostics" and status == "Unavailable":
                detail = "Disabled by host policy."
            if status == "Configured":
                try:
                    status, detail = probe(key)
                    if status in ("Verified","Connected"):
                        permission = "Allowed for this test only"
                except Exception as exc:
                    code = getattr(exc,"status_code",getattr(exc,"status",None))
                    status = "Failed"
                    detail = "Test failed. Check the endpoint, tool installation and access."
                    if isinstance(exc,PermissionError) or code in (401,403):
                        permission = "Access denied. Check identity and read permissions."
                        detail = "Permission denied."
                    elif code == 429:
                        detail = "Provider rate limit. Retry later."
                    elif isinstance(exc,(FileNotFoundError, ModuleNotFoundError, TimeoutError,
                                         subprocess.TimeoutExpired, APIConnectionError,
                                         RequestConnectionError, RequestTimeout)) or code in (503,504):
                        status, detail = "Unavailable","Dependency, provider or connection unavailable."
            now = time.time()
            _LAST[key] = dict(checked=now, verified=now if status=="Verified" else None,
                              status=status, detail=detail, permissions=permission,
                              _configuration=context)
            return describe(key)
        finally:
            lock.release()
