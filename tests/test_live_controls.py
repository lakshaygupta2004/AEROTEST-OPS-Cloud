"""Exercise Live controls with isolated upstream providers and a real local runner."""
import json
import os
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

import test_live as f
from backend import db, intelligence as ai


class LiveControls(unittest.TestCase):
    setUp=f.Live.setUp
    call=f.Live.call

    def test_live_secondary_controls(self):
        self.enterContext(patch.dict(os.environ,AEROTEST_ALLOW_INTERACTIVE_TERMINAL="true"))
        server=make_server("127.0.0.1",0,f.app,threaded=True,request_handler=f.Quiet)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            p=browser.new_page()
            p.on("dialog",lambda dialog:dialog.accept())
            p.goto(f"http://127.0.0.1:{server.server_port}/live")
            p.wait_for_selector("#pipeline")
            def nav(name):
                p.click('[data-side-nav="'+name+'"]')
            nav("agent01")
            p.select_option("#engine","java")
            p.select_option("#source","upload")
            p.fill("#url",self.url+"changed")
            self.assertFalse(p.is_checked("#confirm-url"))
            p.fill("#url",self.url)
            p.check("#confirm-url")
            p.click("#assistant summary")
            p.click("#fresh")
            p.select_option("#thread","default")
            self.assertEqual(p.input_value("#thread"),"default")
            p.click("#assistant summary")
            nav("agent02")
            p.click("#case-add")
            p.get_by_text("Remove",exact=True).click()
            self.assertEqual(json.loads(p.input_value("#documents"))["cases"],[])
            p.get_by_text("JSON source",exact=True).click()
            p.fill("#documents",json.dumps({"cases":f.CASES}))
            p.locator("#documents").press("Tab")
            p.wait_for_selector('[aria-label="id 3"]')
            nav("agent04")
            p.select_option("#ls-command","python --version")
            p.click("#ls-start")
            p.wait_for_selector("#ls-status:text('exit 0')")
            p.select_option("#ls-list",index=0)
            p.wait_for_selector("#ls-log span:text('Python')")
            p.click("#ls-open")
            p.wait_for_selector("#ls-status:text('frame')")
            p.click("[data-op=interactive]")
            p.wait_for_selector("#ls-status:text('Interactive')")
            surface=p.locator("#live-studio canvas")
            for event in ("click","keydown","wheel"):
                with p.expect_response("**/control") as ack:
                    if event=="click":
                        surface.click()
                    elif event=="keydown":
                        surface.press("1")
                    else:
                        surface.hover()
                        p.mouse.wheel(0,100)
                self.assertTrue(ack.value.ok)
            p.click("#ls-stop")
            p.wait_for_selector("#ls-status:text('closed')")
            browser.close()

    def test_live_controls(self):
        # A stale locator is repairable. A wrong expected string alone is not.
        cases=json.loads(json.dumps(f.CASES))
        bindings=json.loads(json.dumps(f.BINDINGS))
        cases[-1]["expected"]="Accepted"
        bindings[-1]["actions"][-1].update(selector="#alternate",value="Accepted")
        release=threading.Event()
        release.set()
        def answer(run,agent,task,data,*args,**kwargs):
            if agent=="agent01":
                release.wait(10)
            if agent=="repair":
                return dict(selector="#alternate",replacement="#result",diagnosis="Fixture locator update")
            if agent=="copilot":
                run["usage"].append(dict(total=5,model="fixture",agent=agent,retry=0))
                return dict(content="Fixture diagnosis")
            return {"agent01":f.STORY,"agent02":{"cases":cases},"agent03":{"tests":bindings}}[agent]

        def jira(path,*args,**kwargs):
            if path=="myself":
                return {}
            if path=="search/jql":
                if "fields" in kwargs["params"]:
                    from jira_fixtures import matched
                    return dict(issues=[matched(db.read(self.r['run_id']), 'QA-2')])
                return {"issues":[]}
            self.assertEqual(path,"issue")
            raise db.Problem("Unconfirmed creation",503)

        self.enterContext(patch.dict(os.environ,AEROTEST_VAULT_KEY=Fernet.generate_key().decode(),
                                      AEROTEST_ALLOW_INTERACTIVE_TERMINAL="true", JIRA_BASE_URL="https://jira.invalid"))
        self.enterContext(patch.object(ai,"ask",side_effect=answer))
        self.enterContext(patch.object(ai,"jira",side_effect=jira))
        self.enterContext(patch.object(ai,"jira_pages",side_effect=[
            [dict(key="QA-1",fields=dict(updated="revision-one"))]]))
        server=make_server("127.0.0.1",0,f.app,threaded=True,request_handler=f.Quiet)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            p=browser.new_page(permissions=["clipboard-read","clipboard-write"])
            p.set_default_timeout(30000)
            errors=[]
            p.on("pageerror",lambda e:errors.append(str(e)))
            p.on("dialog",lambda d:d.accept("Second run") if d.type=="prompt" else d.accept())
            p.add_init_script("""window.actions=new Set();
            for(const kind of ['click','change','input'])document.addEventListener(kind,event=>{
              const e=event.target.closest('button,input,select,textarea,a,summary,canvas');
              if(e) actions.add(e.id||e.dataset.sideNav||e.dataset.op||e.getAttribute('aria-label')||e.tagName);
            },true)""")
            p.goto(f"http://127.0.0.1:{server.server_port}/live")
            p.wait_for_selector("#pipeline")
            def nav(name):
                p.click('[data-side-nav="'+name+'"]')
            def post(sel,suffix):
                with p.expect_response(lambda res:res.url.endswith("/"+suffix) and res.request.method!="GET") as response:
                    p.click(sel)
                self.assertTrue(response.value.ok,(sel,response.value.status))
                p.wait_for_timeout(160)
            def status(value):
                p.wait_for_function("""expected=>['failed',expected].some(state=>
                    document.querySelector('#run-title').textContent.endsWith(' '+state))""",arg=value,timeout=240000)
                self.assertTrue(p.inner_text("#run-title").endswith(" "+value),p.inner_text("#notice"))
            def download(selector):
                with p.expect_download() as saved:
                    p.click(selector)
                self.assertGreater(saved.value.path().stat().st_size,0)
            for i in range(1,7):
                p.click("#open-agent0"+str(i))
                p.wait_for_selector("#run")
                nav("overview")
            p.click("#present")
            p.wait_for_function("!!document.fullscreenElement")
            p.click("#present")
            p.wait_for_function("!document.fullscreenElement")
            nav("connections")
            with patch.dict(os.environ, AEROTEST_ANDROID_PACKAGE='fixture.app', AEROTEST_APPIUM_SESSION='fixture-session',
                            AEROTEST_APPIUM='http://127.0.0.1:4723'), patch('backend.integrations.mobile') as mobile, \
                    patch('backend.integrations.devices') as devices:
                p.fill('#notification', 'Fixture notification')
                post('#tool-schedule', 'tools/schedule')
                review = db.read(self.r['run_id'])['notification_review']
                p.wait_for_selector('#tool-confirm-schedule')
                for fingerprint in (review['endpoint'], review['scope']['device'], review['scope']['app']):
                    self.assertIn(fingerprint, p.inner_text('body'))
                post('#tool-confirm-schedule', 'tools/schedule')
                self.assertEqual(db.read(self.r['run_id'])['next_notification']['scope'], review['scope'])
                post('#tool-unschedule', 'tools/schedule')
                self.assertNotIn('next_notification', db.read(self.r['run_id']))
                mobile.assert_not_called()
                devices.assert_not_called()
            nav("doctor")
            p.click("#probe")
            p.wait_for_selector("#checks pre")
            nav("websites")
            if not p.locator("#site").is_visible():
                p.click("#advanced-scope-settings summary")
            p.fill("#site","Local")
            p.fill("#url",self.url)
            post("#add-site","websites")
            p.click("#profiles button:text('Edit')")
            p.fill("#site","Revised")
            site=p.locator("#profile").input_value()
            post("#add-site",site)
            p.wait_for_selector("#profiles:has-text('Revised')")
            p.fill("#credential","Fixture")
            p.fill("#secret","dummy")
            post("#vault","credentials")
            p.click("#vault-list button:text('Delete')")
            p.wait_for_selector("#vault-list button",state="detached")
            post("#profiles button:text('Delete')",site)
            nav("agent01")
            post("#jira-test","jira/test")
            p.click("#jira")
            p.wait_for_function("document.querySelector('#projects').value==='QA'")
            p.fill("#query","QA-1")
            p.click("#find")
            p.wait_for_selector('#issues option[value="QA-1"]',state='attached')
            self.assertEqual(p.input_value('#issues'),'')
            p.select_option('#issues','QA-1')
            p.set_input_files("#source-file",dict(name="scope.txt",mimeType="text/plain",buffer=b"Verify quantity"))
            post("#upload","story/import")
            p.select_option("#source","prompt")
            p.fill("#prompt","Verify zero is rejected and one is accepted")
            post("#inputs","inputs")
            nav("overview")
            for command in ("pause","cancel"):
                release.clear()
                try:
                    post("#pipeline","pipeline/run")
                    post("#"+command,command)
                finally:
                    release.set()
                status("paused" if command=="pause" else "cancelled")
                if command=="pause":
                    nav("agent01")
                    post("#inputs","inputs")
                    nav("overview")
            nav("agent01")
            post("#run","agent01/run")
            status("ready")
            post("#save-story","story")
            nav("overview")
            post("#pipeline","pipeline/run")
            status("awaiting_approval")
            p.click("#review-documents")
            for fmt in ("json","csv","xls","xlsx"):
                download('a[href$="format='+fmt+'"]')
            p.fill('[aria-label="title 1"]',"Edited")
            p.locator('[aria-label="id 1"]').evaluate("""e=>{
                const data=new DataTransfer();data.setData('text/plain','Valid\\tPasted');
                e.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,cancelable:true}));
            }""")
            self.assertEqual(p.input_value('[aria-label="title 1"]'),"Pasted")
            p.fill('[placeholder="Filter test cases"]',"Pasted")
            self.assertEqual(p.locator("#case-grid tbody tr:visible").count(),1)
            p.fill('[placeholder="Filter test cases"]',"")
            post("#save-doc","documents")
            p.click("#versions")
            p.wait_for_selector("#history pre")
            p.set_input_files("#cases",dict(name="cases.json",mimeType="application/json",buffer=json.dumps({"cases":cases}).encode()))
            post("#import","documents/import")
            post("#reject-documents","approvals/documents")
            post("#approve-documents","approvals/documents")
            nav("overview")
            post("#pipeline","pipeline/run")
            status("awaiting_approval")
            p.click("#review-automation")
            download('a[href$="download.zip"]')
            p.select_option("#files","test_run.py")
            self.assertTrue(p.locator("#code").evaluate("e=>e.readOnly"))
            p.select_option("#files","bindings.json")
            p.locator("#steps select").first.select_option("#quantity")
            p.click("#copy")
            post("#validate","automation/validate")
            post("#save-code","bindings.json")
            post("#reject-automation","approvals/automation")
            post("#approve-automation","approvals/automation")
            # The isolated page drops the previously observed alternate output.
            home=f.fixture.view_functions["home"]
            self.enterContext(patch.dict(f.fixture.view_functions,home=lambda:home().replace('<output id="alternate"></output>','')))
            nav("agent04")
            p.select_option("#browser","chromium")
            p.select_option("#preset","tablet")
            p.select_option("#shots","steps")
            p.uncheck("#headless")
            p.check("#headless")
            p.fill("#timeout","1")
            p.fill("#retry","1")
            for key,value in dict(priority="P0",severity="S2",suite="Smoke",technique="Positive,Negative").items():
                p.fill("#"+key,value)
            post("#configure","execution/config")
            nav("overview")
            post("#resume","resume")
            status("completed")
            nav("agent05")
            for item in ("allure","extent","bundle.zip","log"):
                download('a[href*="reports/'+item+'?"]')
            nav("agent04")
            p.click("#full")
            p.wait_for_function("!!document.fullscreenElement")
            p.evaluate("document.exitFullscreen()")
            p.select_option("#speed","4")
            p.click("#play")
            p.wait_for_timeout(450)
            p.click("#play")
            p.locator("#scrub").press("Home")
            p.fill("#search-log","Intentional")
            p.click("#copy-log")
            p.click("#ls-start")
            p.wait_for_selector("#ls-log span",state="attached")
            p.fill("#ls-line","help")
            p.click("#ls-send")
            p.wait_for_function("document.querySelector('#ls-errors').options.length>1")
            p.select_option("#ls-errors",index=1)
            p.click("#ls-ai")
            p.wait_for_selector("#ls-answer:text('Fixture diagnosis')")
            p.click("#ls-stop")
            p.wait_for_selector("#ls-status:text('closed')")
            nav("tokens")
            p.wait_for_selector("text=Attempt comparison")
            self.assertEqual(len(db.read(self.r["run_id"])["attempts"][0]["trials"]),4)
            nav("agent06")
            p.select_option('[id^="category-"]',"Product defect")
            p.fill('[id^="notes-"]',"Reproduced")
            p.click('[id^="triage-"]')
            p.wait_for_selector("#notice:text('Saved')")
            with p.expect_response('**/defects/jira-preview') as review:
                p.click('[id^="submit-"]')
            self.assertTrue(review.value.ok, review.value.text()[:300])
            p.wait_for_selector('dialog:has-text("https://jira.invalid")')
            with p.expect_response("**/defects/jira-submit") as failed:
                p.click('#confirm-jira-write')
            self.assertEqual(failed.value.status,503)
            post('[id^="resolve-"]',"defects/reconcile")
            p.wait_for_selector("text=QA-2")
            p.click("#assistant summary")
            p.uncheck('[data-chip="usage"]')
            p.fill("#question","Explain the result")
            post("#ask","helpdesk/chat")
            p.wait_for_selector("#assistant[open] #export-chat")
            with p.expect_download():
                p.click("#export-chat")
            p.click("#assistant summary")
            p.click("#new")
            dialog=p.get_by_role("dialog",name="New run")
            dialog.get_by_label("Run name",exact=True).fill("Second run")
            with p.expect_response(lambda res: res.url.endswith("/api/runs") and res.request.method=="POST") as created:
                dialog.get_by_role("button",name="Create run").click()
            self.assertEqual(created.value.status,201)
            second=created.value.json()
            self.assertNotEqual(second["run_id"],self.r["run_id"])
            p.wait_for_selector("#run-title:text('Second run')")
            status(second["status"])
            nav("history")
            p.click("#load-"+self.r["run_id"])
            status("completed")
            nav("agent04")
            for scope in ("skipped","selected"):
                p.fill("#test_ids","Missing")
                with p.expect_response("**/execution/rerun") as response:
                    p.click("#rerun-"+scope)
                self.assertEqual(response.value.status,400)
            for scope in ("selected","all"):
                p.fill("#test_ids","Intentional")
                post("#rerun-"+scope,"execution/rerun")
                status("ready")
            p.fill("#test_ids","Intentional")
            post("#rerun-failed","execution/rerun")
            status("ready")
            p.select_option("#attempt",index=0)
            p.wait_for_selector("#frame-link a")
            p.select_option("#attempt",index=3)
            for choice in ("decline","accept"):
                p.click("#assistant summary")
                post("#repair","repairs/propose")
                control=p.locator('[id^="'+choice+'-"]')
                ident=control.get_attribute("id").split("-")[1]
                post("#"+choice+"-"+ident,"repairs/"+ident)
            self.assertEqual(db.read(self.r["run_id"])["approvals"]["automation"]["status"],"outdated")
            self.assertEqual(errors,[])
            controls=p.evaluate("Array.from(actions).sort()")
            Path("verification/live-actions.txt").write_text("\n".join(controls)+"\n",encoding="utf8")
            browser.close()
