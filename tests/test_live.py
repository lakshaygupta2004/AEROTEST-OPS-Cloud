import io
import json
import os
import tempfile
import shutil
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

from werkzeug.serving import make_server, WSGIRequestHandler
from fixture_site import fixture
from isolated_host import app
from backend import db, pipeline, execution, intelligence, automation, api, documents


def check_portable_reports(data, engine):
    """Open the actual download in isolation with only bundled assets."""
    import zipfile
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="offline report ") as tmp:
        root = Path(tmp).resolve()
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in archive.namelist():
                if not (root / name).resolve().is_relative_to(root):
                    raise AssertionError("Unexpected archive path")
            archive.extractall(root)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(env=automation.safe_env())
            try:
                for file in ("extent.html", "allure/index.html"):
                    ctx = browser.new_context(offline=True, service_workers="block")
                    page = ctx.new_page()
                    errors = []
                    page.on("pageerror", lambda e: errors.append(type(e).__name__))
                    page.on("requestfailed", lambda req: errors.append(req.resource_type))
                    page.on("request", lambda req: errors.append("external request")
                            if req.url.startswith(("http:", "https:")) else None)
                    page.goto((root / file).as_uri())
                    if file == "extent.html":
                        page.locator(".test-item").first.wait_for()
                        statuses = page.locator(".test-item").evaluate_all(
                            "rows => rows.map(row => row.getAttribute('status')).sort()")
                        if statuses != ["fail", "pass", "pass"]:
                            raise AssertionError(statuses)
                        page.locator(".test-item", has_text="Intentional").click()
                    else:
                        page.get_by_text("Suites", exact=True).first.wait_for(timeout=10000)
                        page.get_by_text("3", exact=True).first.wait_for(timeout=10000)
                        page.get_by_text("66.66%", exact=True).first.wait_for(timeout=10000)
                    if errors:
                        raise AssertionError(errors)
                    print("Offline ZIP", engine, file, "3 results, no resource or script errors")
                    ctx.close()
            finally:
                browser.close()


def schedule_notification(call, title, capture=False):
    review = call('tools/schedule', dict(operation='present', title=title, capture=capture, review=True))['notification_review']
    return call('tools/schedule', dict(operation='confirm', id=review['id'], confirmed=True))


class Quiet(WSGIRequestHandler):
    def log(self,*args):
        pass


STORY=dict(title="Quantity",description="Verify quantity",acceptance=["Reject zero","Accept one"],
           assumptions=[],scope="Quantity")
CASES=[]
BINDINGS=[]
for ident,value,expected in (("Valid","1","Accepted"),("Invalid","0","Rejected"),("Intentional","1","Wrong")):
    CASES.append(dict(id=ident,title=ident,requirement=STORY["acceptance"][int(value)],scenario="Quantity",
                      preconditions="Page ready",steps=["Enter quantity","Check"],expected=expected,
                      data=value,suite="Smoke",technique="Negative" if value=="0" else "Positive",
                      priority="P0",severity="S2"))
    BINDINGS.append(dict(id=ident,actions=[dict(selector="#quantity",operation="fill",value=value),
        dict(selector="#check",operation="click",value="-"),dict(selector="#result",operation="expect_text",value=expected)]))


class Live(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.evidence_dir=root/'verification'
        self.evidence_dir.mkdir()
        for mod in (db,pipeline,api,execution,automation):
            self.enterContext(patch.object(mod,"DB",root/"test.db",create=True))
            self.enterContext(patch.object(mod,"FILES",root/"files",create=True))
        db.initialize()
        self.c=app.test_client()
        self.headers={"X-CSRF-Token":self.c.get("/api/session").json["csrf"]}
        site=make_server("127.0.0.1",0,fixture,request_handler=Quiet)
        threading.Thread(target=site.serve_forever,daemon=True).start()
        self.addCleanup(site.server_close)
        self.addCleanup(site.shutdown)
        self.url=f"http://127.0.0.1:{site.server_port}/"
        self.enterContext(patch.dict(os.environ,AEROTEST_TARGETS=self.url,OPENAI_API_KEY="",
                                     JIRA_PROJECT="QA",AEROTEST_PRICES="{}"))
        self.r=self.call("/api/runs",dict(prompt="Test quantity for zero and one values",url=self.url,confirmed=True),201)
        self.base="/api/runs/"+self.r["run_id"]+"/"

    def call(self,path,data=None,status=200,method="POST"):
        resp=self.c.open(path if path.startswith("/") else self.base+path,method=method,headers=self.headers,json=data or {})
        self.assertEqual(resp.status_code,status,resp.get_data(as_text=True)[:300])
        return resp.json

    def run_stage(self,path,data=None,handover=False):
        self.call(path,data,202)
        if handover:
            sessions="/api/studio/runs/"+self.r["run_id"]
            for _ in range(1800):
                items=self.c.get(sessions).json["sessions"]
                if items or not pipeline.locks[self.r["run_id"]].locked():
                    break
                time.sleep(.05)
            self.assertTrue(items)
            control="/api/studio/"+items[-1]["id"]
            self.call(control+"/control",dict(op="interactive"))
            for _ in range(1800):
                frame=self.c.get(control).json["frame"]
                if frame or not pipeline.locks[self.r["run_id"]].locked():
                    break
                time.sleep(.05)
            self.assertTrue(frame and frame["interactive"] and frame["test"])
            if items[-1]["kind"]=="selenium":
                for op,args in [("key",dict(key="Escape")),("new",{}),("click",dict(x=30,y=30)),
                                ("wheel",dict(delta=30)),("reload",{}),("home",{}),("back",{}),
                                ("forward",{}),("next",{}),("next",{}),("close",{})]:
                    self.call(control+"/control",dict(op=op,**args))
                    expected=2 if op=="next" and frame["tab"]==1 else 1
                    for _ in range(120):
                        later=self.c.get(control+"?ack="+str(frame["seq"])).json["frame"]
                        if later:
                            frame=later
                            if any(e.get("action")==op for e in later["events"]) and (
                                    op!="next" or later["tab"]==expected):
                                break
                        time.sleep(.1)
                    else:
                        self.fail(f"No Selenium acknowledgement for {op}, tab {frame['tab']}, expected {expected}, status {db.read(self.r['run_id']).get('error')}")
                    self.assertTrue(frame["interactive"] and frame["format"]=="png")
                    if op=="new":self.assertEqual(frame["tabs"],2)
                    if op=="close":self.assertEqual(frame["tabs"],1)
            else:
                self.call(control+"/control",dict(op="key",key="1"),403)
            self.call(control+"/control",dict(op="observe"))
        for _ in range(1800):
            if not pipeline.locks[self.r["run_id"]].locked():
                break
            time.sleep(.1)
        self.r=self.c.get(self.base+"status").json
        self.assertNotIn(self.r["status"],("running","failed"),(self.r.get("error"),str(self.r["attempts"])[-500:]))
        return self.r

    def approve(self,key):
        if key=="documents":
            # Simulate an explicit reviewer correction for the original fixture's
            # ambiguous prose. Verify the gate fails before saving new labels.
            cases=json.loads(json.dumps(self.r[key]["body"]["cases"]))
            missing=[c for c in cases if c.get("expected_ui_text")==""]
            if missing:
                obj=self.r[key]
                self.call("approvals/documents",dict(action="approved",revision=obj["revision"],hash=obj["hash"]),409)
                approved={"Valid":"Accepted","Invalid":"Rejected","Intentional":"Wrong","Replace":"Rejected"}
                for case in missing:
                    case["expected_ui_text"]=approved[case["id"]]
                self.r=self.call("documents",dict(cases=cases),method="PATCH")
        obj=self.r[key]
        return self.call("approvals/"+key,dict(action="approved",revision=obj["revision"],hash=obj["hash"]))

    def test_security_persistence_and_stale(self):
        self.assertEqual(app.test_client().post("/api/runs",json={}).status_code,403)
        self.assertEqual(self.c.post("/api/runs",json={},headers={**self.headers,"Origin":"https://invalid.test"}).status_code,403)
        self.call("/api/runs",{"url":"http://localhost/"},403)
        self.call("/api/runs",{"prompt":"password=synthetic"},400)
        self.call("agents/agent04/run",status=409)
        self.call("story",STORY,method="PATCH")
        self.r=self.call("documents",{"cases":CASES},method="PATCH")
        self.approve("documents")
        self.call("documents",{"cases":CASES[:1]},409,method="PATCH")
        self.assertEqual(db.read(self.r["run_id"])["approvals"]["documents"]["status"],"approved")
        self.call("documents",{"cases":CASES[:2]},method="PATCH")
        self.call("agents/agent03/run",status=409)
        self.call("inputs",{"prompt":"new scope"},method="PATCH")
        self.call("agents/agent02/run",status=409)
        self.r=db.read(self.r["run_id"])
        self.r["status"]="running"
        db.save(self.r,"run.started")
        db.initialize()
        self.assertEqual(db.read(self.r["run_id"])["status"],"interrupted")

    def test_pipeline_with_fixture_model_real_browser_and_reports(self):
        with patch.object(intelligence,"ask",side_effect=[STORY,{"cases":CASES},{"tests":BINDINGS}]):
            self.run_stage("pipeline/run")
            self.assertEqual(self.r["status"],"awaiting_approval")
            self.call("resume",status=409)
            self.approve("documents")
            self.run_stage("resume")
            self.assertEqual(self.r["status"],"awaiting_approval")
        self.approve("automation")
        self.call("execution/config",dict(priority=[]),method="PUT")
        self.call("agents/agent04/run",status=400)
        self.call("execution/config",dict(timeout=1),method="PUT")
        self.run_stage("resume",handover=True)
        self.assertTrue(self.r["attempts"][0]["assisted"])
        self.assertEqual(self.r["status"],"completed")
        a=self.r["attempts"][0]
        self.assertEqual(a["metrics"]["counts"],dict(passed=2,failed=1))
        self.assertEqual(len(a["trials"]),3)
        self.assertGreater(self.r["waiting"],0)
        self.assertNotIn("waiting_since",self.r)
        self.assertEqual(a["metrics"]["design_coverage"],1)
        self.assertEqual(a["metrics"]["execution_coverage"],1)
        self.assertAlmostEqual(a["metrics"]["full_suite_pass_rate"],2/3)
        with patch.object(execution.subprocess,"run") as generate:
            with self.assertRaisesRegex(db.Problem,"immutable"):
                execution.report(self.r)
            generate.assert_not_called()
        self.assertNotIn("report_errors",a)
        self.check_dashboard()
        self.assertEqual(a["results"]["Invalid"]["status"],"passed")
        self.assertTrue(a["frames"] and a["logs"])
        import zipfile
        with self.c.get(self.base+"reports/bundle.zip?attempt="+a["id"]) as response:
            with zipfile.ZipFile(io.BytesIO(response.data)) as bundle:
                self.assertTrue(bundle.read("execution.log"))
                png=next(f for f in a["frames"] if f["frame"].endswith(".png"))
                self.assertTrue(bundle.read(png["frame"]).startswith(b"\x89PNG"))
                frame=next(f for f in a["frames"] if f.get("diagnostics"))
                self.assertTrue(bundle.read(frame["frame"]).startswith(b"\xff\xd8"))
                diagnostics=json.loads(bundle.read(frame["frame"]+".json"))
                self.assertTrue(diagnostics["events"] and diagnostics["dom"])
                path=self.base+"attempts/"+a["id"]+"/evidence/"+frame["test"]+"?diagnostics=1&frame="
                self.assertEqual(self.c.get(path+frame["frame"]).json,diagnostics)
                with self.c.get(path.replace("diagnostics=1&","")+frame["frame"]) as sample:
                    self.assertEqual(sample.mimetype,"image/jpeg")
                    self.assertEqual(sample.data,bundle.read(frame["frame"]))
                self.assertEqual(self.c.get(path+"../config.json").status_code,404)
                self.assertNotIn("config.json",bundle.namelist())
            check_portable_reports(response.data, "Playwright")
        self.assertEqual(len(self.r["defects"]),1)
        evidence=self.evidence_dir/a['id']
        shutil.copytree(execution.FILES/self.r["run_id"]/a["id"],evidence)
        print("Synthetic attempt:",evidence)
        print("Results:",a["metrics"],"exit",a["exit_code"])
        print("Report generation ms",self.r["attempts"][-1]["report_generation_ms"])
        print("Report assets:",[p.name for p in evidence.iterdir() if p.is_dir()])
        for name in ("extent","allure","log"):
            with self.c.get(self.base+"reports/"+name) as response:
                self.assertEqual(response.status_code,200)
                self.assertGreater(len(response.data),200)
                print(name,len(response.data),"bytes")
        with self.c.get(self.base+"attempts/"+a["id"]+"/evidence/Invalid") as response:
            self.assertEqual(response.data[:4],b"\x89PNG")
            (self.evidence_dir/'live-fixture.png').write_bytes(response.data)
        self.run_stage("execution/rerun",dict(scope="failed"))
        self.assertEqual(list(self.r["attempts"][1]["results"]),["Intentional"])
        self.assertIsNone(self.r["attempts"][1]["metrics"]["full_suite_pass_rate"])
        self.assertEqual(self.r["attempts"][0],a)
        self.call("automation/files/bindings.json",{"content":json.dumps({"tests":BINDINGS})},method="PATCH")
        self.call("agents/agent04/run",status=409)

    def check_dashboard(self):
        from playwright.sync_api import sync_playwright
        server=make_server("127.0.0.1",0,app,threaded=True,request_handler=Quiet)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page(viewport={"width":1440,"height":900})
            page.set_default_timeout(12000)
            page.route("**/*",lambda route:route.continue_() if route.request.url.startswith("http://127.0.0.1:") else route.abort())
            page.goto(f"http://127.0.0.1:{server.server_port}/live")
            page.wait_for_selector("#pipeline")
            page.click('[data-side-nav="agent04"]')
            page.wait_for_selector("#log:text('Intentional')")
            page.wait_for_function("document.querySelector('#integrated-browser-canvas').getContext('2d').getImageData(0,0,1,1).data[3]>0")
            page.locator("#log").scroll_into_view_if_needed()
            page.screenshot(path=self.evidence_dir/'live-replay.png')
            page.click('[data-side-nav="agent03"]')
            self.assertEqual(page.locator("#steps select").count(),9)
            page.locator("#steps select").first.select_option("#result")
            self.assertEqual(json.loads(page.locator("#code").input_value())["tests"][0]["actions"][0]["selector"],"#result")
            page.select_option("#files","test_run.py")
            self.assertTrue(page.locator("#code").evaluate("e=>e.readOnly"))
            page.click('[data-side-nav="agent05"]')
            for name in ("extent","allure"):
                page.get_by_text("Preview "+name,exact=True).click()
                frame=page.frame_locator(f'iframe[title="{name} report"]')
                frame.locator("body").filter(has_text="Intentional" if name=="extent" else "Suites").wait_for()
                page.locator(f'iframe[title="{name} report"]').scroll_into_view_if_needed()
                page.screenshot(path=self.evidence_dir/f'live-{name}.png')
                page.get_by_text("Preview "+name,exact=True).click()
            browser.close()

    def test_live_workspace(self):
        from playwright.sync_api import sync_playwright
        server=make_server("127.0.0.1",0,app,threaded=True,request_handler=Quiet)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page()
            page.set_default_timeout(6000)
            errors=[]
            page.on("pageerror",lambda err: errors.append(str(err)))
            page.goto(f"http://127.0.0.1:{server.server_port}/live")
            page.wait_for_selector("#pipeline")
            for width,height in [(1920,1080),(1440,900),(1366,768),(1024,768),(768,900)]:
                page.set_viewport_size(dict(width=width,height=height))
                for route in ("overview","agent01","agent02","agent03","agent04","agent05","agent06"):
                    page.click(f'[data-side-nav="{route}"]')
                    self.assertNotIn("DEMO-SHOP",page.locator("body").inner_text())
                    self.assertTrue(page.evaluate("document.body.scrollWidth<=innerWidth"))
                page.click("#theme")
            page.click('[data-side-nav="agent01"]')
            page.click('[data-side-nav="agent02"]')
            page.click("#case-add")
            page.get_by_text("Duplicate",exact=True).click()
            self.assertEqual(page.locator("#case-grid tbody tr").count(),2)
            page.get_by_text("Undo edit",exact=True).click()
            self.assertEqual(page.locator("#case-grid tbody tr").count(),1)
            page.fill('[aria-label="title 1"]',"Draft quantity check")
            page.select_option('[aria-label="priority 1"]',"P2")
            draft=json.loads(page.locator("#documents").input_value())["cases"][0]
            self.assertEqual((draft["title"],draft["priority"]),("Draft quantity check","P2"))
            page.click('[data-side-nav="agent01"]')
            checks=[]
            page.on("request",lambda req:checks.append(req.url) if req.url.endswith("prompt/validate") else None)
            page.fill("#prompt","Test password=synthetic")
            page.wait_for_selector("#validator:text('Sensitive')")
            page.click("#safe")
            page.wait_for_function("!document.getElementById('prompt').value.includes('synthetic')")
            page.fill("#prompt","do not validate after navigation")
            page.click('[data-side-nav="overview"]')
            page.wait_for_timeout(650)
            self.assertEqual(len(checks),2)
            for route in ("approvals","trace","tokens","history","websites","doctor","agent01"):
                page.click(f'[data-side-nav="{route}"]')
            page.click("#assistant summary")
            page.select_option("#mode","general")
            page.click("#fresh")
            self.assertNotEqual(page.locator("#thread").input_value(),"default")
            page.click("#assistant summary")
            page.fill("#prompt","Test a quantity of zero for expected rejection")
            page.click("#inputs")
            page.wait_for_selector("#notice:text('Saved')")
            page.reload()
            page.wait_for_selector("#pipeline")
            self.assertEqual(errors,[])
            self.assertFalse(page.evaluate("localStorage.length+sessionStorage.length"))
            page.set_viewport_size(dict(width=1366,height=768))
            page.screenshot(path=self.evidence_dir/'live-workspace.png')
            page.click('[data-side-nav="agent04"]')
            page.click("#ls-open")
            page.wait_for_selector("#ls-status:text('frame')",timeout=15000)
            page.click("[data-op=interactive]")
            page.wait_for_selector("#ls-status:text('Interactive')")
            sid=page.locator("#ls-list").input_value()
            self.assertTrue(sid)
            previous=int(page.locator("#ls-status").inner_text().split()[-1])
            page.route("**/studio/"+sid+"?ack=*",lambda route: route.abort(),times=1)
            page.wait_for_selector("#ls-status:text('Reconnecting')")
            page.wait_for_selector("#ls-status:text('Interactive')")
            self.assertEqual(page.locator("#ls-list").input_value(),sid)
            self.assertGreater(int(page.locator("#ls-status").inner_text().split()[-1]),previous)
            page.locator("#ls-tree button").first.click()
            page.click("#ls-size")
            page.wait_for_selector("#ls-status:text('390')")
            page.click("#ls-size")
            page.wait_for_selector("#ls-status:text('1280')")
            for action in ("home","reload","back","forward","new","next","next","close","observe","interactive"):
                with page.expect_response("**/control") as response:
                    page.click("[data-op="+action+"]")
                self.assertTrue(response.value.ok)
            page.wait_for_selector("#ls-status:text('Interactive')")
            page.check("#ls-pick")
            page.locator("#live-studio canvas").click(position={"x":120,"y":120})
            page.wait_for_selector("#ls-tools:text('box')")
            page.locator("#live-studio").screenshot(path=self.evidence_dir/'studio.png')
            page.click('[data-side-nav="agent01"]')
            page.click('[data-side-nav="agent04"]')
            page.wait_for_selector("#ls-status:text('Interactive')")
            page.click("#ls-stop")
            page.wait_for_selector("#ls-status:text('closed')")
            with patch.dict(os.environ,AEROTEST_ALLOW_INTERACTIVE_TERMINAL="true"):
                page.click("#ls-start")
                page.wait_for_selector("#ls-log span:text('diagnostics')")
                page.fill("#ls-line","runtime")
                page.press("#ls-line","Enter")
                page.wait_for_selector("#ls-log span:text('3.12')")
                page.locator("#live-studio").screenshot(path=self.evidence_dir/'console.png')
                page.fill("#ls-line","help")
                page.press("#ls-line","Enter")
                page.wait_for_selector("#ls-log span:text('Available commands')")
                page.click("#ls-resize")
                page.wait_for_selector("#ls-log span:text('Console resized')")
                page.fill("#ls-search","runtime")
                page.press("#ls-line","ArrowUp")
                self.assertEqual(page.locator("#ls-line").input_value(),"help")
                with page.expect_download():
                    page.click("#ls-export")
                page.fill("#ls-line","exit")
                page.press("#ls-line","Enter")
                page.wait_for_selector("#ls-status:text('exit 0')")
            self.assertEqual(errors,[])
            browser.close()

    def test_spreadsheets(self):
        for fmt in ("xlsx","xls","csv","json"):
            buf=io.BytesIO(documents.export({"cases":CASES},fmt))
            buf.filename="test."+fmt
            self.assertEqual(documents.parse(buf)["cases"],CASES)

    def test_cancel_stream_and_events(self):
        import sys
        stop=threading.Event()
        process=execution.stream([sys.executable,"-u","-c","import time; print('running'); time.sleep(60)"],
                                 db.FILES,stop,10)
        self.assertEqual(next(process),"running")
        stop.set()
        with self.assertRaisesRegex(db.Problem,"Cancelled"):
            next(process)
        with self.c.get(self.base+"events",buffered=False) as response:
            self.assertIn(b"run.created",next(response.response))

    def repair_fixture(self):
        cases=json.loads(json.dumps(CASES))
        plan=json.loads(json.dumps({'tests':BINDINGS}))
        cases[0]['id']=plan['tests'][0]['id']='TC001'
        for test in plan['tests']:
            test['actions'][-1]['selector']='#alternate'
        self.call('story',STORY,method='PATCH')
        self.r=self.call('documents',{'cases':cases},method='PATCH')
        self.r=self.approve('documents')
        dom=[dict(selector=s,role=r,type=t,enabled=True) for s,r,t in (
            ('#quantity','input','text'),('#check','button','submit'),('[name="code"]','input','text'),
            ('#alternate','output','output'),('#result','output','output'))]
        db.revise(self.r,'automation',automation.project(self.r,plan,dom))
        self.r=self.approve('automation')
        self.r['attempts']=[dict(id='synthetic',hash=self.r['automation']['hash'],cases=cases,
            bindings={t['id']:t['actions'] for t in plan['tests']},
            results={k:dict(status='failed',step=3,retry=0,diagnostic=dict(step=3,operation='expect_text',
                locator='#alternate',match_count=0)) for k in ('TC001','Intentional')})]
        db.save(self.r,'execution.completed')
        self.enterContext(patch.object(automation,'inspect',return_value=dom))
        return plan, dom

    def repair_response(self, before, after, status=200):
        def structured(run,agent,task,data,schema):
            self.assertEqual(agent,'repair')
            self.assertIn('abstain',task)
            self.assertEqual(data,dict(failed_step=dict(test='TC001',step=3,selector='#alternate',operation='expect_text',
                expected='Accepted',role='output',type='output'), candidate_selectors=['#result'],match_count=0))
            return schema.model_validate(dict(selector=before,replacement=after,diagnosis='Synthetic example')).model_dump()
        with patch.object(intelligence,'ask',side_effect=structured) as ask:
            response=self.call('repairs/propose',status=status)
            ask.assert_called_once()
            return response

    def test_repair_requires_new_approval(self):
        plan,_=self.repair_fixture()
        pending=self.repair_response('#alternate','#result')
        self.assertEqual(pending['automation'],self.r['automation'])
        item=pending['repairs'][0]
        self.assertEqual((item['status'],item['hash']),('pending',self.r['automation']['hash']))
        # Two recorded locator failures share the target. The third case has
        # the same selector but no failure evidence, so it must stay untouched.
        self.assertEqual(item['diff'],[
            dict(test=ident,step=3,operation='expect_text',before='#alternate',after='#result')
            for ident in ('TC001','Intentional')])
        for index in (0,2):
            plan['tests'][index]['actions'][2]['selector']='#result'
        self.assertEqual(item['plan']['tests'][2]['actions'][2]['value'],'Wrong')
        self.assertEqual(item['plan']['tests'][1]['actions'][2]['selector'],'#alternate')
        self.assertEqual(item['plan'],plan)
        self.assertEqual(pending['approvals']['automation']['status'],'approved')
        changed=self.call('repairs/'+item['id'],dict(decision='accepted'))
        self.assertEqual(changed['approvals']['automation']['status'],'outdated')
        self.assertNotEqual(changed['automation']['hash'],item['hash'])
        self.assertEqual(changed['automation']['revision'],2)
        self.assertEqual(changed['attempts'],pending['attempts'])
        self.call('agents/agent04/run',status=409)

    def test_repair_rejects_incompatible_and_abstention(self):
        _,dom=self.repair_fixture()
        dom.extend([dict(dom[-1],selector='#disabled',enabled=False),dict(dom[-1],selector='#duplicate'),
                    dict(dom[-1],selector='#duplicate'),dict(dom[-1],selector='#wrongtype',type='text')])
        for old,new,status,message in [('#alternate','#quantity',400,'Incompatible locator'),('#check','#result',400,'Incompatible locator'),
                ('#alternate','#alternate',400,'Incompatible locator'),(None,None,422,'Repair abstained')]:
            with self.subTest(old=old,new=new):
                self.assertIn(message,str(self.repair_response(old,new,status)))
                current=db.read(self.r['run_id'])
                for field in ('automation','approvals','attempts','repairs'):
                    self.assertEqual(current[field],self.r[field])
        with self.assertRaises(ValueError):
            intelligence.Repair.model_validate(dict(selector='#alternate',replacement=None,diagnosis='Partial'))

    def test_repair_missing_step_or_candidate(self):
        _,dom=self.repair_fixture()
        with patch.object(intelligence,'ask') as ask:
            for result in self.r['attempts'][0]['results'].values():
                result.pop('step')
            db.save(self.r,'execution.completed')
            self.call('repairs/propose',status=422)
            self.r['attempts'][0]['results']['TC001']['step']=3
            dom.pop()
            db.save(self.r,'execution.completed')
            self.call('repairs/propose',status=422)
            ask.assert_not_called()
        self.assertEqual(db.read(self.r['run_id'])['repairs'],[])

    def test_repair_stale_pending_cannot_apply(self):
        plan,dom=self.repair_fixture()
        current=self.repair_response('#alternate','#result')
        item=current['repairs'][0]
        db.revise(current,'automation',automation.project(current,plan,dom))
        self.assertNotEqual(current['automation']['hash'],item['hash'])
        self.assertIn('Stale proposal',str(self.call('repairs/'+item['id'],dict(decision='accepted'),409)))
        self.assertEqual(db.read(self.r['run_id'])['automation'],current['automation'])

    def test_independent_process_recovery(self):
        import sys, subprocess
        self.r.update(status="running",attempts=[dict(status="running")],usage=[dict(total=41)])
        self.r["agents"]["agent04"]["status"]="running"
        db.save(self.r,"run.started")
        env={**automation.safe_env(),"AEROTEST_SQLITE_PATH":str(db.DB),"AEROTEST_ARTIFACTS_DIR":str(db.FILES)}
        subprocess.run([sys.executable,"-c","from backend import db; db.initialize()"],env=env,check=True,timeout=25)
        state=self.c.get(self.base+"status").json
        self.assertEqual(state["status"],"interrupted")
        self.assertEqual(state["agents"]["agent04"]["status"],"interrupted")
        self.assertEqual(state["attempts"][0]["status"],"interrupted")
        self.assertEqual(self.c.get(self.base+"tokens").json["total"],41)

    def test_migration_and_reconfirmation(self):
        with db.connection() as conn:
            conn.execute("DROP INDEX profile_kind")
            conn.execute("PRAGMA user_version=1")
        db.initialize()
        with db.connection() as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0],2)
            self.assertTrue(conn.execute("PRAGMA index_list(profiles)").fetchall())
        with patch.dict(os.environ,AEROTEST_TARGETS=self.url+"other"):
            changed=self.call("inputs",dict(url=self.url+"other"),method="PATCH")
            self.assertFalse(changed["inputs"]["confirmed"])

    def test_confirmed_jira_with_fixture(self):
        from jira_fixtures import seed
        seed(self, ident='x')
        path="defects/jira-submit"
        data=dict(defect_ids=["x"],human_confirmed=True)
        with patch.object(intelligence,"jira",side_effect=[{"issues":[]},{"key":"QA-123"}]) as jira:
            self.call(path,dict(defect_ids=["x"]),400)
            jira.assert_not_called()
            self.call(path,data,409)
            preview=self.call('defects/jira-preview',dict(defect_ids=['x']))
            data['revision']=preview['revision']
            result=self.call(path,data)
            self.assertEqual(jira.call_args.args[1],preview['findings'][0]['payload'])
            self.assertEqual(result["defects"][0]["issue"],"QA-123")
            self.call(path,data,409)
            self.assertEqual(jira.call_count,2)

    def test_fixture_tokens_and_context(self):
        model=MagicMock()
        model.model="fixture-model"
        model.usage.prompt_tokens=21
        model.usage.completion_tokens=7
        model.usage.total_tokens=28
        model.choices[0].message.content=json.dumps({"content":"fixture answer"})
        self.call("story",STORY,method="PATCH")
        with patch.object(intelligence,"client") as client:
            create=client.return_value.chat.completions.create
            create.return_value=model
            reply=self.call("/api/helpdesk/chat",dict(run_id=self.r["run_id"],context_chips=["story"],message="What is the story?"))
            self.assertEqual(reply["tokens_used"],28)
            self.assertIn("Reject zero",str(create.call_args.kwargs["messages"]))
            self.assertEqual(self.c.get(self.base+"tokens").json["total"],28)
            self.call("chat",{"message":"password=synthetic"},400)
            create.assert_called_once()

    def test_java_real(self):
        self.call("inputs",dict(engine="java"),method="PATCH")
        with patch.object(intelligence,"ask",side_effect=[STORY,{"cases":CASES},{"tests":BINDINGS}]):
            self.run_stage("pipeline/run")
            self.approve("documents")
            self.run_stage("resume")
        self.approve("automation")
        self.run_stage("resume",handover=True)
        a=self.r["attempts"][0]
        self.assertTrue(a["assisted"])
        self.assertGreater(len([f for f in a["frames"] if f.get("diagnostics")]),3)
        self.assertEqual(a["metrics"]["counts"],dict(passed=2,failed=1))
        evidence=self.evidence_dir/a['id']
        shutil.copytree(execution.FILES/self.r["run_id"]/a["id"],evidence)
        self.assertTrue(a["frames"])
        self.assertTrue(self.r["defects"])
        self.assertTrue(all((evidence/e["frame"]).read_bytes().startswith(b"\x89PNG") for e in a["frames"]))
        for report in ("extent","allure"):
            with self.c.get(self.base+"reports/"+report+"?attempt="+a["id"]) as response:
                self.assertEqual(response.status_code,200)
        with self.c.get(self.base+"reports/bundle.zip?attempt="+a["id"]) as response:
            check_portable_reports(response.data, "Selenium")
        print("Java synthetic attempt:",evidence)
