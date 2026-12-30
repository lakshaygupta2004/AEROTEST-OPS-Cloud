import copy
import gzip
import io
import json
import os
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

from playwright.sync_api import sync_playwright
import test_live as f
from backend import agentlog, db, integrations, intelligence, records, validation


class Enterprise(unittest.TestCase):
    setUp=f.Live.setUp
    call=f.Live.call
    run_stage=f.Live.run_stage
    approve=f.Live.approve

    def test_java_dataset(self):
        self.call("inputs",dict(engine="java"),method="PATCH")
        with patch.object(intelligence,"ask",side_effect=[f.STORY,{"cases":f.CASES}]):
            self.run_stage("pipeline/run")
        self.approve("documents")
        args=dict(name="Zero",mode="seeded",type="Boundary",environment="QA",count=1,start=0,seed=9,expected="Rejected")
        self.call("tools/dataset/create",args)
        self.call("tools/dataset/create",args,409)
        item=self.c.get("/api/datasets").json["datasets"][0]
        apply=dict(id=item["id"],case="Invalid",hash=self.r["documents"]["hash"])
        self.call("tools/dataset/apply",apply,409)
        self.call("tools/dataset/approve",dict(id=item["id"],hash=item["hash"],confirmed=True))
        self.r=self.call("tools/dataset/apply",apply)
        self.assertEqual(self.r["approvals"]["documents"]["status"],"outdated")
        self.approve("documents")
        test=self.r["documents"]["body"]["cases"][-1]["id"]
        plan=copy.deepcopy(f.BINDINGS)
        plan.append(dict(copy.deepcopy(plan[0]),id=test))
        with patch.object(intelligence,"ask",return_value=dict(tests=plan)):
            self.run_stage("resume")
        self.assertIn("DataProvider",str(self.r["automation"]["body"]["files"]))
        self.approve("automation")
        with patch.dict(os.environ, AEROTEST_ANDROID_PACKAGE='fixture.app', AEROTEST_APPIUM_SESSION='fixture',
                        AEROTEST_APPIUM='http://127.0.0.1:4723'), patch.object(integrations,"mobile",return_value=False):
            f.schedule_notification(self.call, 'Sample')
            self.run_stage("resume")
        a=self.r["attempts"][-1]
        self.assertTrue(any(d["test"]==a["notification"]["test"] for d in self.r["defects"]))
        self.assertEqual(a["validation"]["checks"]["ExtentReports results"],"match")
        self.assertEqual(a["results"][test]["status"],"passed")
        self.assertEqual(a["datasets"][test]["hash"],item["hash"])
        self.call("tools/dataset/create",dict(args,parent=item["id"],start=1,expected="Accepted"))
        successor=self.c.get("/api/datasets").json["datasets"][0]
        self.assertEqual(successor["version"],2)
        self.assertEqual(self.c.get("/api/datasets/usage").json["usage"][0]["version"],1)
        print("DataProvider",test,a["id"],a["metrics"]["counts"],a["validation"]["status"],a["validation"]["discrepancies"][:4])
        self.assertEqual(a["validation"]["checks"]["Allure results"],"match")
        for kind in records.KINDS:
            self.call("/api/records",dict(kind=kind))
        self.assertEqual(self.call("/api/records",dict(kind="Results",attempt=a["id"],id=test))["rows"][0]["detail"]["dataset"]["version"],1)

    def test_roundtrip(self):
        self.call("tools/dataset/create",dict(name="Boundary",rows=[dict(value="-1",expected="Rejected")],environment="QA"))
        key=self.c.get("/api/datasets").json["datasets"][0]["id"]
        for ext in ("csv","xls","xlsx","json"):
            response=self.c.get("/api/datasets/"+key+"/"+ext)
            self.assertEqual(response.status_code,200)
            data=self.c.post("/api/datasets/parse",headers=self.headers,data={"file":(io.BytesIO(response.data),"rows."+ext)})
            self.assertEqual(data.json["rows"][0]["value"],"-1")
        self.assertEqual(self.c.post("/api/records",json={}).status_code,403)
        self.call("/api/records",dict(search="token=unsafe"),400)
        self.call("/api/presets",dict(kind="search",name="QA",filters={"Priority":"P0"}))
        self.assertEqual(self.c.get("/api/presets").json["presets"][0]["filters"]["Priority"],"P0")

    def test_roll_clock_and_size(self):
        agentlog.close()
        self.addCleanup(agentlog.close)
        folder=db.FILES/"rolling"
        with patch.dict(os.environ,AEROTEST_LOG_KEEP="10"):
            for i in range(36):
                self.assertTrue(agentlog.emit("agent01 "+str(i)+" "+"a"*110,folder,"1 KB",True))
                if i==15:
                    time.sleep(1.15)
        agentlog.close()
        for name in ("combined","agent01"):
            archives=list(folder.glob(name+"-*.log.gz"))
            lines=(folder/(name+".log")).read_text().splitlines()
            for p in archives:
                with gzip.open(p,"rt") as file:
                    lines.extend(file.read().splitlines())
            self.assertEqual(sorted(int(x.split()[1]) for x in lines),list(range(36)))
            self.assertGreaterEqual(len({p.name.rsplit("-",1)[0] for p in archives}),2)
            print(name,len(lines),[p.name for p in archives])
        agentlog.record(self.r,"audit","password=unsafe")
        self.assertNotIn("unsafe",self.r["agent_logs"][-1])

    def test_evidence_window_and_android_view(self):
        import base64
        args=dict(operation="evidence",confirmed=True)
        with patch.dict(os.environ,AEROTEST_ANDROID_PACKAGE="qa.app",AEROTEST_APPIUM_SESSION="fixture",
                        AEROTEST_ANDROID_EVIDENCE_ID="receipt"),patch.object(integrations.requests,"request") as request:
            self.call("tools/mobile",args,400)
            request.assert_not_called()
            response=request.return_value
            response.status_code=200
            png=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M/wHwAF/gL+X8jZxAAAAABJRU5ErkJggg==")
            values=[{"statusBarNotifications":[dict(packageName="qa.app",notification=dict(title="Sample"))]},
                    "qa.app",[{"element-6066-11e4-a52e-4f735466cecf":"view"}],base64.b64encode(png).decode()]
            response.json.side_effect=[dict(value=value) for value in values]
            self.r = f.schedule_notification(self.call, 'Sample', capture=True)
            a=dict(id="attempt",frames=[],ended=time.time()-2*86400)
            folder=db.FILES/self.r["run_id"]/a["id"]
            folder.mkdir(parents=True,exist_ok=True)
            integrations.check_after_run(self.r,a)
            self.assertTrue(a["notification"]["passed"])
            self.assertTrue(request.call_args.args[1].endswith("/element/view/screenshot"))
            self.r["attempts"]=[a]
            db.save(self.r,"fixture")
            url=self.base+"attempts/attempt/evidence/ANDROID_attempt"
            with patch.dict(os.environ,AEROTEST_EVIDENCE_DAYS="3"):
                with self.c.get(url) as file:
                    self.assertEqual(file.data,png)
            with patch.dict(os.environ,AEROTEST_EVIDENCE_DAYS="1"):
                self.assertEqual(self.c.get(url).status_code,410)
                self.assertEqual(self.c.get(self.base+"reports/bundle.zip").status_code,410)

    def test_log_order_and_retention(self):
        agentlog.close()
        self.addCleanup(agentlog.close)
        root=db.FILES/"retention"
        with patch.object(db,"AGENT_LOGS",root),patch.dict(os.environ,AEROTEST_LOG_SIZE="1 KB",AEROTEST_LOG_KEEP="2",AEROTEST_LOG_LEVEL="INFO"):
            for i in range(40):
                agentlog.record(self.r,"agent0"+str(i%6+1),"failed" if i%5==0 else "done",i)
            db.save(self.r,"fixture")
            agentlog.close()
            self.assertEqual(len(list(root.glob("combined-*.log.gz"))),2)
            rows=list(map(json.loads,self.c.get(self.base+"logs/combined").data.splitlines()))
            self.assertEqual([e["ms"] for e in rows if e["agent"].startswith("agent0")],list(range(40)))
            self.assertEqual(len(self.c.get(self.base+"logs/error").data.splitlines()),8)
            self.assertEqual(self.c.get("/api/logs/archives.zip").status_code,200)
            print("Log4j2 retention: two combined archives, 40 ordered agent events, eight errors")

    def test_junit(self):
        a=dict(id="a",results={"Valid":{"status":"passed"}})
        (db.FILES/"a.xml").write_text('<testsuite><testcase name="Valid"><failure/></testcase></testsuite>')
        with patch.dict(os.environ,AEROTEST_JUNIT_DIR=str(db.FILES)):
            validation.verify_report(dict(defects=[]),a,db.FILES)
        self.assertEqual(a["validation"]["status"],"Mismatch")
        self.assertEqual(a["validation"]["discrepancies"][0]["test"],"Valid")


    def test_search_and_metric(self):
        db.revise(self.r,"story",f.STORY)
        db.revise(self.r,"documents",dict(cases=f.CASES))
        self.r["defects"]=[dict(id="def1",attempt="a",test="Invalid",title="Rejection",category="Review",priority="P0")]
        self.r["attempts"]=[dict(id="a",started=time.time(),cases=f.CASES,frames=[],config={"browser":"chromium"},
            results={"Invalid":{"status":"failed"},"Valid":{"status":"passed"}},status="completed",
            metrics={"counts":{"passed":1,"failed":1}})]
        db.save(self.r,"fixture")
        args=dict(kind="Results",Outcome="failed",Priority="P0",Severity="S2",Type="Negative",Suite="Smoke",
                  Browser="chromium",Engine="python",Website=self.url,attempt="a",run=self.r["run_id"],until=time.time())
        row=self.call("/api/records",args)["rows"][0]
        self.assertEqual(row["id"],"Invalid")
        self.assertEqual(row["detail"]["defects"][0]["id"],"def1")
        self.assertFalse(self.call("/api/records",dict(args,Outcome="passed"))["rows"])
        self.assertEqual(self.call("/api/records",dict(kind="Results",limit=1,page=2,sort="id",order="asc"))["rows"][0]["id"],"Valid")
        self.assertEqual(self.call("/api/records",dict(kind="Defects",Status="Review"))["rows"][0]["detail"]["case"]["expected"],"Rejected")
        server=f.make_server("127.0.0.1",0,f.app,threaded=True,request_handler=f.Quiet)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page(viewport=dict(width=1440,height=960))
            page.set_default_timeout(7000)
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{server.server_port}/live")
            page.wait_for_selector("#run-title:not(:empty)")
            page.click('[data-side-nav="agent05"]')
            page.click('a[href*="Outcome=failed"]')
            page.wait_for_selector("#find-detail h3")
            self.assertEqual(page.locator("#find-rows button").count(),1)
            self.assertIn("Rejected",page.inner_text("#find-detail"))
            page.screenshot(path="verification/enterprise-search.png")
            page.click("#find-rows button")
            page.wait_for_url("**/*id=Invalid*")
            page.go_back()
            page.wait_for_selector("#find-detail h3")
            self.assertEqual(page.input_value("#find-Outcome"),"failed")
            page.click('[data-side-nav="datasets"]')
            page.fill("#dataset-name","Quantity")
            page.fill("#expected-value","Accepted")
            page.click("#tool-generate")
            page.wait_for_selector(".data-row")
            page.screenshot(path="verification/enterprise-data.png")
            self.assertFalse(errors)
            browser.close()

    def test_outlook_attachment_review_controls(self):
        now = time.time()
        self.r.update(outlook_capabilities=dict(at=now, scope="fixture", mail=True, draft=True),
                      mail_preview=dict(action="mail", revision="fixture", kind="Report", id="fixture", subject="Report", body="Synthetic results",
                                        sendAt="", target="fixture", recipient="q***@example.invalid", at=now,
                                        attachment=dict(kind="extent", attempt="b"*32, name="extent-fixture.zip",
                                                        size=42, sha256="c"*64)))
        db.save(self.r, "fixture")
        server=f.make_server("127.0.0.1",0,f.app,threaded=True,request_handler=f.Quiet)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        origin=f"http://127.0.0.1:{server.server_port}"
        with patch.object(integrations.requests, "post") as mcp, sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page(service_workers="block")
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
            page.goto(origin + "/live")
            page.click('[data-side-nav="connections"]')
            page.get_by_text("Legacy gateway controls (separate configuration)",exact=True).click()
            send=page.locator("#tool-send")
            self.assertTrue(send.is_disabled())
            self.assertIn("c"*64, page.locator("body").inner_text())
            self.assertIn("attempt=" + "b"*32, page.get_by_text("Inspect this attempt’s native report").get_attribute("href"))
            page.check("#mail-reviewed")
            self.assertTrue(send.is_enabled())
            page.once("dialog", lambda dialog: dialog.dismiss())
            send.click()
            page.select_option("#mail-attachment", "validation")
            self.assertTrue(send.is_disabled())
            self.assertTrue(page.locator("#mail-reviewed").is_disabled())
            mcp.assert_not_called()
            browser.close()

    def test_outlook_draft(self):
        def reply(url,**opts):
            obj=MagicMock(status_code=200,headers={})
            obj.__enter__.return_value=obj
            msg=opts["json"]
            result={"protocolVersion":"2025-06-18","tools":[dict(name=name,inputSchema=dict(type="object"))
                    for name in ("create_draft","send_mail","schedule_mail")],"structuredContent":{"drafted":True,"scheduled":True}}
            obj.json.return_value=dict(id=msg.get("id"),result=result)
            return obj
        with patch.dict(os.environ,OUTLOOK_MCP_URL="https://example.invalid/mcp",OUTLOOK_REPORT_TO="qa@example.invalid"),patch.object(integrations.requests,"post",side_effect=reply) as post:
            self.assertTrue(self.call("tools/probe")["outlook_capabilities"]["draft"])
            args=dict(kind="Summary")
            for status in [200,409]:
                preview=self.call("tools/preview",dict(args,action="draft"))["mail_preview"]
                result=self.call("tools/draft",dict(args,id=preview["id"],confirmed=True),status)
                if status==200:
                    self.assertEqual(result["mail_history"][0]["status"],"drafted")
            self.assertEqual(post.call_args.kwargs["json"]["params"]["name"],"create_draft")
            self.assertEqual(post.call_count,6)
            preview=self.call("tools/preview",dict(args,action="queue",sendAt="2099-01-01T09:00:00Z"))["mail_preview"]
            self.call("tools/mail",dict(args,id=preview["id"],confirmed=True),409)
            result=self.call("tools/queue",dict(args,id=preview["id"],confirmed=True))
            self.assertEqual(result["mail_history"][-1]["status"],"scheduled")

    def test_notification_assertions(self):
        with patch.dict(os.environ,AEROTEST_ANDROID_PACKAGE="qa.app",AEROTEST_APPIUM_SESSION="fixture"),patch.object(integrations.requests,"request") as request:
            args=dict(operation="unique",title="Sample",content="Received")
            self.call("tools/mobile",args,409)
            request.assert_not_called()
            obj=request.return_value
            obj.status_code=200
            for n in [1,2]:
                obj.json.return_value={"value":{"statusBarNotifications":[dict(packageName="qa.app",notification=dict(title="Sample",text="Received"))]*n}}
                self.assertEqual(self.call("tools/mobile",dict(args,confirmed=True))["mobile_checks"][-1]["passed"],n==1)
            obj.json.return_value={"value":[]}
            self.assertTrue(self.call("tools/mobile",dict(operation="denied",confirmed=True))["mobile_checks"][-1]["passed"])
