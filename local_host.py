"""Single script-managed Windows instance. Shutdown is a local file signal only."""
import json
import os
import socket
import threading
import time
from pathlib import Path


def main():
    folder = Path(__file__).resolve().parent/"data"
    folder.mkdir(exist_ok=True)
    marker = folder/"launcher.json"
    pending = folder/"launcher.starting"
    pid = os.getpid()
    request = folder/f"stop-{pid}"
    started = str(time.time_ns())
    # Acquire before app import, which performs interrupted-run recovery.
    with pending.open("x") as f:
        f.write(str(pid))
    try:
        if marker.exists():
            raise SystemExit("Already running")
        from backend import db
        from waitress import create_server
        from backend import pipeline, studio
        port = int(os.getenv("AEROTEST_PORT","5050"))
        if not 1024 <= port <= 65535:
            raise ValueError("Choose an unprivileged port")
        with socket.socket() as check:
            check.bind(("127.0.0.1",port))
        if os.getenv('AEROTEST_PERSONAL_SERVICES')=='1':
            from backend.local_mcp import start_jira
            from backend.personal_mail import start_mail
            connectors=[start_jira(),start_mail()]
        from app import app
        server = create_server(app,host="127.0.0.1",port=port,threads=12)
        worker = threading.Thread(target=server.run,daemon=True)
        worker.start()
        pending.write_text(json.dumps(dict(pid=pid,start=started,port=port)))
        pending.rename(marker)
        pending = None
        try:
            while worker.is_alive():
                time.sleep(.25)
                try:
                    if request.read_text() != started:
                        continue
                except (OSError,UnicodeError):
                    continue
                with studio.lock:
                    active = any(v.status in ("running","starting") for v in studio.sessions.values())
                if active or any(lock.locked() for lock in list(pipeline.locks.values())):
                    request.write_text("busy")
                    continue
                break
        finally:
            server.close()
            server.task_dispatcher.shutdown()
            request.unlink(missing_ok=True)
            marker.unlink(missing_ok=True)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
