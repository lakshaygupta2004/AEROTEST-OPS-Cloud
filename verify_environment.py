"""Readiness checks only. Never display paths, URLs or credentials."""
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from backend import db
from backend.automation import safe_env
from playwright.sync_api import sync_playwright


def external_settings():
    """Presence only. No service calls, mail, device operations or target visits."""
    for label, keys in (
        ("OpenAI", ("OPENAI_API_KEY",)),
        ("Jira", ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_PROJECT")),
        ("Target", ("AEROTEST_TARGETS",)),
        ("SQLite outcomes", ("AEROTEST_VALIDATION_DB",)),
        ("JUnit artifacts", ("AEROTEST_JUNIT_DIR",)),
        ("Outlook MCP", ("OUTLOOK_MCP_URL", "OUTLOOK_REPORT_TO")),
        ("Appium", ("AEROTEST_APPIUM_SESSION", "AEROTEST_ANDROID_PACKAGE")),
        ("Optional Android capture", ("AEROTEST_ANDROID_EVIDENCE_ID",)),
    ):
        missing = [key for key in keys if not os.getenv(key, "").strip()]
        print(label, "missing " + ", ".join(missing) if missing else "settings present, unverified")
    print("Outlook bearer", "present, unverified" if os.getenv("OUTLOOK_MCP_TOKEN") else "absent, depends on gateway")
    print("Android platform tools", "adb found" if shutil.which("adb") else "adb missing from PATH")
    try:
        rates = json.loads(os.getenv("AEROTEST_PRICES", "{}"))[os.getenv("OPENAI_MODEL_PRIMARY", "gpt-4.1").strip()]
        if isinstance(rates, dict) and set(rates) == {"input", "output"}:
            rates = [rates["input"], rates["output"]]
        valid = isinstance(rates, list) and len(rates) == 2 and all(
            type(n) in (int, float) and math.isfinite(n) and n >= 0 for n in rates)
    except (ValueError, TypeError, KeyError, OverflowError):
        valid = False
    print("Primary model rates", "present, unverified" if valid else "missing or invalid AEROTEST_PRICES")


def java_ready(executable):
    """Check the selected Java executable without exposing paths or output."""
    resolved = shutil.which(str(executable))
    if not resolved:
        return False
    try:
        result = subprocess.run([resolved, "-version"], capture_output=True,
                                text=True, timeout=15)
        version = re.search(r'(?:openjdk|java|javac)\s+(?:version\s+)?"?(\d+)(?:\.(\d+))?',
                            result.stdout + result.stderr)
        if result.returncode != 0 or version is None:
            return False
        major = int(version[2] or 0) if version[1] == "1" else int(version[1])
        return major >= 17
    except (OSError, subprocess.TimeoutExpired):
        return False


def main():
    failures=[]
    def probe(label,ok):
        print("PASS" if ok else "MISSING",label)
        if not ok:
            failures.append(label)

    probe("Project Python 3.12",sys.version_info[:2]==(3,12) and Path(sys.prefix).resolve()==db.ROOT/".venv")
    probe("Dependency resolution",subprocess.run([sys.executable,"-m","pip","check"],capture_output=True).returncode==0)
    for exe in ("java", "javac"):
        probe(exe + " 17+ on PATH", java_ready(exe))
    if os.getenv("JAVA_HOME"):
        java_bin = Path(os.environ["JAVA_HOME"]) / "bin"
        probe("JAVA_HOME JDK 17+", all(java_ready(java_bin / (exe + ".exe"))
                                     for exe in ("java", "javac")))
    for tool,path in (("Maven",db.MAVEN),("Allure",db.ALLURE)):
        probe(tool, bool(shutil.which(str(path))))
    for name in ("AgentLog.class","log4j-core.jar","log4j-api.jar"):
        probe(name,(db.ROOT/"data/tools/log4j"/name).is_file())
    target=db.ROOT/"backend/target"
    probe("ExtentReports",(target/"classes/Report.class").is_file() and
          any((target/"dependency").glob("extentreports-*.jar")))
    probe("ChromeDriver",len(list((db.ROOT/"data/selenium/chromedriver/win64").glob("*/chromedriver.exe")))==1)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(env=safe_env())
            probe("Playwright Chromium",browser.new_page().evaluate("1+1")==2)
            browser.close()
    except Exception as exc:
        probe("Chromium "+type(exc).__name__,False)
    external_settings()
    return int(bool(failures))


if __name__=="__main__":
    sys.exit(main())
