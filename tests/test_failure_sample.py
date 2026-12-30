import json,threading,os
from unittest.mock import patch
from flask import Flask
from werkzeug.serving import make_server
import pytest
from backend import automation as auto,execution as ex,db,agentlog

@pytest.mark.parametrize("engine",["python","java"])
def test_failure_sample(engine,tmp_path,monkeypatch):
    site=Flask('signals')
    @site.get('/')
    def home():
        return '<output id="message">Pending</output><output id="empty"></output>'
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
    r=db.new_run('Signal',dict(url=url,confirmed=True,engine=engine,source_mode='prompt'))
    db.revise(r,'story',dict(acceptance=['status']))
    cases=[dict(id=k,expected=v,requirement='status',priority='P1',severity='S2',suite='Smoke',steps=['Verify'],title=k) for k,v in [('Mismatch','Done'),('NoMatch','Done'),('Control','Pending')]]
    db.revise(r,'documents',dict(cases=cases))
    dom=[dict(selector=s,role='output',type='output',enabled=True) for s in ['#message','#gone']]
    tests=[dict(id=c['id'],actions=[dict(selector='#gone' if c['id']=='NoMatch' else '#message',operation='expect_text',value=c['expected'])]) for c in cases]
    db.revise(r,'automation',auto.project(r,dict(tests=tests),dom))
    r['config']=dict(timeout=2,screenshots='failures',retries=0)
    maven=auto.maven
    monkeypatch.setattr(ex,'maven',lambda *a:maven('-o',*a))
    monkeypatch.setattr(auto,'maven',ex.maven)
    try:
        with patch.object(agentlog,'record'),patch.object(ex,'ask',side_effect=AssertionError):
            ex.execute(r,dict(scope='all'),threading.Event())
            ex.triage(r)
        a=r['attempts'][0]
        assert a['results']['Control']['status']=='passed'
        for key,count,text in [('Mismatch',1,'Pending'),('NoMatch',0,None)]:
            diag=a['results'][key]['diagnostic']
            assert diag['step']==1 and diag['operation']=='expect_text'
            assert diag['match_count']==count and diag['observed']==text and diag['expected']=='Done'
            assert diag['timeout_ms']==2000 and diag['timed_out'] is True
            assert diag['locator']==('#message' if count else '#gone')
            assert (db.FILES/r['run_id']/a['id']/diag['screenshot']).is_file()
        assert [d['suggestion']['category'] for d in r['defects']]==['Uncertain finding','Locator failure']
    finally:
        server.shutdown()
        server.server_close()
