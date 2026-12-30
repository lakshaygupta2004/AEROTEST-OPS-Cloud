import os
import time
import unittest
from unittest.mock import patch
import test_live as fixtures
from backend import studio


class Studio(unittest.TestCase):
    setUp=fixtures.Live.setUp
    call=fixtures.Live.call

    def start(self,kind="browser",command=None,status=201):
        self.path="/api/studio/runs/"+self.r["run_id"]
        result=self.call(self.path,dict(kind=kind,command=command),status)
        if status==201:
            self.url_session="/api/studio/"+result["id"]
            self.addCleanup(studio.sessions[result["id"]].stop.set)
            self.ack=0

    def control(self,op,status=200,**fields):
        self.call(self.url_session+"/control",dict(op=op,**fields),status)

    def wait(self,predicate):
        end=time.monotonic()+15
        while time.monotonic()<end:
            s=self.c.get(self.url_session+"?ack="+str(self.ack)).json
            if predicate(s):
                return s
            if s["frame"]:
                self.ack=s["frame"]["seq"]
            time.sleep(.08)
        self.fail(str({k:v for k,v in s.items() if k!="frame"})[:450])

    def frame(self,check=lambda f:True):
        f=self.wait(lambda s:s["frame"] and check(s["frame"]))["frame"]
        self.ack=f["seq"]
        return f

    def test_browser_ack_control_isolation_and_cleanup(self):
        self.start()
        first=self.frame()
        self.assertTrue(first["jpeg"].startswith("/9j"))
        response=next(x for x in first["events"] if x.get("status")==200)
        self.assertTrue(any(x.get("request") and x["id"]==response["id"] for x in first["events"]))
        self.assertTrue(any(x.get("status")==200 for x in first["events"]))
        self.assertTrue(any("durationMs" in x for x in first["events"]))
        self.assertTrue(any(x["ariaLabelPresent"] for x in first["dom"]))
        time.sleep(.65)
        self.assertEqual(first,self.c.get(self.url_session).json["frame"])
        self.assertGreater(self.frame()["seq"],first["seq"])
        started=time.perf_counter()
        for _ in range(5):
            self.frame()
        print("Studio acknowledged frames per second (5 frames)",round(5/(time.perf_counter()-started),2))
        other=fixtures.app.test_client()
        other.get("/api/session")
        self.assertEqual(other.get(self.url_session).status_code,404)
        self.assertEqual(self.c.get(self.path).json["sessions"][0]["id"],self.url_session.split("/")[-1])
        self.control("inspect",x=135,y=135)
        pick=self.frame(lambda f:f["element"])["element"]
        self.assertEqual((pick["cssMatches"],pick["xpathMatches"]),(1,1))
        self.assertTrue(pick["css"] and pick["xpath"] and pick["box"])
        self.control("click",x=120,y=140)
        self.frame(lambda f:any(e.get("blocked") for e in f["events"]))
        self.control("interactive")
        self.frame(lambda f:f["interactive"])
        self.control("key",key="Tab")
        self.control("key",key="1")
        self.control("key",key="Tab")
        self.control("key",key="Enter")
        self.control("key",403,key="F12")
        self.control("wheel",delta=30)
        self.control("new")
        self.frame(lambda f:f["tab"]==2)
        self.control("resize",width=640,height=480)
        self.frame(lambda f:f["viewport"]["width"]==640)
        self.control("close")
        self.frame(lambda f:f["tabs"]==1)
        self.control("observe")
        self.frame(lambda f:not f["interactive"])
        self.control("stop")
        self.wait(lambda s:s["status"]=="closed")

    def test_console_process_io_and_cancellation(self):
        with patch.dict(os.environ,AEROTEST_ALLOW_INTERACTIVE_TERMINAL="false"):
            self.start("terminal","python diagnostics",403)
        with patch.dict(os.environ,AEROTEST_ALLOW_INTERACTIVE_TERMINAL="true"):
            self.start("terminal","python -c",403)
            self.start("terminal","python diagnostics")
            self.wait(lambda s:s["lines"])
            self.control("stdin",403,line="runtime;exit")
            self.control("resize",cols=75,rows=15)
            for line in ("help","runtime","exit"):
                self.control("stdin",line=line)
            s=self.wait(lambda s:s["status"]=="closed")
            self.assertEqual(s["exit"],0)
            self.assertIn("Console resized 75 x 15",str(s["lines"]))
            self.assertEqual(s["size"],[75,15])
            self.assertEqual({l["stream"] for l in s["lines"]},{"stdout","stderr"})
            self.assertIn("3.12",str(s["lines"]))
            self.start("terminal","python diagnostics")
            self.wait(lambda s:s["lines"])
            self.control("stop")
            self.assertNotEqual(self.wait(lambda s:s["status"]=="closed")["exit"],0)
            for cmd in ("java -version","javac -version","python --version"):
                self.start("terminal",cmd)
                result=self.wait(lambda s:s["status"]=="closed")
                self.assertEqual(result["exit"],0)
                self.assertTrue(result["lines"])
            self.start("terminal","mvn --version")
            m=self.wait(lambda s:s["status"]=="closed")
            self.assertEqual(m["exit"],0)
            self.assertIn("Maven",str(m["lines"]))
