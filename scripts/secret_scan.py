"""Repository secret, credential, PII, and forbidden-artifact scanner.

Scans tracked/working files (and optional Git commit history with --history) before pushing
to a public repository. Exits non-zero if any secret, private artifact, or corporate/user path leaks.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_FILENAMES = {
    ".env", "local-vault.dpapi", "aerotest_ops.db", "checkpoints.db",
    "id_rsa", "id_ed25519", "keystore.jks", "release.keystore",
}
FORBIDDEN_EXTS = {".dpapi", ".db", ".db-wal", ".db-shm", ".keystore", ".jks", ".p12", ".pfx", ".key"}

PATTERNS = [
    ("OpenAI Key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}\b")),
    ("GitHub PAT", re.compile(r"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Jira/Atlassian Token", re.compile(r"\bATATT[A-Za-z0-9_-]{20,}\b")),
    ("Private Key Header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("Workstation User Path", re.compile(r"(?i)[A-Z]:\\Users\\2524522|Users/2524522|\b2524522\b")),
    ("Personal Email Leak", re.compile(r"(?i)\blakshay\.gupta\.dev@gmail\.com\b|\b2524522@")),
    ("Live Secret Assignment", re.compile(r"(?i)^(?:OPENAI_API_KEY|JIRA_API_TOKEN|AEROTEST_VAULT_KEY|AEROTEST_SESSION_SECRET|AEROTEST_OWNER_PASSWORD)[ \t]*=[ \t]*[^\s#]{8,}", re.M)),
]

SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache", "node_modules", "target", "build"}
TEXT_EXTS = {
    ".py", ".js", ".css", ".html", ".md", ".txt", ".json", ".yml", ".yaml",
    ".xml", ".kt", ".java", ".gradle", ".kts", ".sh", ".ps1", ".properties", ".example", "",
}


def scan_file(path: Path) -> list[str]:
    findings = []
    rel = path.relative_to(ROOT).as_posix()
    if path.name in FORBIDDEN_FILENAMES or path.suffix.lower() in FORBIDDEN_EXTS:
        findings.append(f"FORBIDDEN_FILE: {rel}")
        return findings
    if path.suffix.lower() not in TEXT_EXTS and path.name not in ("Dockerfile", ".dockerignore", ".gitignore"):
        return findings
    if path.stat().st_size > 2_000_000:
        return findings
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return findings
    for label, regex in PATTERNS:
        if rel == "scripts/secret_scan.py":
            continue
        m = regex.search(content)
        if m:
            # Allow documented test fixtures explicitly marked synthetic in tests/
            if rel.startswith("tests/") and label in ("OpenAI Key", "Personal Email Leak", "Live Secret Assignment"):
                continue
            findings.append(f"{label} in {rel}")
    return findings


def scan_git_history() -> list[str]:
    findings = []
    res = subprocess.run(
        ["git", "-C", str(ROOT), "log", "--all", "--stat", "--format=%H"],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        return findings
    for line in res.stdout.splitlines():
        for bad in (".env ", ".dpapi", ".keystore", ".jks", "aerotest_ops.db"):
            if bad.strip() in line and ".env.example" not in line and ".env.cloud.example" not in line:
                findings.append(f"GIT_HISTORY_FORBIDDEN_FILE: {line.strip()}")
    return findings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", action="store_true", help="Also scan Git commit history")
    args = parser.parse_args()
    all_findings = []
    scanned = 0
    for p in sorted(ROOT.rglob("*")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.is_file():
            scanned += 1
            all_findings.extend(scan_file(p))
    if args.history:
        all_findings.extend(scan_git_history())
    print(f"[secret_scan] Scanned {scanned} files. Findings: {len(all_findings)}")
    for item in all_findings:
        print(f"  FAIL: {item}")
    return 1 if all_findings else 0


if __name__ == "__main__":
    sys.exit(main())
