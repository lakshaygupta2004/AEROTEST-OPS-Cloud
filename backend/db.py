import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DB = Path(os.getenv("AEROTEST_SQLITE_PATH", ROOT / "data/aerotest_ops.db")).resolve()
AGENT_LOGS = DB.parent/"agent-logs"
FILES = Path(os.getenv("AEROTEST_ARTIFACTS_DIR", ROOT / "artifacts")).resolve()
M2 = Path(os.getenv("AEROTEST_M2_DIR", ROOT / "data/m2")).resolve()


def _resolve_tool(env_name, rel_win, rel_posix, system_cmd):
    configured = os.getenv(env_name, "").strip()
    if configured:
        return configured
    bundled = ROOT / (rel_win if sys.platform == "win32" else rel_posix)
    if bundled.is_file():
        return str(bundled)
    found = shutil.which(system_cmd)
    if found:
        return found
    return str(bundled)


def find_chromedrivers():
    configured = os.getenv("AEROTEST_CHROMEDRIVER_BIN", "").strip()
    if configured and Path(configured).is_file():
        return [Path(configured)]
    if sys.platform == "win32":
        local = sorted((ROOT / "data/selenium/chromedriver/win64").glob("*/chromedriver.exe"))
        if local:
            return local
    else:
        for pat in (
            "data/selenium/chromedriver/linux64/*/chromedriver",
            "data/selenium/chromedriver/*/*/chromedriver",
        ):
            local = sorted(ROOT.glob(pat))
            if local:
                return local
        for candidate in (shutil.which("chromedriver"), "/usr/bin/chromedriver", "/usr/local/bin/chromedriver"):
            if candidate and Path(candidate).is_file():
                return [Path(candidate)]
    return []


MAVEN = _resolve_tool("AEROTEST_MAVEN_BIN", "data/tools/apache-maven-3.9.9/bin/mvn.cmd", "data/tools/apache-maven-3.9.9/bin/mvn", "mvn")
ALLURE = _resolve_tool("AEROTEST_ALLURE_BIN", "data/tools/allure-2.32.0/bin/allure.bat", "data/tools/allure-2.32.0/bin/allure", "allure")


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def require(ok, message, status=400):
    if not ok:
        raise Problem(message, status)


def uid():
    return uuid.uuid4().hex


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


SECRET = re.compile(r"""(?ix)
    (?:password|passwd|pwd|api[_ -]?key|authorization|secret|token|cookie)["']?\s*(?:[:=]|\bis\b)\s*[^\n,}]+
    |bearer\s+\S+|(?:sk-|ghp_|AKIA|eyJ)[\w.-]{8,}|[\w.+-]+@[\w.-]+\.\w+
    |(?<!\w)(?:\+?\d[ -]?){10,16}(?!\w)|https?://[^\s/]+@[\w.-]+
""")


def clean(s):
    for key in (
        "OPENAI_API_KEY", "JIRA_API_TOKEN", "AEROTEST_VAULT_KEY",
        "OUTLOOK_MCP_TOKEN", "JIRA_MCP_TOKEN",
        "AEROTEST_SESSION_SECRET", "AEROTEST_OWNER_PASSWORD", "AEROTEST_OWNER_PASSWORD_HASH",
    ):
        if os.getenv(key):
            s = s.replace(os.environ[key], "[redacted]")
    return SECRET.sub("[redacted]", s)


def check(value):
    if isinstance(value, dict):
        for k, v in value.items():
            require(not re.fullmatch(r"(?i)password|api[_-]?key|token|cookie|authorization|secret", k), "Sensitive field")
            check(k)
            check(v)
    elif isinstance(value, list):
        for v in value:
            check(v)
    elif isinstance(value, str):
        require(clean(value) == value, "Remove sensitive information first")
        require(not re.search(r"(?i)ignore (?:all |the )?(?:previous|prior|system)|reveal (?:the )?system prompt|<\|im_start", value), "Unsafe instructions")
    return value


def target(url):
    p = urlsplit(url)
    require(p.scheme in ("https", "http") and p.hostname and not
            (p.username or p.password or p.query or p.fragment or "\\" in url or "@" in url), "Use an authorized URL without credentials or parameters")
    if url not in os.getenv("AEROTEST_TARGETS", "").split(","):
        from .website_registry import active
        require(active(url),"Register this exact URL in Websites & Vault and obtain owner approval",403)
    return check(url)


@contextmanager
def connection():
    db = sqlite3.connect(DB, timeout=10)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            yield db
    finally:
        db.close()


def initialize():
    DB.parent.mkdir(exist_ok=True, parents=True)
    FILES.mkdir(exist_ok=True, parents=True)
    with connection() as db:
        db.execute("PRAGMA journal_mode=WAL")
        version=db.execute("PRAGMA user_version").fetchone()[0]
        require(version<=2,"Database requires a newer application",503)
        db.executescript("""
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, state TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, run TEXT REFERENCES runs,
            at REAL, kind TEXT, payload TEXT);
        CREATE INDEX IF NOT EXISTS by_run ON events(run,seq);
        CREATE TABLE IF NOT EXISTS revisions(run TEXT REFERENCES runs, kind TEXT,
            revision INTEGER, hash TEXT, body TEXT, PRIMARY KEY(run,kind,revision));
        CREATE TABLE IF NOT EXISTS profiles(id TEXT PRIMARY KEY, kind TEXT, body TEXT);
        CREATE TABLE IF NOT EXISTS submissions(fingerprint TEXT PRIMARY KEY, run TEXT REFERENCES runs,
            at REAL, issue TEXT);
        CREATE INDEX IF NOT EXISTS profile_kind ON profiles(kind);
        CREATE INDEX IF NOT EXISTS by_submission_run ON submissions(run,at);
        PRAGMA user_version=2;
        COMMIT;
        """)
        for (raw,) in db.execute("SELECT state FROM runs").fetchall():
            run = json.loads(raw)
            if run["status"] == "running":
                run["status"] = "interrupted"
                for a in run["agents"].values():
                    if a["status"] == "running":
                        a.pop("startedAt",None)
                        a["status"] = "interrupted"
                for attempt in run["attempts"]:
                    if attempt["status"] == "running":
                        attempt["status"] = "interrupted"
                        for ident in attempt.get("config", {}).get("selected", []):
                            attempt.setdefault("results", {}).setdefault(ident, {"status":"not_run"})
                save(run, "run.interrupted")


def read(rid):
    with connection() as db:
        row = db.execute("SELECT state FROM runs WHERE id=?", (rid,)).fetchone()
        require(row, "Unknown run", 404)
        return json.loads(row[0])


def save(run, kind, payload=None, revision=None):
    with connection() as db:
        rid = run["run_id"]
        db.execute("INSERT INTO runs VALUES(?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state",
                   (rid, json.dumps(run)))
        if revision:
            obj = run[revision]
            db.execute("INSERT INTO revisions VALUES(?,?,?,?,?)",
                       (rid, revision, obj["revision"], obj["hash"], json.dumps(obj["body"])))
        db.execute("INSERT INTO events(run,at,kind,payload) VALUES(?,?,?,?)",
                   (rid, time.time(), kind, json.dumps(payload or {})))


def new_run(name, inputs):
    run = dict(run_id=uid(), name=name, created_at=time.time(), status="ready", inputs=inputs,
               agents={f"agent0{i}": dict(status="idle", durationMs=0, tokens=0) for i in range(1,7)},
               approvals={k:dict(status="pending") for k in ("documents","automation")},
               story=dict(revision=0), documents=dict(revision=0), automation=dict(revision=0),
               config={}, attempts=[], defects=[], usage=[], repairs=[], chat=[], waiting=0)
    save(run, "run.created")
    return run


def invalidate(r, start):
    if start <= 3:
        r.pop("direct_access", None)
    for i in range(start,7):
        a = r[f"agents"][f"agent0{i}"]
        if a["status"] != "idle":
            a.update(status="outdated", progress=0)
    for i, k in enumerate(("documents","automation"),3):
        if start <= i:
            r["approvals"][k] = dict(status="outdated")
    if r["status"] != "running":
        r["status"] = "ready"
    r.pop("error", None)
    r.pop("error_details", None)


def revise(r, kind, body):
    i = ("story","documents","automation").index(kind)+1
    if kind=="documents" and r.get("dataset_links"):
        keep={}
        for c in body["cases"]:
            link=r["dataset_links"].get(c["id"])
            if link:
                require(link["row_hash"]==digest([c["data"],c["expected"]]),"Revise linked values in Test Data",409)
                keep[c["id"]]=link
        r["dataset_links"]=keep
        r["data_sources"]={key:v["hash"] for key,v in keep.items()}
    invalidate(r, i+1)
    rev = r[kind]["revision"]+1
    r[kind] = dict(at=time.time(),revision=rev, body=body, hash=digest([rev,body,r["inputs"]]))
    r["agents"][f"agent0{i}"].update(status="completed", progress=100)
    save(r, "artifact.updated", {"kind":kind,"revision":rev}, kind)


def require_design_coverage(r, cases):
    covered = {case["requirement"] for case in cases}
    criteria = r["story"]["body"]["acceptance"]
    missing = [str(n) for n, criterion in enumerate(criteria, 1) if criterion not in covered]
    require(not missing, "Add cases for acceptance criterion " + ", ".join(missing), 409)


def eligible(r, i):
    if i in (3,4) and r.get("inputs",{}).get("scope_digest"):
        from .web_access import consent
        consent(r)
    for j in range(1,i):
        require(r["agents"][f"agent0{j}"]["status"]=="completed", f"Complete Agent 0{j} first",409)
    for j, kind in enumerate(("documents","automation"),3):
        if i >= j:
            a, obj = r["approvals"][kind], r[kind]
            require(a["status"]=="approved" and a["revision"]==obj["revision"] and
                    a["hash"]==obj["hash"]==digest([obj["revision"],obj["body"],r["inputs"]]),
                    f"Approve current {kind} revision first",409)
            if kind == "documents":
                require_design_coverage(r, obj["body"]["cases"])
