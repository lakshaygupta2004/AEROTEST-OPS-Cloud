"""Offline measurements from a purpose-built synthetic page, not historical acceptance data."""
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

from playwright.sync_api import sync_playwright
with patch('dotenv.load_dotenv', return_value=False):
    from backend import agentlog, db, execution, report_evidence, validation


class NativeReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory(prefix='report-fixture-',
            dir=os.environ.get('N4_FIXTURE_WORK', db.ROOT/'verification'))
        cls.addClassCleanup(cls.scratch.cleanup)
        root = Path(cls.scratch.name)
        cls.root = root
        overrides={'TEMP':str(root),'TMP':str(root),'AEROTEST_JUNIT_DIR':'','AEROTEST_VALIDATION_DB':'',
                   'OPENAI_API_KEY':'','AEROTEST_LOG_LEVEL':'INFO','ALLURE_NO_ANALYTICS':'true'}
        for obj, key, value in [(os,'environ',None),(db,'DB',root/'synthetic.db'),
            (db,'FILES',root/'files'),(execution,'FILES',root/'files'),(db,'AGENT_LOGS',root/'log4j')]:
            ctx=patch.dict(os.environ,overrides) if value is None else patch.object(obj,key,value)
            ctx.start()
            cls.addClassCleanup(ctx.stop)
        cls.addClassCleanup(agentlog.close)
        db.initialize()
        rid, aid = 'synthetic-portability','offline-chromium'
        folder=db.FILES/rid/aid
        raw=folder/'allure-results'
        raw.mkdir(parents=True)
        ids=['SYN-Accept','SYN-Reject']
        cases=[dict(id=i,requirement='Local form validation',priority='P1',severity='Low',suite='Fixture') for i in ids]
        r=dict(run_id=rid,attempts=[],defects=[],documents=dict(body=dict(cases=cases)),
               story=dict(body=dict(acceptance=['Local form validation'])))
        # Previously sealed attempts never contribute to this archive.
        agentlog.record(r,'execution','completed',attempt='unrelated-synthetic')
        agentlog.record(r,'agent04','started')
        a=dict(id=aid,engine='python',started=time.time(),results={},frames=[],log_context=agentlog.context_ids(r))
        r['attempts'].append(a)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            try:
                ctx=browser.new_context(offline=True,service_workers='block')
                page=ctx.new_page()
                page.set_content('''<title>SYNTHETIC OFFLINE FIXTURE</title><h1>Synthetic numeric check</h1>
                    <input id="n" type="number"><button onclick="setTimeout(()=>document.querySelector('output').value=Number(n.value)>0?'Accepted':'Rejected',125)">Check</button><output></output>''')
                for ident,value,wanted in zip(ids,['2','-1'],['Accepted','Rejected']):
                    start=time.time_ns()//1_000_000
                    page.locator('input').fill(value)
                    page.locator('button').click()
                    page.get_by_text(wanted,exact=True).wait_for(timeout=3000)
                    stop=time.time_ns()//1_000_000
                    event=dict(test=ident,status='passed',at=stop/1000,duration=(stop-start)/1000,retry=0)
                    a['results'][ident]=event
                    name=ident+'.png'
                    page.screenshot(path=folder/name)
                    a['frames'].append(dict(test=ident,frame=name,diagnostics=True))
                    (folder/(name+'.json')).write_text(json.dumps(dict(test=ident,expected=wanted,actual=page.locator('output').inner_text())),encoding='utf8')
                    item=dict(uuid=ident,name=f'test_requirement[{ident}]',fullName=ident,historyId=ident,
                              stage='finished',status='passed',start=start,stop=stop)
                    (raw/(ident+'-result.json')).write_text(json.dumps(item),encoding='utf8')
                    agentlog.record(r,'execution','passed',attempt=aid,test=ident)
            finally:
                browser.close()
        a['ended']=time.time()
        (folder/'execution.log').write_text(''.join(json.dumps(v)+'\n' for v in a['results'].values()),encoding='utf8')
        agentlog.record(r,'agent04','completed')
        agentlog.record(r,'agent05','started')
        execution.report(r)
        agentlog.record(r,'agent05','completed')
        agentlog.record(r,'agent06','started')
        execution.triage(r)
        agentlog.record(r,'agent06','completed')
        assert not r.get('logging_error')
        cls.r,cls.a,cls.folder=r,a,folder

    def test_native_dashboard_and_offline_navigation(self):
        a=self.a
        validation.verify_report(self.r,a,self.folder)
        for name in ('ExtentReports results','Allure results','Finalized evidence','Execution log'):
            self.assertEqual(a['validation']['checks'][name],'match',name)
        self.check_offline_viewer(self.folder, a)

    def check_offline_viewer(self, folder, a):
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            try:
                ctx=browser.new_context(offline=True,service_workers='block')
                page=ctx.new_page()
                errors=[]
                page.on('request',lambda req:errors.append('external') if req.url.startswith(('http:','https:')) else None)
                page.on('requestfailed',lambda req:errors.append('resource'))
                page.on('pageerror',lambda _:errors.append('script'))
                page.goto((folder/'extent.html').as_uri())
                self.assertEqual(page.locator('.test-item').count(),2)
                self.assertEqual(page.evaluate('timeline'),{k:round(v['duration'],3) for k,v in a['results'].items()})
                for key,res in a['results'].items():
                    row=page.locator('.test-item').filter(has=page.get_by_text(key,exact=True).first)
                    row.click()
                    self.assertIn(f"{round(res['duration']*1000)%1000:03d}",row.locator('.badge-default').first.text_content())
                page.goto((folder/'allure/index.html').as_uri())
                page.get_by_text('100%',exact=True).first.wait_for(timeout=12000)
                page.get_by_text('Suites',exact=True).first.click()
                for key in a['results']:
                    page.get_by_text(f'test_requirement[{key}]',exact=True).first.click(timeout=5000)
                    page.get_by_text('Passed',exact=True).first.wait_for(state='attached')
                self.assertFalse(errors,errors)
            finally:
                browser.close()

    def test_frozen_log_and_every_member(self):
        parts=report_evidence.verified_members(self.a,self.folder)
        events=[json.loads(row) for row in parts['agents.log'].splitlines()]
        self.assertEqual(events[-1]['agent'],'agent06')
        self.assertEqual(events[-1]['event'],'completed')
        self.assertNotIn(b'unrelated-synthetic',parts['agents.log'])
        self.assertTrue(any(e['agent']=='agent04' and e['event']=='started' for e in events))
        with self.assertRaises(db.Problem): execution.report(self.r)
        agentlog.record(self.r,'agent06','completed')
        self.assertEqual(parts,report_evidence.verified_members(self.a,self.folder))
        with self.assertRaises(db.Problem): report_evidence.verified_members(self.a,self.folder,names=['extent.html'],max_bytes=1)
        clone=self.root/'tamper'/self.r['run_id']/self.a['id']
        shutil.copytree(self.folder,clone)
        for name,original in parts.items():
            with self.subTest(member=name):
                p=clone/name
                p.write_bytes(original+b'changed')
                with self.assertRaises(db.Problem): report_evidence.verified_members(self.a,clone,names=['extent.html'])
                p.write_bytes(original)
        (clone/'spark'/'new.js').write_bytes(b'')
        with self.assertRaises(db.Problem): report_evidence.verified_members(self.a,clone)
        stale=copy.deepcopy(self.a)
        stale['results']['SYN-Accept']['duration']=0
        with self.assertRaises(db.Problem): report_evidence.verified_members(stale,self.folder)

    def test_context_excludes_superseded_design_and_prior_execution(self):
        events=[('agent01','started'),('agent01','completed'),('agent04','started'),
                ('agent01','started'),('agent01','completed'),('agent04','started')]
        lines=[json.dumps(dict(run='local',attempt=None,correlation=str(i),agent=agent,event=event))
               for i,(agent,event) in enumerate(events)]
        self.assertEqual(agentlog.context_ids(dict(run_id='local',agent_logs=lines)),['3','4','5'])

    def test_staged_log_prefix_cannot_be_replaced(self):
        clone=self.root/'prefix'/self.r['run_id']/self.a['id']
        shutil.copytree(self.folder,clone)
        (clone/'manifest.json').unlink(); (clone/'agents.log').unlink()
        r=copy.deepcopy(self.r); a=r['attempts'][0]
        a.pop('evidence_manifest'); a.pop('evidence_seal')
        lines=report_evidence.correlated_lines(r,a)
        cut=next(i for i,line in enumerate(lines) if (lambda e:e['agent']=='agent05' and e['event']=='completed')(json.loads(line)))
        r['agent_logs']=lines[:cut]
        report_evidence.stage_members(r,a,clone)
        r['agent_logs']=lines
        r['agent_logs'][0]=json.dumps({**json.loads(lines[0]),'ms':9876})
        with self.assertRaisesRegex(db.Problem,'prefix changed'):
            report_evidence.seal(r,a,clone,report_evidence.correlated_lines(r,a))
        self.assertFalse((clone/'manifest.json').exists())

    def test_rendered_mismatches_with_raw_intact(self):
        clone=self.root/'render'/self.r['run_id']/self.a['id']
        shutil.copytree(self.folder,clone)
        for path,check in [('extent.html','ExtentReports results'),('allure/index.html','Allure results')]:
            p=clone/path
            content=p.read_text(encoding='utf8')
            if path=='extent.html':
                changed=re.sub(r'(?<=var timeline = )\{[^}]+\}','{}',content,count=1)
            else:
                m=re.search(r"d\('widgets/summary.json','([^']+)'\)",content)
                summary=json.loads(base64.b64decode(m[1])); summary['statistic']['total']=100
                changed=content.replace(m[1],base64.b64encode(json.dumps(summary).encode()).decode())
            self.assertNotEqual(content,changed)
            p.write_text(changed,encoding='utf8')
            a=copy.deepcopy(self.a)
            validation.verify_report(self.r,a,clone,generated=True)
            self.assertEqual(a['validation']['checks'][check],'mismatch')
            self.assertEqual(a['validation']['checks']['Finalized evidence'],'mismatch')
            p.write_text(content,encoding='utf8')

    def test_independent_verifier_on_synthetic_copies(self):
        from release.n4_v2.verify_report import verify
        members=report_evidence.verified_members(self.a,self.folder)
        def write_clone(path,parts):
            with zipfile.ZipFile(path,'x',zipfile.ZIP_DEFLATED) as z:
                for name,data in parts.items(): z.writestr(name,data)
            return hashlib.sha256(path.read_bytes()).hexdigest()
        original=self.root/'reference.zip'
        trusted=write_clone(original,members)
        self.assertEqual(verify(original,trusted),len(members))
        viewer = self.root/'offline-viewer'
        viewer.mkdir()
        with zipfile.ZipFile(original) as z:
            z.extractall(viewer)
        self.check_offline_viewer(viewer, self.a)
        if os.environ.get('N4_FIXTURE_WORK'):
            with (Path(os.environ['N4_FIXTURE_WORK'])/'verified.zip').open('xb') as out:
                out.write(original.read_bytes())
        changed=self.root/'changed.zip'
        local_hash=write_clone(changed,{**members,'agents.log':b'changed'})
        with self.assertRaisesRegex(ValueError,'ZIP SHA-256'): verify(changed,trusted)
        with self.assertRaisesRegex(ValueError,'Member checksum'): verify(changed,local_hash)
        missing=self.root/'missing.zip'
        digest=write_clone(missing,{k:v for k,v in members.items() if k!='outcomes.tsv'})
        with self.assertRaisesRegex(ValueError,'Missing or extra member'): verify(missing,digest)

    def test_z_export_if_requested(self):
        output=os.environ.get('AEROTEST_SYNTHETIC_NEW_ZIP')
        if not output: return
        p=db.ROOT/'release'/output
        self.assertEqual(p.parent,db.ROOT/'release')
        self.assertTrue(p.name.startswith('SANITIZED-SYNTHETIC-') and p.suffix=='.zip')
        with zipfile.ZipFile(p,'x',zipfile.ZIP_DEFLATED) as z:
            for k,v in report_evidence.verified_members(self.a,self.folder).items(): z.writestr(k,v)
        print('Synthetic native report ZIP SHA-256:',hashlib.sha256(p.read_bytes()).hexdigest())
