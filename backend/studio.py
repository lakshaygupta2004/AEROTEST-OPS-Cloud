"""Loopback Studio. One outstanding frame per session, bounded process journals."""
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from collections import deque
from flask import Blueprint, request, session
from playwright.sync_api import sync_playwright

from . import db
from .request_fields import integer, object_fields, string_field
from .automation import safe_env
from .observer import Observer
from .target_scope import install_guard

routes=Blueprint("studio",__name__,url_prefix="/api/studio")
sessions={}
owners={}
lock=threading.RLock()


class Channel:
    def __init__(self, owner, rid, kind, folder=None):
        self.id=db.uid()
        self.owner,self.rid,self.kind=owner,rid,kind
        self.folder=folder
        self.commands=queue.Queue(12)
        self.stop=threading.Event()
        self.last=time.monotonic()
        self.status="starting"
        self.seq=0
        self.frame=None
        self.lines=deque(maxlen=300)
        self.exit=None
        self.proc=None
        self.size=[100,24]
        self.pending=None
        with lock:
            for k,v in list(sessions.items()):
                if v.status in ("closed","failed") and time.monotonic()-v.last>60:
                    sessions.pop(k)
            if len(sessions)>=64:
                ended=next((k for k,v in sessions.items() if v.status in ("closed","failed")),None)
                sessions.pop(ended,None)
            db.require(len(sessions)<64,"Session limit reached",429)
            sessions[self.id]=self

    def publish(self,frame):
        with lock:
            self.seq+=1
            self.frame=dict(frame,seq=self.seq)
            self.status="running"

    def state(self,ack):
        self.last=time.monotonic()
        with lock:
            if self.pending and ack>=self.pending["seq"]:
                self.pending=None
            if not self.pending and self.frame and self.frame["seq"]>ack:
                self.pending=self.frame
            return dict(id=self.id,run_id=self.rid,attempt=self.folder.name if self.folder else None,kind=self.kind,status=self.status,frame=self.pending,
                        lines=list(self.lines),size=self.size,exit=self.exit)

    def log(self,stream,text):
        with lock:
            if re.search(r"(?i)home:|runtime:|[a-z]:[\\/]",text):
                text="[local path omitted]"
            self.lines.append(dict(stream=stream,text=db.clean(text.rstrip())[:512],at=time.time()))

    def close(self):
        with lock:
            self.status="closed" if self.status!="failed" else self.status
            self.pending=self.frame=None
            self.last=time.monotonic()

    def active(self):
        return not self.stop.is_set() and time.monotonic()-self.last<60

    def run(self,fn,arg):
        try:
            fn(arg)
        except Exception as exc:
            self.log("stderr",type(exc).__name__)
            self.status="failed"
        finally:
            self.close()

    def browser(self,url):
        with sync_playwright() as pw:
            b=pw.chromium.launch(env=safe_env())
            try:
                ctx=b.new_context(service_workers="block",accept_downloads=False)
                install_guard(ctx,url)
                p=ctx.new_page()
                obs=Observer(p,url,self.publish)
                p.goto(url)
                while self.active():
                    for _ in range(self.commands.qsize()):
                        try:
                            obs.control(self.commands.get_nowait())
                        except Exception as exc:
                            obs.log(error=type(exc).__name__)
                    obs.frame()
                    self.stop.wait(.18)
            finally:
                b.close()

    def terminal(self,cmd):
        from .execution import kill_tree
        proc=self.proc=subprocess.Popen(cmd,env=safe_env(),cwd=db.ROOT,stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,errors="replace",bufsize=1)
        self.status="running"
        def pump(stream):
            with getattr(proc,stream) as pipe:
                for line in pipe:
                    self.log(stream,line)
        threads=[threading.Thread(target=pump,args=(k,),daemon=True) for k in ("stdout","stderr")]
        try:
            for worker in threads:
                worker.start()
            while proc.poll() is None and self.active():
                self.stop.wait(.1)
        finally:
            kill_tree(proc)
            proc.stdin.close()
            self.exit=proc.wait()
            for worker in threads:
                worker.join(timeout=2)


def owner():
    return session.setdefault("studio_id",db.uid())


def find(sid):
    item=sessions.get(sid)
    db.require(item and item.owner==owner(),"Unknown Studio session",404)
    return item


@routes.get("/<sid>")
def poll(sid):
    return find(sid).state(max(0,integer(request.args.get("ack",0))))


@routes.get("/runs/<rid>")
def listing(rid):
    who=owner()
    with lock:
        return {"sessions":[dict(id=v.id,kind=v.kind,status=v.status) for v in sessions.values()
                            if v.owner==who and v.rid==rid]}


@routes.post("/runs/<rid>")
def create(rid):
    r=db.read(rid)
    fields=object_fields()
    kind=string_field(fields,"kind")
    db.require(kind in ("browser","terminal"),"Invalid session type")
    who=owner()
    if kind=="browser":
        db.require(r["inputs"]["confirmed"],"Confirm target first",409)
        arg=db.target(r["inputs"]["url"])
        from .web_access import consent
        db.require(not consent(r), "Use reviewed execution for scoped browser sessions",403)
    else:
        from . import cloud
        db.require(not cloud.is_cloud(),
                   "Interactive diagnostic terminal is permanently disabled in Cloud mode", 403)
        db.require(os.getenv("AEROTEST_ALLOW_INTERACTIVE_TERMINAL","").lower()=="true",
                   "Enable AEROTEST_ALLOW_INTERACTIVE_TERMINAL locally",403)
        commands={"python --version":[sys.executable,"-I","--version"],
                  "java -version":["java","-version"],
                  "javac -version":["javac","-version"],
                  "mvn --version":[db.MAVEN,"--version"],
                  "python diagnostics":[sys.executable,"-I","-u",str(db.ROOT/"backend/console.py")]}
        arg=commands.get(string_field(fields,"command"))
        db.require(arg,"Command outside diagnostic allowlist",403)
    with lock:
        db.require(sum(v.status in ("starting","running") and not v.folder for v in sessions.values())<6,
                   "Close another session first",429)
        item=Channel(who,rid,kind)
        item.diagnostics=kind=="terminal" and request.json.get("command")=="python diagnostics"
    threading.Thread(target=item.run,args=(getattr(item,kind),arg),daemon=True).start()
    return {"id":item.id},201


@routes.post("/<sid>/control")
def control(sid):
    item=find(sid)
    d=object_fields()
    op=string_field(d,"op")
    db.require(item.status in ("starting","running"),"Session ended",409)
    item.last=time.monotonic()
    if op=="stop" and not item.folder:
        item.stop.set()
    elif item.kind=="terminal":
        if op=="resize":
            item.size=[max(30,min(200,integer(d["cols"]))),max(8,min(80,integer(d["rows"])))]
            if item.diagnostics and item.proc and item.proc.poll() is None:
                item.proc.stdin.write(":size %d %d\n"%tuple(item.size))
                item.proc.stdin.flush()
        else:
            db.require(item.diagnostics and op=="stdin" and d.get("line") in ("help","runtime","platform","exit","packages"),
                       "Unsupported console input",403)
            db.require(item.proc and item.proc.poll() is None,"Process unavailable",409)
            item.proc.stdin.write(d["line"]+"\n")
            item.proc.stdin.flush()
    else:
        db.require(op in ("observe","interactive","new","next","close","back","forward","home",
                          "reload","key","wheel","click","resize","inspect"),"Invalid browser action")
        cmd={"op":op}
        if op in ("click","inspect"):
            cmd.update(x=integer(d["x"]),y=integer(d["y"]))
        if op=="resize":
            cmd.update(width=max(320,min(1920,integer(d["width"]))),height=max(240,min(1080,integer(d["height"]))))
        if op=="wheel":
            cmd.update(delta=max(-1000,min(1000,integer(d["delta"]))))
        if op=="key":
            db.require(re.fullmatch(r"[0-9]|Enter|Tab|Arrow(Up|Down|Left|Right)|Backspace|Escape|Space",d["key"]),
                       "Use navigation keys or synthetic digits",403)
            cmd.update(key=d["key"])
        if item.folder:
            db.require(op!="key" or item.kind=="selenium","Manual keystrokes disabled during recorded runs",403)
            with lock:
                path=item.folder/".control"
                db.require(not path.exists(),"Previous action pending",409)
                tmp=path.with_suffix(".tmp")
                tmp.write_text(json.dumps(cmd),encoding="utf8")
                tmp.replace(path)
        else:
            db.require(not item.commands.full(),"Input queue full",429)
            item.commands.put_nowait(cmd)
    return {"ok":True}
