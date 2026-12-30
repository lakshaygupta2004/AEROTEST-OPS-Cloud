"""Isolated engine parity for separately reviewed UI text."""
import json,threading
from unittest.mock import patch
from flask import Flask
from werkzeug.serving import make_server
import pytest
from backend import automation as auto,execution as ex,db,agentlog

@pytest.mark.parametrize('engine,bdd',[('python',False),('java',False),('java',True)])
def test_reviewed_output(engine,bdd,tmp_path,monkeypatch):
    site=Flask('signals')
    @site.get('/')
    def home():
        return '<output id="state">Your revision is ready now.</output>'
    server=make_server('127.0.0.1',0,site)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url=f'http://127.0.0.1:{server.server_port}/'
    monkeypatch.setenv('AEROTEST_TARGETS',url)
    monkeypatch.delenv('AEROTEST_OWNER_SCOPES',raising=False)
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    monkeypatch.setattr(db,'DB',tmp_path/'local.db')
    for mod in (db,auto,ex):
        monkeypatch.setattr(mod,'FILES',tmp_path/'files')
    db.initialize()
    r=db.new_run('Review',dict(url=url,confirmed=True,engine=engine,java_bdd=bdd,source_mode='prompt'))
    db.revise(r,'story',dict(acceptance=['status']))
    case=dict(id='Review',expected='The system confirms the task.',expected_ui_text='Your revision is ready now.',requirement='status',priority='P1',severity='S2',suite='Smoke',steps=['Verify'],title='Review')
    db.revise(r,'documents',dict(cases=[case]))
    plan=dict(tests=[dict(id='Review',actions=[dict(selector='#state',operation='expect_text',value=case['expected'])])])
    maven=auto.maven
    monkeypatch.setattr(ex,'maven',lambda *a:maven('-o',*a))
    monkeypatch.setattr(auto,'maven',ex.maven)
    try:
        with patch.object(auto.intelligence,'ask',return_value=plan) as ask:
            body=auto.generate(r)
        assert ask.call_args.args[3]['reviewed_literals']=={'Review':case['expected_ui_text']}
        assert json.loads(body['files']['bindings.json'])['tests'][0]['actions'][0]['value']==case['expected_ui_text']
        assert (auto.BDD_STEPS in body['files'])==bdd
        db.revise(r,'automation',body)
        r['config']=dict(timeout=3,screenshots='off',retries=0)
        with patch.object(agentlog,'record'):
            ex.execute(r,dict(scope='all'),threading.Event())
        assert r['attempts'][0]['results']['Review']['status']=='passed'
    finally:
        server.shutdown()
        server.server_close()
