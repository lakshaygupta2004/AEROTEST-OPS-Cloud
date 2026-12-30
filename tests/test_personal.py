import base64,os,json,threading,time
from unittest.mock import patch
from email import policy
from email.parser import BytesParser
import pytest,requests
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
from isolated_host import app
from backend import personal_mail as m,db,automation,local_mcp,website_registry as registry

@pytest.fixture
def service(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB',tmp_path/'test.db')
    monkeypatch.setattr(db,'FILES',tmp_path/'files')
    db.initialize()
    r=db.new_run('Local review',dict(source_mode='prompt',engine='python',confirmed=False,prompt='Review'))
    import socket
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    monkeypatch.setattr(m,'URL',f'http://127.0.0.1:{port}/mcp')
    monkeypatch.setattr(m,'serve',lambda name,default,tools:local_mcp.serve(name,port,tools))
    server=m.start_mail()
    try:yield r
    finally:
        server.close()
        server.task_dispatcher.shutdown()
        for k in ('OUTLOOK_MCP_URL','OUTLOOK_MCP_TOKEN'):os.environ.pop(k,None)

def test_export(service):
    r=service
    r['attempts']=[dict(id='x',started=1,ended=5,results={'A':dict(status='passed'),'B':dict(status='failed')})]
    with requests.Session() as s:
        s.trust_env=False
        assert s.post(m.URL,json={},timeout=3).status_code==401
    for k,label in m.TITLES.items():
        msg=dict(template=k,recipient='reader@example.invalid',subject=label,body='<i>Example</i>')
        v=m.process('a',r,'preview',msg)
        assert '50.0%' in v['html'] and '&lt;i&gt;' in v['html'] and '4.00 s' in v['html']
        choice=dict(id=v['id'],approved=True)
        with pytest.raises(db.Problem):m.process('b',r,'export_eml',choice)
        with pytest.raises(db.Problem):m.process('a',r,'send_mail',choice)
        content=m.process('a',r,'export_eml',choice)
        mail=BytesParser(policy=policy.default).parsebytes(base64.b64decode(content['eml']))
        assert mail['X-Unsent']=='1' and mail['Subject']==label and mail.get_body(('html',))
        with pytest.raises(db.Problem):m.process('a',r,'export_eml',choice)
    assert len(m.process('a',r,'state',{})['history'])==len(m.TITLES)
    with pytest.raises(db.Problem):m.compose(r,dict(msg,recipient='two@example.invalid,three@example.invalid'))
    with pytest.raises(db.Problem):m.compose(r,dict(msg,subject='bad\r\nBcc: a'))

def test_browser(service):
    server=make_server('127.0.0.1',0,app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    host='http://127.0.0.1:'+str(server.server_port)
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch(env=automation.safe_env())
            pg=b.new_page(service_workers='block')
            pg.route('**/*',lambda rt:rt.continue_() if rt.request.url.startswith(host+'/') else rt.abort())
            pg.set_default_timeout(12000)
            pg.goto(host+'/live#email')
            expect(pg.locator('#personal-template option')).to_have_count(10)
            pg.click('[data-side-nav="agent01"]')
            pg.on('dialog',lambda d:d.accept())
            for index in range(1,5):
                pg.select_option('#workflow-example',index=index)
                pg.click('#apply-example')
                assert 'authorized environment' in pg.input_value('#prompt')
            pg.click('[data-side-nav="connections"]')
            expect(pg.locator('#personal-template option')).to_have_count(10)
            pg.fill('#personal-to','reader@example.invalid')
            pg.select_option('#personal-template','daily')
            pg.click('#personal-preview')
            expect(pg.locator('#personal-summary')).to_contain_text('Daily testing summary')
            assert pg.locator('#send_mail').is_hidden()
            pg.fill('#personal-body','Changed')
            assert pg.locator('#personal-review').is_hidden()
            pg.click('#personal-preview')

            with pg.expect_download() as dl:pg.click('#export_eml')
            assert b'X-Unsent: 1' in dl.value.path().read_bytes()
            expect(pg.locator('#personal-events')).to_contain_text('eml exported')
            b.close()
    finally:server.shutdown()

def test_readonly_grant(tmp_path,monkeypatch):
    from test_web_policy import policy
    monkeypatch.setattr(db,'DB',tmp_path/'review.db')
    p=dict(policy(),mode='external_read_only',ip='93.184.216.34',interval_ms=2000)
    p['routes'].pop()
    rec=dict(url='https://example.test/',name='Review',revision=2,policy=p,local_grant=True)
    assert not registry.verified(rec)
    (tmp_path/'public-readonly.json').write_text(json.dumps({rec['url']:registry.fingerprint(rec)}))
    assert registry.verified(rec)
    p['limit']+=1
    assert not registry.verified(rec)

def test_sections(monkeypatch):
    monkeypatch.setenv('JIRA_PROJECT','QA')
    monkeypatch.setenv('JIRA_BASE_URL','https://example.invalid')
    with patch('backend.intelligence.jira',return_value=dict(key='QA-1',fields=dict(project=dict(key='QA'),issuetype=dict(name='Story'),updated='v1',description='Acceptance Criteria:\nTest A\nBusiness Rules:\nTest B'))):
        tools=local_mcp.jira_tools()
        assert tools['get_acceptance_criteria'][0]('QA-1')['text']=='Test A'
        assert tools['get_business_rules'][0]('QA-1')['text']=='Test B'
        with pytest.raises(db.Problem):tools['get_issue'][0]('OTHER-1')
