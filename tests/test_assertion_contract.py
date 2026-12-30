import json,pytest,copy
from unittest.mock import patch
from backend import automation,assertions,api,execution,db

def test_business_contract(monkeypatch):
    url='http://127.0.0.1:5019/'
    monkeypatch.setenv('AEROTEST_TARGETS',url)
    monkeypatch.delenv('AEROTEST_OWNER_SCOPES',raising=False)
    case=dict(id='A',expected='The system accepts the submission.')
    r=dict(inputs=dict(engine='python',url=url),documents=dict(body=dict(cases=[case])))
    action=dict(selector='#status',operation='expect_text',value=case['expected'])
    plan=dict(tests=[dict(id='A',actions=[action])])
    dom=[dict(selector='#status')]
    with patch.object(automation.intelligence,'ask',return_value=copy.deepcopy(plan)) as ask, patch.object(automation,'inspect',return_value=dom):
        with pytest.raises(db.Problem):automation.generate(r)
        ask.assert_not_called()
        case['expected']+='\nUI text = "Saved"'
        with pytest.raises(db.Problem):automation.validate(r,plan,dom)
        assert json.loads(automation.generate(r)['files']['bindings.json'])['tests'][0]['actions'][0]['value']=='Saved'
    for value in ['UI text = ""','UI text = sorry','UI text = "a"\nUI text = "b"']:
        with pytest.raises(db.Problem):assertions.literal(value)

def attempt():
    act=dict(operation='expect_text',selector='#status',value='Saved')
    diag=dict(operation='expect_text',locator='#status',match_count=1,expected='Saved',observed='Pending',step=1)
    return dict(id='one',hash='same',config={'timeout':5},frames=[],cases=[dict(id=k,expected='Saved') for k in ('A','B')],
                bindings={k:[act] for k in ('A','B')},results={k:dict(step=1,retry=0,status='failed',diagnostic=dict(diag)) for k in ('A','B')})

def test_no_history_invention(monkeypatch):
    a=attempt()
    run=dict(attempts=[a])
    monkeypatch.setenv('OPENAI_API_KEY','isolated')
    with patch.object(execution,'ask',return_value=dict(category='Product defect',confidence=1,reason='multiple attempts')) as ask:
        for k in ('A','B'):
            analysis=assertions.analyze(a,k)
            assert analysis['related_cases']==['A','B'] and analysis['tries']==1
            outcome=execution.classify_failure(run,a,dict(test=k))
            assert outcome['category']=='Uncertain finding' and 'retries 0' in outcome['reason']
        ask.assert_not_called()
        a['results']['B']={'status':'passed'}
        run['attempts'].insert(0,dict(hash='same',results={'A':dict(status='passed')},status='completed'))
        result=execution.classify_failure(run,a,dict(test='A'))
        assert result['confidence']<=0.5 and 'multiple' not in result['reason']
        a['results']['A']['diagnostic']['observed']=None
        assert execution.classify_failure(run,a,dict(test='A'))['category']=='Uncertain finding'
        assert ask.call_count==1

def test_redaction_and_no_locator_guess():
    a=attempt()
    with patch.object(api,'eligible'),patch.object(api.ai,'ask') as ask,patch.object(automation,'inspect') as inspect:
        r=dict(attempts=[a],repairs=[],automation=dict(hash='same',body=dict(files={'bindings.json':'{}'})))
        with pytest.raises(db.Problem,match='No locator proposal'):api.repair(r,'propose',{})
        for k,res in a['results'].items():
            res.pop('diagnostic')
            res.update(test=k,sample=dict(count=1,observed='person@example.invalid'))
            assertions.attach(res,a)
            assert res['diagnostic']['observed'] is None and 'sample' not in res
        with pytest.raises(db.Problem,match='Insufficient'):api.repair(r,'propose',{})
        ask.assert_not_called()
        inspect.assert_not_called()
