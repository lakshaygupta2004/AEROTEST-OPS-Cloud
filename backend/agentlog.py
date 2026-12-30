"""One local Log4j worker. Never relay agent input, output or exception text."""
import atexit
import os
import json
import re
import queue
import subprocess
import threading
from datetime import datetime, timezone

from . import db
from .automation import safe_env
from .diagnostics import sanitize

_lock = threading.RLock()
_config=None
_proc = None
_tools = db.ROOT/"data/tools/log4j"


@atexit.register
def close():
    global _proc
    if _proc:
        _proc.stdin.close()
        try:
            _proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            _proc.kill()
            _proc.wait()
        _proc.stdout.close()
        _proc = None


def emit(line, directory, size=None, seconds=False):
    global _proc, _acks, _config
    with _lock:
        try:
            size=size or os.getenv("AEROTEST_LOG_SIZE","1 MB")
            keep=max(1,min(100,int(os.getenv("AEROTEST_LOG_KEEP","10"))))
            config=(directory,size,seconds,keep)
            if not _proc or _proc.poll() is not None or config!=_config:
                _config=config
                close()
                directory.mkdir(parents=True, exist_ok=True)
                _proc = subprocess.Popen(["java","-cp",str(_tools)+os.pathsep+str(_tools/"*"),
                    "AgentLog",size,"yyyy-MM-dd-HH-mm-ss" if seconds else "yyyy-MM-dd",str(keep)],cwd=directory,env=safe_env(),text=True,stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
                _acks = queue.Queue()

                def collect(stream, answers):
                    for message in stream:
                        if message.strip()=="ok":
                            answers.put(True)
                    answers.put(False)

                threading.Thread(target=collect,args=(_proc.stdout,_acks),daemon=True).start()
            print(line,file=_proc.stdin,flush=True)
            if _acks.get(timeout=8):
                for prefix in ("combined",line.split(" ",1)[0],"error"):
                    archives=sorted(directory.glob(prefix+"-*.log.gz"),key=lambda f:f.stat().st_mtime_ns,reverse=True)
                    for archive in archives[keep:]:
                        archive.unlink()
                return True
        except (OSError,ValueError,queue.Empty):
            pass
        close()
        return False


def record(r, agent, status, ms=0, attempt=None, test=None, diagnostic=None):
    # Only fixed event codes are accepted. Never interpolate external payloads.
    if not re.fullmatch(r"[a-z0-9]{2,20}",agent):
        agent="audit"
    if not re.fullmatch(r"[A-Za-z_.-]{1,32}",status):
        status="redacted"
    level="ERROR" if status.lower() in ("failed","error","blocked","mismatch","unavailable") else "INFO"
    muted = level=="INFO" and agent!="audit" and os.getenv("AEROTEST_LOG_LEVEL")=="ERROR"
    if not attempt and r["attempts"] and (agent in ("agent05","agent06") or (agent=="agent04" and status!="started")):
        attempt=r["attempts"][-1]["id"]
    event=dict(timestamp=datetime.now(timezone.utc).isoformat(),agent=agent,run=r["run_id"],
        attempt=attempt,test=test,correlation=db.uid(),event=status,level=level,message=agent+" "+status,ms=ms)
    if diagnostic is not None:
        detail = sanitize(diagnostic)
        event.update(timestamp=detail["timestamp"], run=detail["run"], attempt=detail["attempt"],
                     agent=detail["agent"], correlation=detail["correlation"],
                     message=detail["message"], diagnostic=detail)
        agent=detail["agent"]
    line=json.dumps(event,separators=(",",":"))
    if not muted and not emit(agent+" "+line, db.AGENT_LOGS):
        r["logging_error"]="Log4j unavailable. Check Java and install_logging.py."
    entries = r.setdefault("agent_logs",[])
    entries.append(line)
    if agent == 'agent06' and status in ('completed','failed','cancelled') and r['attempts']:
        a = r['attempts'][-1]
        if a.get('pending_members') and not a.get('evidence_manifest'):
            from .report_evidence import correlated_lines, seal
            seal(r, a, db.FILES/r['run_id']/a['id'], correlated_lines(r,a))
            a['validation']['checks']['Finalized evidence'] = 'match'


def context_ids(r):
    """Preserve run-level design provenance and this execution start, never prior attempt activity."""
    events = [json.loads(line) for line in r.get('agent_logs', [])]
    events = [e for e in events if e.get('run') == r['run_id'] and not e.get('attempt')]
    starts = {e['agent']:i for i,e in enumerate(events) if e.get('agent') in ('agent01','agent02','agent03','agent04')
              and e.get('event') == 'started'}
    return [e['correlation'] for i,e in enumerate(events) if e.get('agent') in starts
            and i >= starts[e['agent']] and (e['agent']!='agent04' or i==starts['agent04'])]
