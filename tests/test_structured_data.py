"""Reviewed synthetic rows, isolated storage and a local form that checks every input."""
import copy
import io
import json
import unittest
from unittest.mock import patch

import test_live as f
from backend import db, intelligence, tdm
from backend.form_data import bind_row, row_data


ROWS=[dict(inputs=dict(quantity=2,note="",flag=True),expected="Accepted"),
      dict(inputs=dict(quantity=0,note="synthetic",flag=False),expected="Rejected")]
HTML=b'''<input id="quantity" type="number"><input id="flag"><input id="note" value="prefilled">
<button id="check" onclick="const q=document.querySelector('#quantity').value,n=document.querySelector('#note').value,f=document.querySelector('#flag').value;document.querySelector('#result').textContent=q==='2' && n==='' && f==='true'?'Accepted':q==='0' && n==='synthetic' && f==='false'?'Rejected':'Unexpected'">Check</button><output id="result"></output>'''


class StructuredData(unittest.TestCase):
    setUp=f.Live.setUp
    call=f.Live.call
    run_stage=f.Live.run_stage
    approve=f.Live.approve

    def create(self,rows,**kwargs):
        self.call("tools/dataset/create",dict(name="Local form",rows=rows,**kwargs))
        return self.c.get("/api/datasets").json["datasets"][0]

    def test_review_import_and_rejections(self):
        item=self.create(ROWS)
        self.assertEqual(item['status'],'Draft')
        self.assertIs(item['rows'][0]['inputs']['flag'],True)
        legacy=self.create([dict(value="",expected="Rejected")])
        self.assertEqual(legacy['rows'][0]['value'],"")
        for x in (legacy,item):
            for fmt in ('json','csv','xls','xlsx'):
                exported=self.c.get(f"/api/datasets/{x['id']}/{fmt}")
                response=self.c.post('/api/datasets/parse',headers=self.headers,data={
                    'file':(io.BytesIO(exported.data),'rows.'+fmt)})
                self.assertEqual(response.json.get('rows'),x['rows'],fmt)
        rev=self.create([ROWS[1]],parent=item['id'])
        self.call('tools/dataset/approve',dict(id=rev['id'],hash=item['hash'],confirmed=True),409)
        self.call('tools/dataset/approve',dict(id=rev['id'],hash=rev['hash'],version=1,confirmed=True),409)
        for rows in ([ROWS[0],ROWS[0]], [dict(inputs={'n':v},expected='ok') for v in (1,'1')],
                     [ROWS[0],dict(inputs={'other':1},expected='ok')],
                     [dict(inputs={'apiToken':'sample'},expected='ok')],[dict(inputs={'field':'private@example.com'},expected='ok')],
                     [dict(value=None,expected='ok')],[dict(inputs={'field':[]},expected='ok')],[dict(value='',expected='')]):
            self.call('tools/dataset/create',dict(name='Invalid',rows=rows),400)
        actions=[dict(selector='#quantity',operation='fill',value='2'),dict(selector='#result',operation='expect_text',value='ok')]
        for fields in ({'quantity':2,'note':''},{'note':2},{'quantity':3}):
            with self.assertRaises(db.Problem):
                bind_row(actions,json.dumps(fields),'ok',{'format':'id-inputs-v1'})

    def test_validation_rejects_changed_version_row_or_binding(self):
        item=self.create(ROWS)
        self.call('tools/dataset/approve',dict(id=item['id'],hash=item['hash'],confirmed=True))
        item=self.c.get('/api/datasets').json['datasets'][0]
        case=dict(data=row_data(ROWS[0]),expected=ROWS[0]['expected'])
        link=dict(id=item['id'],hash=item['hash'],version=1,format='id-inputs-v1',
                  row_hash=db.digest([case['data'],case['expected']]))
        actions=[dict(operation='fill',selector='#'+k,value='') for k in ROWS[0]['inputs']]
        actions.append(dict(operation='expect_text',selector='#result',value=''))
        bind_row(actions,case['data'],case['expected'],link,generate=True)
        self.assertTrue(tdm.matches_row(item,link,case,actions))
        self.assertFalse(tdm.matches_row(item,dict(link,version=2),case,actions))
        self.assertFalse(tdm.matches_row(item,link,dict(case,data=row_data(ROWS[1])),actions))
        self.assertFalse(tdm.matches_row(dict(item,rows=[ROWS[0]]),link,case,actions))
        actions[0]['value']='3'
        self.assertFalse(tdm.matches_row(item,link,case,actions))

    def test_legacy_empty_reaches_gate_and_binding(self):
        self.call('story',f.STORY,method='PATCH')
        self.r=self.call('documents',dict(cases=f.CASES),method='PATCH')
        item=self.create([dict(value='',expected='Rejected')])
        self.r=self.call('tools/dataset/apply',dict(id=item['id'],case='Invalid',hash=self.r['documents']['hash']))
        case=self.r['documents']['body']['cases'][-1]
        self.assertEqual(case['data'],'')
        with self.assertRaisesRegex(db.Problem,'synthetic inputs only'):
            bind_row([{'operation':'vault_login'}],case['data'],case['expected'],{})
        plan={'tests':[dict(id=case['id'],actions=copy.deepcopy(f.BINDINGS[1]['actions']))]}
        f.automation.bind_data(self.r,plan,generate=True)
        self.assertEqual(plan['tests'][0]['actions'][0]['value'],'')

    def test_typed_grid_revision(self):
        from playwright.sync_api import sync_playwright
        self.create(ROWS)
        server=f.make_server('127.0.0.1',0,f.app,threaded=True,request_handler=f.Quiet)
        f.threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page()
            page.set_default_timeout(10000)
            page.goto(f'http://127.0.0.1:{server.server_port}/live')
            page.click('[data-side-nav="datasets"]')
            page.locator('[data-column="quantity"]').first.fill('3')
            page.click('#tool-revise')
            page.wait_for_function("document.querySelector('#data-library')?.selectedOptions[0]?.textContent.includes('v2')")
            rows=self.c.get('/api/datasets').json['datasets'][0]['rows']
            self.assertEqual(rows[0]['inputs'],dict(quantity=3,flag=True,note=''))
            self.assertIs(rows[0]['inputs']['flag'],True)
            browser.close()

    def run_form(self,engine):
        def local_form(environ,start_response):
            start_response('200 OK',[('Content-Type','text/html')])
            return [HTML]
        self.enterContext(patch.object(f.fixture,'wsgi_app',local_form))
        self.call('inputs',dict(engine=engine),method='PATCH')
        case=dict(f.CASES[0],id='Form',data='Synthetic form')
        self.call('story',dict(f.STORY,acceptance=[case['requirement']]),method='PATCH')
        self.r=self.call('documents',dict(cases=[case]),method='PATCH')
        self.approve('documents')
        item=self.create(ROWS)
        args=dict(id=item['id'],case='Form',hash=self.r['documents']['hash'],dataset_hash=item['hash'],version=1)
        self.call('tools/dataset/apply',args,409)
        self.call('tools/dataset/approve',dict(id=item['id'],hash=item['hash'],confirmed=True))
        self.call('tools/dataset/apply',dict(args,version=2),409)
        self.r=self.call('tools/dataset/apply',args)
        self.assertEqual(self.r['approvals']['documents']['status'],'outdated')
        cases=self.r['documents']['body']['cases']
        self.approve('documents')
        actions=[dict(selector='#note',operation='fill',value=''),dict(selector='#flag',operation='fill',value='true'),
                 dict(selector='#quantity',operation='fill',value='2'),dict(selector='#check',operation='click',value='-'),
                 dict(selector='#result',operation='expect_text',value='Accepted')]
        plan=[dict(id=c['id'],actions=copy.deepcopy(actions)) for c in cases]
        with patch.object(intelligence,'ask',return_value=dict(tests=plan)):
            self.run_stage('resume')
        self.approve('automation')
        self.run_stage('resume')
        attempt=self.r['attempts'][-1]
        for c in cases[1:]:
            key=c['id']
            self.assertEqual(attempt['datasets'][key]['hash'],item['hash'])
            self.assertEqual(attempt['results'][key]['status'],'passed')
            self.assertEqual(attempt['validation']['checks']['Dataset '+key],'match')

    def test_python_form(self):
        self.run_form('python')

    def test_java_form(self):
        self.run_form('java')
