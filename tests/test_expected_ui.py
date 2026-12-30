import io,json,threading,unittest
from unittest.mock import patch
from werkzeug.datastructures import FileStorage
from playwright.sync_api import sync_playwright
import test_live as f
from backend import assertions as signals,automation,db,diagnostics,documents,intelligence as ai,pipeline,agentlog

def test_schema_and_grounding():
    schema=ai.GeneratedDesign.model_json_schema()
    for obj in [schema,*schema['$defs'].values()]:
        assert set(obj['properties'])==set(obj['required']) and obj['additionalProperties'] is False
    def resolve(prompt,criterion,proposal=None):
        case=dict(f.CASES[0],expected='The task finishes.',requirement=criterion,expected_ui_text=proposal)
        parsed=ai.GeneratedDesign.model_validate(dict(cases=[case])).model_dump()
        out=signals.generated_design(parsed,prompt)['cases'][0]
        assert out['expected']==case['expected']
        return out['expected_ui_text']
    source='Valid tasks display the exact text "Ready to file!"'
    criterion='The task displays "Ready to file!"'
    assert resolve(source,criterion)=='Ready to file!'
    assert resolve(source,criterion,'Ready to file!')=='Ready to file!'
    for args in [(source,criterion,'wrong'),(source,'Task completes','Ready to file!'),
                 (source,'Do not display "Ready to file!"'),('',criterion),
                 (source,'Show "Ready to file!" or "Pending"'),
                 ('Show "Ready to file!" or "Pending"',criterion),
                 ('Task shows "Ready to file!"\nTask shows "Pending"',criterion),('Type "Ready to file!"',criterion)]:
        assert resolve(*args)==''

def test_import_export():
    rows=[dict(f.CASES[0],expected_ui_text=''),dict(f.CASES[1],expected_ui_text='Ready to file!')]
    for ext in ('csv','xls','xlsx','json'):
        data=documents.export({'cases':rows},ext)
        actual=documents.parse(FileStorage(stream=io.BytesIO(data),filename='cases.'+ext))
        assert actual['cases']==rows
    old=dict(rows[0],expected='Business outcome\nUI text = "Delivered"')
    old.pop('expected_ui_text')
    upgraded=signals.separate_legacy(old)
    assert upgraded['expected']=='Business outcome' and upgraded['expected_ui_text']=='Delivered'
    assert signals.case_literal(old)==signals.case_literal(upgraded)
    assert signals.case_literal(dict(old,expected='Stored row',expected_ui_text='Stored row'),dataset=True)=='Stored row'

class Review(unittest.TestCase):
    setUp=f.Live.setUp
    call=f.Live.call
    approve=f.Live.approve

    def draft(self):
        self.call('story',f.STORY,method='PATCH')
        self.body={'cases':[dict(c,expected='The operation should complete.',expected_ui_text='') for c in f.CASES[:2]]}
        self.r=self.call('documents',self.body,method='PATCH')

    def test_server_gate_and_invalidation(self):
        self.draft()
        version=self.r['documents']
        def approval(v):
            return dict(action='approved',revision=v['revision'],hash=v['hash'])
        error=self.call('approvals/documents',approval(version),409)
        assert all(s in error['message'] for s in ('Valid','Invalid','Expected UI Text'))
        with patch.object(automation,'inspect') as inspect,patch.object(ai,'ask') as ask:
            try:automation.generate(self.r)
            except db.Problem as e:assert diagnostics.capture(e,self.r)['code']=='ui_assertion'
            else:assert False
            inspect.assert_not_called()
            ask.assert_not_called()
        for c,binding in zip(self.body['cases'],f.BINDINGS):
            c['expected_ui_text']=binding['actions'][-1]['value']
        self.r=self.call('documents',self.body,method='PATCH')
        self.call('approvals/documents',approval(version),409)
        with patch.object(agentlog,'record'):
            self.r=self.approve('documents')
            dom=[dict(selector=a['selector']) for a in f.BINDINGS[0]['actions']]
            db.revise(self.r,'automation',automation.project(self.r,dict(tests=f.BINDINGS[:2]),dom))
            self.r=self.approve('automation')
        self.body['cases'][0]['expected_ui_text']='Changed'
        updated=self.call('documents',self.body,method='PATCH')
        assert all(x['status']=='outdated' for x in updated['approvals'].values())
        assert updated['agents']['agent03']['status']=='outdated'
        self.call('agents/agent04/run',status=409)

    def test_browser_clarification(self):
        self.draft()
        server=f.make_server('127.0.0.1',0,f.app,threaded=True,request_handler=f.Quiet)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page(viewport=dict(width=1280,height=800))
            page.set_default_timeout(12000)
            errors=[]
            page.on('pageerror',lambda e:errors.append(type(e).__name__))
            page.goto(f'http://127.0.0.1:{server.server_port}/live')
            page.click('[data-side-nav="agent02"]')
            gate=page.locator('#approve-documents')
            assert gate.is_disabled()
            assert 'Valid, Invalid' in page.locator('#case-grid [role=status]').inner_text()
            for n,label in enumerate(['Done','Paused'],1):
                page.get_by_label('Expected UI Text '+str(n),exact=True).fill(label)
            assert gate.is_disabled()
            with page.expect_response(lambda x:x.url.endswith('/documents') and x.request.method=='PATCH') as saved:
                page.click('#save-doc')
            assert saved.value.ok
            page.wait_for_selector('#approve-documents:enabled')
            assert page.get_by_label('Business expectation 1',exact=True).input_value()=='The operation should complete.'
            assert page.get_by_label('Expected UI Text 1',exact=True).input_value()=='Done'
            checks=[dict(kind='visible',target='Search feedback'),dict(kind='nonblank',target='Flight numbers')]
            self.body['cases'][0].update(assertions=checks,expected_ui_text='')
            self.body['cases'][1].update(assertion_review='Check 1 — review sort direction.')
            self.r=self.call('documents',self.body,method='PATCH')
            locked=self.r['documents']
            error=self.call('approvals/documents',dict(action='approved',revision=locked['revision'],hash=locked['hash']),409)
            assert 'sort direction' in error['message']
            page.reload()
            page.click('[data-side-nav="agent02"]')
            page.wait_for_selector('#case-grid fieldset')
            assert page.locator('#case-grid legend').all_inner_texts()==['Check 1','Check 2']
            assert 'sort direction' in page.locator('#case-grid [role=status]').inner_text()
            assert gate.is_disabled()
            assert page.get_by_label('What to check Valid',exact=True).evaluate_all("es=>es.map(e=>e.value)")==['Search feedback','Flight numbers']
            assert not errors and page.evaluate('document.body.scrollWidth<=innerWidth')
            browser.close()

def test_agent02_structured_generation_and_order():
    case=dict(f.CASES[0],expected='The form rejects incomplete input.',
              requirement='Required inputs must be validated.',expected_ui_text=None,
              assertions=[dict(kind='visible',target='Required field warning',value=None,upper=None),
                          dict(kind='disabled',target='Submit button',value=None,upper=None)])
    r={'inputs':{'source_mode':'prompt','prompt':case['requirement']},
       'story':{'body':{'acceptance':[case['requirement']]}}}
    def answer(run,agent,task,evidence,schema):
        assert agent=='agent02' and schema is ai.GeneratedDesign
        assert 'assertions in execution order' in task
        return schema.model_validate({'cases':[case]}).model_dump()
    with patch.object(ai,'ask',side_effect=answer),patch.object(pipeline,'revise') as save,patch.object(automation,'inspect') as inspect:
        pipeline.perform(r,2,{},None)
        inspect.assert_not_called()
    item=save.call_args.args[2]['cases'][0]
    assert item['expected']==case['expected'] and item['expected_ui_text']==''
    assert signals.reviewed_literals(r,[item])[item['id']]==[
        {'kind':'visible','target':'Required field warning'},
        {'kind':'disabled','target':'Submit button'}]

def test_structured_generation_needs_evidence():
    import pytest
    for kind,target,value,field in [
        ('visible','#made-up',None,'target'),('visible','//input',None,'target'),
        ('visible','',None,'target'),(None,'Fare',None,'type'),
        ('exact','Warning','Invented','display text'),('count','Rows',None,'expected value'),
        ('ascending','Fares',None,'direction'),('number','Fare','999','expected value')]:
        case=dict(f.CASES[0],expected='The action is rejected.',expected_ui_text=None,
                  assertions=[dict(kind=kind,target=target,value=value,upper=None)])
        parsed=ai.GeneratedDesign.model_validate({'cases':[case]}).model_dump()
        draft=signals.generated_design(parsed,'Verify validation')['cases'][0]
        assert field in draft['assertion_review']
        assert not draft.get('assertions') and not draft['expected_ui_text']
        with pytest.raises(signals.UnresolvedAssertion,match=field):
            signals.reviewed_literals({},[draft])

def test_structured_fallback_and_bound_values():
    initial=dict(f.CASES[0],expected='Flight results are displayed',expected_ui_text=None)
    draft=signals.generated_design({'cases':[initial]},'Check search results')['cases'][0]
    assert draft['assertions']==[dict(kind='visible',target='Flight results')]
    assert 'assertions' not in initial
    proposal=dict(initial,requirement='Flight fares between 10 and 30',
                  assertions=[dict(kind='range',target='Flight fares',value='10',upper='30')])
    draft=signals.generated_design({'cases':[proposal]},'Flight fares between 10 and 30')['cases'][0]
    assert signals.reviewed_literals({},[draft])[draft['id']]==proposal['assertions']

def test_retained_selection_and_alternative_state_recovery():
    import pytest
    outcomes=['The search form and essential controls are visible.',
              'The selected origin is retained.', 'The selected destination is retained.',
              'The selected departure date is retained.',
              'Flight results or a legitimate no-availability state appears.']
    rows=[dict(f.CASES[0],id=f'TC{i:03}',expected=outcome,expected_ui_text='',
               steps=['Select the requested option','Move focus','Verify the result'])
          for i,outcome in enumerate(outcomes,1)]
    draft=signals.generated_design({'cases':rows},'Verify the selection and search outcomes')
    resolved=signals.reviewed_literals({},draft['cases'])
    assert [len(v) for v in resolved.values()]==[2,3,3,3,1]
    assert [c['expected'] for c in draft['cases']]==outcomes
    for key in ('TC002','TC003','TC004'):
        checks=resolved[key]
        assert [a['kind'] for a in checks]==['visible','capture','compare']
        assert checks[1]['value']==checks[2]['value'] and checks[1]['source']=='value'
        with pytest.raises(signals.UnresolvedAssertion):
            signals.validate_oracles(dict(id=key,assertions=checks[::-1]))
    assert ' or ' in resolved['TC005'][0]['target']
    assert all('assertions' not in c for c in rows)
