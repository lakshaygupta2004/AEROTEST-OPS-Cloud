import copy
import json
import os
import sqlite3
import threading
import unittest
from unittest.mock import patch, MagicMock

from playwright.sync_api import sync_playwright
import test_live as f
from backend import agentlog, db, integrations, intelligence, validation


class Features(unittest.TestCase):
    setUp=f.Live.setUp
    call=f.Live.call
    run_stage=f.Live.run_stage
    approve=f.Live.approve

    def test_dataset_through_browser_and_reports(self):
        with patch.object(intelligence,"ask",side_effect=[f.STORY,{"cases":f.CASES}]):
            self.run_stage("pipeline/run")
        self.approve("documents")
        self.call("tools/dataset/create",dict(name="Boundary",start=0,count=1,expected="Rejected"))
        item=self.c.get("/api/datasets").json["datasets"][0]
        args=dict(id=item["id"],case="Invalid",hash=self.r["documents"]["hash"])
        self.r=self.call("tools/dataset/apply",args)
        self.call("tools/dataset/apply",args,409)
        self.assertEqual(self.r["approvals"]["documents"]["status"],"outdated")
        self.call("agents/agent03/run",status=409)
        self.call("tools/dataset/delete",dict(id=item["id"]))
        self.approve("documents")
        identifier=self.r["documents"]["body"]["cases"][-1]["id"]
        plan=copy.deepcopy(f.BINDINGS)
        plan.append(dict(plan[0],id=identifier,actions=copy.deepcopy(plan[0]["actions"])))
        with patch.object(intelligence,"ask",return_value=dict(tests=plan)):
            self.run_stage("resume")
        self.approve("automation")
        with patch.dict(os.environ, AEROTEST_ANDROID_PACKAGE='fixture.app', AEROTEST_APPIUM_SESSION='fixture',
                        AEROTEST_APPIUM='http://127.0.0.1:4723'), patch.object(integrations,"mobile",return_value=True):
            f.schedule_notification(self.call, 'Synthetic')
            self.run_stage("resume")
        a=self.r["attempts"][-1]
        self.assertEqual(a["validation"]["checks"]["Dataset "+identifier],"mismatch")
        self.assertIn("Dataset "+identifier,a["validation"]["reasons"])
        self.assertTrue(a["notification"]["passed"])
        self.assertEqual(a["results"][identifier]["status"],"passed")
        self.assertEqual(a["results"]["Valid"]["status"],"passed")
        for k in ["Metrics","ExtentReports results","Allure results","Execution log","extent integrity","allure integrity"]:
            self.assertEqual(a["validation"]["checks"][k],"match",k)
        folder=db.FILES/self.r["run_id"]/a["id"]
        combined=(folder/"agents.log").read_text()
        for n in range(1,7):
            self.assertIn(f"agent0{n} ",combined)
        (folder/"extent.html").write_text("modified")
        checked=self.call("tools/verify",dict(attempt=a["id"]))
        self.assertEqual(checked["attempts"][-1]["validation"]["checks"]["extent integrity"],"mismatch")

    def test_local_collaboration_and_library(self):
        data=dict(title="Missing evidence",note="Review",owner="QA",priority="P1",status="Open")
        t=self.call("tools/ticket",data)["tickets"][0]
        data.update(id=t["id"],status="Resolved",version=1)
        self.assertEqual(len(self.call("tools/ticket",data)["tickets"][0]["history"]),2)
        self.call("tools/ticket",data,409)
        self.call("tools/dataset/create",dict(name="Bad",rows=[dict(value="x@example.com",expected="ok")]),400)
        self.call("tools/dataset/create",dict(name="Bad",start=1,count=31,expected="ok"),400)

    def test_mcp_preview_and_replay(self):
        args=dict(kind="Update")
        args["id"]=self.call("tools/preview",dict(args,action="mail"))["mail_preview"]["id"]
        self.call("tools/mail",args,409)
        args["confirmed"]=True
        def reply(url,**options):
            response=MagicMock(status_code=200,headers={})
            msg=options["json"]
            result={"protocolVersion":"2025-06-18", "tools":[{"name":"send_mail", "inputSchema":{"type":"object"}}],
                    "structuredContent":{"sent":True}}
            response.__enter__.return_value=response
            response.json.return_value=dict(id=msg.get("id"),result=result)
            return response
        with patch.dict(os.environ,OUTLOOK_MCP_URL="https://example.invalid/mcp",OUTLOOK_REPORT_TO="qa@example.invalid"), \
                patch.object(integrations.requests,"post",side_effect=reply) as post:
            self.call("tools/mail",args,409)
            post.assert_not_called()
            self.call("tools/probe")
            args["id"]=self.call("tools/preview",dict(kind="Update",action="mail"))["mail_preview"]["id"]
            result=self.call("tools/mail",args)
            self.assertEqual(result["mail_history"][0]["status"],"sent")
            self.assertNotIn("qa@example.invalid",json.dumps(result))
            self.call("tools/mail",args,409)
            self.assertEqual(post.call_count,6)

    def test_device(self):
        def response(value):
            obj=MagicMock(status_code=200)
            obj.json.return_value={"value":value}
            return obj
        events={"statusBarNotifications":[dict(packageName="qa.app",notification={"title":"Synthetic"},isRemoved=False)]}
        with patch.dict(os.environ,AEROTEST_ANDROID_PACKAGE="qa.app",AEROTEST_APPIUM_SESSION="test"), \
                patch.object(integrations.requests,"request",side_effect=map(response,[events,None,
                    [{"element-6066-11e4-a52e-4f735466cecf":"node"}],None,"qa.app",None,["android.permission.POST_NOTIFICATIONS"]])):
            for op in ["tap","grant"]:
                result=self.call("tools/mobile",dict(operation=op,title="Synthetic",confirmed=True))
                self.assertTrue(result["mobile_checks"][-1]["passed"])
                self.assertNotIn("Synthetic",json.dumps(result["mobile_checks"]))

    def test_database_and_jira(self):
        path=db.FILES/"outcomes.db"
        with sqlite3.connect(path) as conn:
            conn.execute("CREATE TABLE outcomes(attempt,test,status)")
            conn.execute("INSERT INTO outcomes VALUES('a','Valid','passed')")
        conn.close()
        a=dict(id="a",results={"Valid":{"status":"passed"}})
        with patch.dict(os.environ,AEROTEST_VALIDATION_DB=str(path),AEROTEST_JIRA_CATEGORY="new"), \
                patch.object(intelligence,"jira",return_value={"fields":{"status":{"statusCategory":{"key":"done"}}}}):
            validation.verify_report(dict(defects=[dict(attempt="a",issue="QA-12")]),a,db.FILES)
        self.assertEqual(a["validation"]["checks"]["Jira QA-12"],"mismatch")
        self.assertEqual(a["validation"]["checks"]["SQLite"],"match")

    def test_rolling(self):
        agentlog.close()
        self.addCleanup(agentlog.close)
        for i in range(25):
            self.assertTrue(agentlog.emit("agent01 "+"A"*110,db.FILES,"1 KB"))
        for name in ("agent01","combined"):
            self.assertTrue(list(db.FILES.glob(name+"-*.log.gz")))

    def test_explorer(self):
        db.revise(self.r,"story",f.STORY)
        db.revise(self.r,"documents",dict(cases=f.CASES))
        self.r["defects"]=[dict(id="def1",attempt="a",test="Invalid",title="First",category="Review",priority="P0"),
                           dict(id="def2",attempt="a",test="Valid",title="Second",category="Review",priority="P1")]
        self.r["attempts"]=[dict(id="a",cases=f.CASES,results={"Invalid":{"status":"failed"},"Valid":{"status":"passed"}},
                                 status="completed",metrics={},reports={"log":"execution.log"})]
        db.save(self.r,"fixture")
        server=f.make_server("127.0.0.1",0,f.app,threaded=True,request_handler=f.Quiet)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page()
            page.set_default_timeout(6000)
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{server.server_port}/live")
            page.click('[data-side-nav="explorer"]')
            page.select_option('[name="Type"]',"Negative")
            self.assertEqual(page.locator(".record-list button").count(),1)
            self.assertIn("Rejected",page.inner_text("#explorer article"))
            page.click('[data-kind="Defects"]')
            page.click('.record-list button:nth-child(2)')
            self.assertIn("Second",page.inner_text("#explorer article"))
            for kind in ("Results","Reports"):
                page.click(f'[data-kind="{kind}"]')
                page.select_option('[name="Outcome"]',"failed")
                self.assertEqual(page.locator(".record-list button").count(),1)
                page.fill('[name="search"]',"unknown")
                self.assertEqual(page.locator(".record-list button").count(),0)
            for route in ("support","connections","datasets"):
                page.click(f'[data-side-nav="{route}"]')
            page.fill("#dataset-name","Quantity")
            page.fill("#expected-value","Accepted")
            page.click("#tool-generate")
            page.wait_for_selector("#data-preview pre")
            self.assertFalse(errors)
            browser.close()

