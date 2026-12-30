"""M4/M7: offline project generation, native runners and revision-bound retry scopes."""
import json
import os
import shutil
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic import ValidationError

from backend import automation, db, diagnostics, execution, intelligence


class ReviewedRunners(unittest.TestCase):
    def setUp(self):
        self.url = 'http://127.0.0.1:1/fixture'
        self.enterContext(patch.dict(os.environ, {'AEROTEST_TARGETS':self.url}))
        os.environ.pop('AEROTEST_OWNER_SCOPES',None)
        self.folder = Path(self.enterContext(TemporaryDirectory(dir=db.ROOT, prefix='m4m7-check-')))
        self.r = dict(inputs={'url':self.url,'engine':'python','confirmed':True}, config={}, attempts=[],
                      documents={'body':{'cases':[{'id':'CaseA','expected':'yes'}, {'id':'CaseB','expected':'yes'}]}},
                      automation={'hash':'same'})
        self.plan = {'tests':[{'id':ident,'actions':[{'operation':'expect_text','selector':'#out','value':'yes'}]}
                              for ident in ('CaseA','CaseB')]}
        self.plan['tests'][1]['only_browsers'] = ['firefox']
        self.dom = [{'selector':'#out','role':'output'}]

    def project(self):
        return automation.project(self.r,self.plan,self.dom)['files']

    def child(self, *cmd):
        env = automation.safe_env()
        env.update(TEMP=str(self.folder), TMP=str(self.folder))
        return subprocess.run(cmd, cwd=self.folder, env=env, capture_output=True, text=True, timeout=90)

    def test_native_pytest_skip_before_browser(self):
        files = self.project()
        files['config.json'] = json.dumps(automation.config(self.r,['CaseB']))
        automation.write_files(files,self.folder)
        proc = self.child(sys.executable,'-I','-m','pytest','-qs','--alluredir=allure-results','test_run.py')
        self.assertEqual(proc.returncode,0,proc.stdout + proc.stderr)
        self.assertIn('1 skipped',proc.stdout)
        self.assertIn('reviewed_browser_applicability',proc.stdout)
        [raw] = (self.folder/'allure-results').glob('*-result.json')
        self.assertEqual(json.loads(raw.read_bytes())['status'],'skipped')

    def test_interrupted_partial_retry_and_guards(self):
        attempt = dict(id='prior',hash='same',status='interrupted',config={'selected':['CaseA','CaseB']},
                       results={'CaseA':{'status':'passed'}})
        self.r['attempts'] = [attempt]
        for status in ('interrupted','cancelled','blocked'):
            attempt['status'] = status
            self.assertEqual(execution.select(self.r,{'scope':'unfinished','attempt':'prior'}),['CaseB'])
            attempt['results']['CaseB']={'status':status}
            self.assertEqual(execution.select(self.r,{'scope':'unfinished'}),['CaseB'])
        for scope in ({'scope':'skipped'}, {'scope':'unfinished','attempt':'stale'}, {'scope':'selected','test_ids':[]},
                      {'scope':'all','test_ids':[]}, {'scope':'selected','test_ids':[{}]}, {'scope':'all','typo':True}):
            with self.assertRaises(db.Problem): execution.select(self.r,scope)
        attempt['config']['selected'] = ['CaseA']
        with self.assertRaises(db.Problem): execution.select(self.r,{'scope':'unfinished'})
        attempt['hash']='stale'
        with self.assertRaises(db.Problem): execution.select(self.r,{'scope':'unfinished'})

    def test_mid_retry_cancel_preserves_only_final_outcomes(self):
        from backend import agentlog, jira_findings, studio
        self.r.update(run_id='synthetic',story={'body':{'acceptance':['criterion']}})
        for case in self.r['documents']['body']['cases']:
            case.update(requirement='criterion',priority='P1',severity='S1',suite='Smoke')
        self.r['automation'].update(revision=1,body=automation.project(self.r,self.plan,self.dom))
        stop = threading.Event()
        def cancel(*args,**kwargs):
            yield 'AERO '+json.dumps({'test':'CaseA','status':'passed','at':1,'duration':0.1})
            yield 'AERO '+json.dumps({'test':'CaseB','status':'failed','at':2,'duration':0.1,'final':False})
            stop.set()
            raise db.Problem('Cancelled',409)
        with (patch.object(execution,'FILES',self.folder),patch.object(execution,'save'),
              patch.object(execution,'stream',cancel),patch.object(studio,'Channel'),
              patch.object(jira_findings,'provenance',return_value={}),patch.object(agentlog,'record')):
            with self.assertRaisesRegex(db.Problem,'Cancelled'):
                execution.execute(self.r,{'scope':'all'},stop)
        [attempt] = self.r['attempts']
        self.assertEqual(attempt['status'],'cancelled')
        self.assertEqual(attempt['results']['CaseA']['status'],'passed')
        self.assertEqual(attempt['results']['CaseB']['status'],'cancelled')
        self.assertEqual(execution.select(self.r,{'scope':'unfinished'}),['CaseB'])
        with self.assertRaises(db.Problem): execution.select(self.r,{'scope':'failed'})

    def test_startup_preserves_partial_attempt_and_retry_selection(self):
        with patch.object(db,'DB',self.folder/'synthetic.sqlite'), patch.object(db,'FILES',self.folder):
            db.initialize()
            r = db.new_run('Synthetic restart',self.r['inputs'])
            r.update(status='running',documents=self.r['documents'],automation=self.r['automation'])
            r['attempts'] = [dict(id='prior',hash='same',status='running',config={'selected':['CaseA','CaseB']},
                                  results={'CaseA':{'status':'passed'}})]
            db.save(r,'execution.started')
            db.initialize()
            recovered = db.read(r['run_id'])
            self.assertEqual(recovered['attempts'][0]['results']['CaseB'],{'status':'not_run'})
            self.assertEqual(execution.select(recovered,{'scope':'unfinished','attempt':'prior'}),['CaseB'])
            with self.assertRaises(db.Problem): execution.select(recovered,{'scope':'skipped'})

    def test_incident_not_a_product_failure(self):
        detail = diagnostics.capture(RuntimeError('untrusted exception text'),self.r,'agent02')
        incident = execution.incident_finding(detail)
        self.assertEqual(incident['diagnostic']['correlation'],detail['correlation'])
        self.assertFalse(incident['product_defect'] or incident['automatic_recovery'])
        self.assertNotIn('test',incident)
        self.assertNotIn('untrusted exception text',json.dumps(incident))

    def test_constrained_bdd(self):
        with self.assertRaises(ValidationError): intelligence.Inputs(engine='python',java_bdd=True)
        self.r['inputs'].update(engine='java')
        self.assertNotIn(automation.BDD_STEPS,self.project())
        self.r['inputs']['java_bdd'] = True
        body = automation.project(self.r,self.plan,self.dom)
        self.r['automation']['body'] = body
        body['files'][automation.BDD_STEPS] += '// altered'
        with self.assertRaisesRegex(db.Problem,'Regenerate modified project'): automation.verify(self.r)
        self.plan['tests'][0]['only_browsers'] = []
        with self.assertRaises(ValidationError): self.project()

    def test_local_bdd_maven_browser(self):
        drivers = sorted((db.ROOT/'data/selenium/chromedriver/win64').glob('*/chromedriver.exe'))
        if not drivers or not Path(db.MAVEN).is_file():
            self.skipTest('Project-local Maven and ChromeDriver required')
        class Site(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Type','text/html')
                self.end_headers()
                self.wfile.write(b'<output id="out">yes</output>')
            def log_message(self,*args): pass
        server = ThreadingHTTPServer(('127.0.0.1',0),Site)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        url = f'http://127.0.0.1:{server.server_port}/'
        self.r['inputs'].update(engine='java',java_bdd=True,url=url)
        with patch.dict(os.environ,{'AEROTEST_TARGETS':url,'TMP':str(self.folder),'TEMP':str(self.folder)}):
            files = self.project()
            files['config.json'] = json.dumps(automation.config(self.r))
            automation.write_files(files,self.folder)
            cmd = automation.maven('-o','-Dstudio=true','-Dwebdriver.chrome.driver='+str(drivers[-1]),
                                   '-Dheadless=true','-Dshots=off','-Dtest=ScenarioTest#case_CaseA+case_CaseB',
                                   '-Dallure.results.directory=allure-results','test')
            rows = [x for x in execution.stream(cmd,self.folder,threading.Event(),120) if
                    isinstance(x,int) or x.startswith(('AERO ','[ERROR]'))]
            self.assertEqual(rows[-1],0,rows[-12:])
            outcomes = [json.loads(x[5:]) for x in rows[:-1] if x.startswith('AERO ')]
            self.assertEqual({e['test']:e['status'] for e in outcomes if 'status' in e},{'CaseA':'passed','CaseB':'skipped'})
            raw = [json.loads(p.read_bytes()) for p in (self.folder/'allure-results').glob('*-result.json')]
            self.assertEqual({x['name']:x['status'] for x in raw},{'case_CaseA':'passed','case_CaseB':'skipped'})

    def test_bdd_binding_edit_requires_new_gate_two(self):
        with patch.object(db,'DB',self.folder/'approval.sqlite'), patch.object(db,'FILES',self.folder):
            db.initialize()
            inputs = dict(self.r['inputs'],engine='java',java_bdd=True)
            run = db.new_run('BDD review',inputs)
            db.revise(run,'story',{'acceptance':['criterion']})
            cases = [dict(case,requirement='criterion') for case in self.r['documents']['body']['cases']]
            db.revise(run,'documents',{'cases':cases})
            def approve(kind):
                run['approvals'][kind] = dict(status='approved',revision=run[kind]['revision'],hash=run[kind]['hash'])
            approve('documents')
            db.revise(run,'automation',automation.project(run,self.plan,self.dom))
            approve('automation')
            db.eligible(run,4)
            self.plan['tests'][0]['only_browsers'] = ['firefox']
            db.revise(run,'automation',automation.project(run,self.plan,self.dom))
            self.assertEqual(run['approvals']['automation']['status'],'outdated')
            with self.assertRaisesRegex(db.Problem,'Approve current automation revision'): db.eligible(run,4)
            approve('automation')
            db.eligible(run,4)

    def test_native_cucumber_and_testng_skip(self):
        deps = db.ROOT/'backend'/'target'/'dependency'
        if not (shutil.which('javac') and list(deps.glob('cucumber-core-*.jar'))):
            self.skipTest('Project-local Cucumber dependencies and JDK required')
        self.r['inputs'].update(engine='java',java_bdd=True)
        files = self.project()
        # Execute real generated glue against inert callbacks, not an external site.
        files['Fixture.java'] = '''import aerotest.bdd.ReviewedSteps;
public class Fixture {
  public static void main(String[] args) throws Exception {
    int[] n = {0};
    ReviewedSteps.execute("src/test/resources/features/CaseA.feature", new String[]{"expect_text"},new Runnable[]{() -> { n[0]++; }});
    if(n[0]!=1) throw new AssertionError();
    try { new ScenarioTest().case_CaseB(); throw new AssertionError(); }
    catch (org.testng.SkipException expected) {}
  }
}'''
        automation.write_files(files,self.folder)
        dep = str(deps/'*')
        compile_run = self.child('javac','-cp',dep,'-d','.',automation.JAVA,automation.BDD_STEPS,'Fixture.java')
        self.assertEqual(compile_run.returncode,0,compile_run.stderr)
        cmd = ('java','-cp','.'+os.pathsep+dep,'Fixture')
        good = self.child(*cmd)
        self.assertEqual(good.returncode,0,good.stdout+good.stderr)
        self.assertIn('"status":"skipped"',good.stdout)
        path = self.folder/automation.BDD_FEATURES/'CaseA.feature'
        path.write_text(path.read_text().replace('assertion 1','assertion 2'))
        self.assertNotEqual(self.child(*cmd).returncode,0)
