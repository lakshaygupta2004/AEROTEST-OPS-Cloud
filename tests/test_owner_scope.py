"""Offline, ephemeral loopback app; no providers, user database, or real credentials."""
import json
import os
import secrets
import sqlite3
import sys
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright, expect
from isolated_host import app  # Initialize only the isolated host database.
from backend import automation as auto, db, execution, scope_vault
from backend.target_scope import SCOPED_CHROMIUM_ARGS, ScopeError, install_guard, owner_scope


def rule(path, resource='document', method='GET'):
    return dict(path=path,method=method,resource=resource)


@pytest.fixture
def site():
    hits = []
    bearer, session = secrets.token_urlsafe(28), secrets.token_urlsafe(24)
    js = '''document.querySelector('#login').onclick=async()=>{let r=await fetch('/login',{method:'POST'}); if(r.ok) document.querySelector('#state').textContent=(await (await fetch('/private')).json()).message};
    document.querySelector('#modal').onclick=()=>document.querySelector('dialog').showModal();
    document.querySelector('#dismiss').onclick=()=>document.querySelector('dialog').close();
    document.querySelector('#confirm').onclick=()=>{if(!confirm('Fixture confirmation')) document.querySelector('#state').textContent='Dismissed'};'''
    html = '''<link rel="stylesheet" href="/site.css"><button id="login">Sign in</button><output id="state">Ready</output><button id="modal">Details</button><dialog id="info"><button id="dismiss">Close</button></dialog><button id="confirm">Confirm</button><a href="/popup" target="_blank" id="pop">Open</a><script src="/site.js"></script>'''
    class App(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            hits.append((self.command,self.path))
            pages={'/start':('', '',302),'/blocked-redirect':('', '',302),'/home':(html,'text/html',200),'/popup':('<iframe id="frame" src="/inside"></iframe>','text/html',200),'/inside':('Frame ready','text/html',200),'/site.css':('output{color:green}','text/css',200),'/site.js':(js,'text/javascript',200),'/private':('{"message":"Signed in"}','application/json',200 if self.headers.get('Cookie')=='session='+session else 403)}
            body,mime,status=pages.get(self.path,('Unavailable','text/html',404))
            self.send_response(status)
            self.send_header('Content-Type',mime)
            if status == 302:
                self.send_header('Location','/home' if self.path=='/start' else '/unlisted')
            self.end_headers()
            self.wfile.write(body.encode())

        def do_POST(self):
            hits.append((self.command,self.path))
            ok=self.path=='/login' and self.headers.get('Authorization')=='Bearer '+bearer
            self.send_response(204 if ok else 403)
            if ok:
                self.send_header('Set-Cookie','session='+session+'; HttpOnly')
            self.end_headers()
    server=ThreadingHTTPServer(('127.0.0.1',0), App)
    worker=threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    url=f'http://127.0.0.1:{server.server_port}/start'
    policy={'routes':[rule(x) for x in ('/start','/home','/popup','/inside')]+[rule('/site.css','stylesheet'),rule('/site.js','script')]}
    try:
        yield url, policy, hits, bearer, session
    finally:
        server.shutdown()
        server.server_close()
        worker.join(2)


def test_owner_policy_denials(site):
    entry,policy,*_=site
    assert owner_scope(entry,None) is None
    assert owner_scope(entry,json.dumps({entry:policy})) == policy
    for extra in (rule('/wild/*'),rule('/x?y=z'),rule('/x','socket'),rule('/x',method='DELETE'),rule('/x','script','POST'),rule('/a/../b'),rule('/start')):
        with pytest.raises(ScopeError):
            owner_scope(entry,json.dumps({entry:{'routes':policy['routes']+[extra]}}))
    other='http://localhost:8123/start'
    with pytest.raises(ScopeError):
        owner_scope(other,json.dumps({other:policy}))
    with pytest.raises(ScopeError):
        owner_scope(entry,'{')


def test_default_and_scoped_negative_requests(site):
    entry,policy,hits,*_=site
    with sync_playwright() as pw:
        b=pw.chromium.launch(env=auto.safe_env(),args=SCOPED_CHROMIUM_ARGS)
        ctx=b.new_context(service_workers='block')
        install_guard(ctx,entry)
        with pytest.raises(Exception):
            ctx.new_page().goto(entry)
        assert hits == [('GET','/start')]
        ctx.close()
        ctx=b.new_context(service_workers='block')
        policy['routes'].append(rule('/blocked-redirect'))
        install_guard(ctx,entry,policy)
        p=ctx.new_page()
        p.goto(entry.replace('/start','/home'))
        expect(p.locator('#state')).to_have_css('color','rgb(0, 128, 0)')
        for path,method in (('/unlisted','GET'),('/home','POST'),('/site.js','GET')):
            assert not p.evaluate('async ([u,m])=>{try {return (await fetch(u,{method:m})).ok} catch {return false}}',[path,method])
        with pytest.raises(Exception):
            p.goto(entry.replace('/start','/blocked-redirect'))
        assert not any(path == '/unlisted' or method=='POST' for method,path in hits)
        assert hits.count(('GET','/site.js'))==1
        b.close()


def action(selector,operation,value='-'):
    return dict(selector=selector,operation=operation,value=value)


def project(entry,policy,engine,actions):
    r={'inputs':{'confirmed':True,'url':entry,'engine':engine,'website_id':'1'*32},'config':{'screenshots':'off','timeout':5},'documents':{'body':{'cases':[{'id':'Smoke','expected':actions[-1]['value']}]}}}
    plan={'tests':[{'id':'Smoke','actions':actions}]}
    with patch.dict(os.environ,{'AEROTEST_TARGETS':entry,'AEROTEST_OWNER_SCOPES':json.dumps({entry:policy})}):
        dom=auto.inspect(r)
        files=auto.project(r,plan,dom)['files']
        files['config.json']=json.dumps(auto.config(r))
    return files


def run_project(files,cmd,value=None,session=None):
    with TemporaryDirectory(dir=db.ROOT) as directory:
        folder=Path(directory)
        auto.write_files(files,folder)
        lines=list(execution.stream(cmd,folder,threading.Event(),110, vault_value=value))
        assert lines[-1] == 0, [x[:230] for x in lines if isinstance(x,str) and ('ERROR' in x or 'failed' in x or 'Exception' in x)][:10]
        assert any('"passed"' in line for line in lines if isinstance(line,str))
        if value:
            assert not list(folder.glob('*.png')) and not any(isinstance(x,str) and (value in x or session in x or x.startswith('STUDIO ')) for x in lines)
            assert not any(s.encode() in p.read_bytes() for p in folder.rglob('*') if p.is_file() for s in (value,session))


def test_python_vault_redirect_modal_popup_frame(site):
    entry,policy,hits,bearer,session=site
    policy.update(login={'path':'/login','website_id':'1'*32,'credential_ref':'2'*32})
    policy['routes'] += [rule('/login','fetch','POST'),rule('/private','fetch')]
    actions=[action('#login','click'),action('#state','expect_text','Ready'),action('#login','vault_login'),action('#state','expect_text','Signed in'),action('#confirm','click_dismiss'),action('#state','expect_text','Dismissed'),action('#modal','click'),action('#info','expect_text','Close'),action('#dismiss','click'),action('#pop','click_popup'),action('#frame','frame_expect_text','Frame ready')]
    files=project(entry,policy,'python',actions)
    assert not any(bearer in v or session in v for v in files.values())
    assert not any(m=='POST' for m,p in hits)
    config=json.loads(files['config.json'])
    files['config.json']=json.dumps({**config,'screenshots':'steps'})
    run_project(files,[sys.executable,'-I','-m','pytest','-q','-s','--tb=no','-p','no:cacheprovider','--alluredir=allure-results','test_run.py'],bearer,session)
    assert hits.count(('POST','/login'))==1 and hits.count(('GET','/private'))==1


def test_java_redirect_popup_frame(site):
    entry,policy,hits,*_=site
    files=project(entry,policy,'java',[action('#pop','click_popup'),action('#frame','frame_expect_text','Frame ready')])
    drivers=sorted((db.ROOT/'data/selenium/chromedriver/win64').glob('*/chromedriver.exe'))
    if not drivers or not Path(db.MAVEN).is_file():
        pytest.skip('Matching local Maven/ChromeDriver prerequisites unavailable')
    run_project(files,auto.maven('-o','-Dstudio=true','-Dwebdriver.chrome.driver='+str(drivers[-1]),'-Dtest=ScenarioTest#case_Smoke','-Dshots=off','test'))


def test_owner_scope_is_revision_bound_and_engine_limited(site):
    entry,policy,*_=site
    r={'inputs':{'confirmed':True,'url':entry,'engine':'python'},'config':{},'documents':{'body':{'cases':[{'id':'Smoke','expected':'Ready'}]}}}
    plan={'tests':[{'id':'Smoke','actions':[action('#state','expect_text','Ready')]}]}
    dom=[{'selector':'#state','role':'output'}]
    with patch.dict(os.environ,{'AEROTEST_TARGETS':entry,'AEROTEST_OWNER_SCOPES':json.dumps({entry:policy})}):
        r['automation']={'body':auto.project(r,plan,dom)}
        auto.verify(r)
        policy['routes'].append(rule('/other'))
        os.environ['AEROTEST_OWNER_SCOPES']=json.dumps({entry:policy})
        with pytest.raises(db.Problem,match='Regenerate'):
            auto.verify(r)
        r['config']={'browser':'firefox'}
        with pytest.raises(db.Problem,match='Chromium'):
            auto.config(r)
        r['inputs']['confirmed']=False
        with pytest.raises(db.Problem,match='Confirm'):
            auto.project(r,plan,dom)
        os.environ['AEROTEST_TARGETS']=''
        with pytest.raises(db.Problem,match='exact'):
            auto.approved_scope(r)


def test_model_context_and_minimal_vault_selection():
    from backend import intelligence
    from backend.target_scope import needs_vault
    ref=secrets.token_hex(16)
    tests=[{'id':'Login','only_browsers':['chromium'],'actions':[action('#login','vault_login')]},{'id':'Public','actions':[action('#out','expect_text','Ready')]}]
    assert needs_vault(tests,['Login'],'chromium')
    assert not needs_vault(tests,['Public'],'chromium') and not needs_vault(tests,['Login'],'firefox')
    r={'chat':[],'usage':[{'model':'fixture','total':0}],'automation':{'revision':2,'hash':'fixture','body':{'files':{'owner-scope.json':json.dumps({'credential_ref':ref})}}}}
    with patch.object(intelligence,'ask',return_value={'content':'Local check'}) as ask, patch.object(intelligence,'save'):
        intelligence.chat(r,{'message':'Check approved scope','context_chips':['automation']})
        evidence=ask.call_args.args[3]
        assert ref not in json.dumps(evidence) and evidence['context']['automation']=={'revision':2,'hash':'fixture'}


def test_profile_picker_requires_reconfirmation(site):
    from werkzeug.serving import WSGIRequestHandler, make_server
    from backend.intelligence import Inputs
    entry=site[0]
    web='1'*32
    class Quiet(WSGIRequestHandler):
        def log(self,*args):
            pass
    with TemporaryDirectory(dir=db.ROOT) as work, patch.multiple(db,DB=Path(work)/'ui.sqlite',FILES=Path(work)/'artifacts',AGENT_LOGS=Path(work)/'agent-logs'),patch.dict(os.environ,{'AEROTEST_TARGETS':entry}):
        db.initialize()
        with db.connection() as conn:
            conn.execute('INSERT INTO profiles VALUES(?,?,?)',(web,'websites',json.dumps(dict(id=web,name='Synthetic profile',url=entry))))
        record=db.new_run('Synthetic profile test',Inputs(url=entry,confirmed=True).model_dump())
        server=make_server('127.0.0.1',0,app,threaded=True,request_handler=Quiet)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(env=auto.safe_env())
                p=browser.new_page()
                p.goto(f'http://127.0.0.1:{server.server_port}/live')
                p.click('[data-side-nav="agent01"]')
                p.select_option('#run-profile',web)
                expect(p.locator('#confirm-url')).not_to_be_checked()
                expect(p.locator('#url')).to_have_value(entry)
                p.check('#confirm-url')
                with p.expect_response('**/inputs') as response:
                    p.click('#inputs')
                assert response.value.ok
                assert db.read(record['run_id'])['inputs']['website_id']==web
                expect(p.locator('#run-profile')).to_have_value(web)
                p.fill('#url',entry+'/other')
                expect(p.locator('#run-profile')).to_have_value('')
                expect(p.locator('#confirm-url')).not_to_be_checked()
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)


def test_vault_site_binding_and_gate(site):
    entry,policy,_,bearer,_=site
    ref,web='2'*32,'1'*32
    login={'login':{'website_id':web,'credential_ref':ref,'path':'/login'}}
    key=Fernet.generate_key()
    database=sqlite3.connect(':memory:')
    database.execute('CREATE TABLE profiles(id,kind,body)')
    database.executemany('INSERT INTO profiles VALUES (?,?,?)',[(ref,'credentials',json.dumps(dict(website_id=web,cipher=Fernet(key).encrypt(bearer.encode()).decode()))),(web,'websites',json.dumps(dict(url=entry)))])
    @contextmanager
    def connection():
        yield database
    r={'inputs':{'website_id':web,'url':entry},'agents':{f'agent0{i}':{'status':'completed'} for i in (1,2,3)},'story':{'body':{'acceptance':['Synthetic login']}},'approvals':{}}
    for kind,body in (('documents',{'cases':[{'requirement':'Synthetic login'}]}),('automation',{'files':{'owner-scope.json':json.dumps(login)}})):
        digest=db.digest([1,body,r['inputs']])
        r[kind]={'body':body,'revision':1,'hash':digest}
        r['approvals'][kind]={'status':'approved','revision':1,'hash':digest}
    try:
        with patch.object(db,'connection',connection),patch.dict(os.environ,{'AEROTEST_VAULT_KEY':key.decode()}):
            assert scope_vault.resolve(r,login)==bearer
            with pytest.raises(db.Problem,match='website mismatch'):
                scope_vault.resolve(r,{'login':{**login['login'],'website_id':'3'*32}})
            r['approvals']['automation']['status']='pending'
            with pytest.raises(db.Problem,match='Approve current automation'):
                scope_vault.resolve(r,login)
    finally:
        database.close()
