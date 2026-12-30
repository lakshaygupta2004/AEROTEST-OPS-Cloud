"""Offline scope lifecycle and Live verification. All signing material is ephemeral."""
import base64,datetime,threading
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from playwright.sync_api import sync_playwright,expect
from werkzeug.serving import make_server
from isolated_host import app
from backend import db,web_access,website_registry as registry,automation as auto
from test_web_policy import policy

@pytest.fixture
def isolated(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB',tmp_path/'profiles.sqlite')
    monkeypatch.setattr(db,'FILES',tmp_path/'files')
    monkeypatch.setenv('AEROTEST_TARGETS','')
    monkeypatch.delenv('AEROTEST_OWNER_SCOPES',raising=False)
    db.initialize()
    yield

def test_review_lifecycle(isolated):
    url='http://127.0.0.1:5187/'
    reg=registry.update(dict(action='register',name='Offline',url=url))
    with pytest.raises(db.Problem):db.target(url)
    site=reg['policy']['website_id']
    p=dict(policy(),website_id=site)
    def update(action,record,**kwargs):
        return registry.update(dict(action=action,website_id=site,approval=record['approval'],**kwargs))
    reviewed=update('save',reg,policy=p)
    key=Ed25519PrivateKey.generate()
    signature=base64.b64encode(key.sign(reviewed['approval'].encode())).decode()
    with pytest.raises(db.Problem):update('activate',reviewed,signature=signature)
    (db.DB.parent/'website-owner.pub').write_bytes(key.public_key().public_bytes_raw())
    approved=update('activate',reviewed,signature=signature)
    assert approved['active']
    current=dict(p,scope_revision=approved['revision'])
    r=dict(inputs=dict(url=url,website_id=site,confirmed=False,scope_digest=db.digest(current)))
    with pytest.raises(db.Problem):web_access.consent(r)
    r['inputs']['confirmed']=True
    assert web_access.consent(r)==current
    revoked=update('revoke',approved)
    with pytest.raises(db.Problem):web_access.consent(r)
    with pytest.raises(db.Problem):update('activate',revoked,signature=signature)
    with pytest.raises(db.Problem):update('save',reviewed,policy=p)

@pytest.mark.parametrize('url',['http://example.test/','https://user@example.test/','https://example.test/?x=a','https://example.test/../x','http://127.0.0.1:80/'])
def test_deny_entry(isolated,url):
    with pytest.raises(db.Problem):registry.update(dict(action='register',url=url,name='Test'))

def test_registration_browser(isolated):
    server=make_server('127.0.0.1',0,app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin='http://127.0.0.1:'+str(server.server_port)
    denied=[]
    errors=[]
    def intercept(route):
        if route.request.url.startswith(origin+'/'):route.continue_()
        else:
            denied.append(True)
            route.abort()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(env=auto.safe_env(),args=['--disable-background-networking'])
            page=browser.new_page(service_workers='block')
            page.route('**/*',intercept)
            page.on('pageerror',lambda e:errors.append(type(e).__name__))
            page.set_default_timeout(10000)
            page.goto(origin+'/live')
            page.click('[data-side-nav="websites"]')
            if not page.locator('#preset0').is_visible():
                page.click('#advanced-scope-settings summary')
            for i in range(3):
                page.click('#preset'+str(i))
                assert page.input_value('#scope-url').startswith('https://')
            page.fill('#scope-name','Example')
            page.fill('#scope-url','https://example.test/')
            page.click('#scope-register')
            expect(page.locator('#scope-mode')).to_have_value('external_read_only')
            page.fill('#scope-ref','isolated')
            page.fill('#scope-expiry',(datetime.datetime.now()+datetime.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'))
            page.fill('#scope-ip','93.184.216.34')
            page.fill('#rule1-ready','start')
            page.fill('#rule2-alias','start')
            page.fill('#rule2-css','main')
            page.check('#scope-controls input[value=wait_visible]')
            page.fill('#scope-limit','12')
            page.fill('#scope-delay','1800')
            with page.expect_response('**/website-scopes') as resp:
                page.click('#scope-save')
            assert resp.value.ok
            expect(page.locator('#scope-editor')).to_contain_text('Revision 1 / Inactive')
            expect(page.locator('#scope-activate')).to_be_disabled()
            assert page.input_value('#scope-limit')=='12'
            assert page.input_value('#scope-delay')=='1800'
            assert not errors and not denied
            with pytest.raises(db.Problem):db.target('https://example.test/')
            browser.close()
    finally:server.shutdown()


def test_relay_boundaries_and_rate(monkeypatch,tmp_path):
    from backend import web_policy as wp
    from types import SimpleNamespace
    from unittest.mock import Mock
    now=[100.]
    monkeypatch.setattr(wp.time,'monotonic',lambda:now[0])
    monkeypatch.setattr(wp.time,'sleep',lambda delta:now.__setitem__(0,now[0]+delta))
    url='http://127.0.0.1:5101/'
    sent=[]
    conn=Mock()
    conn.request.side_effect=lambda *args,**kw:sent.append(now[0])
    response=conn.getresponse.return_value
    response.status=200
    response.getheader.side_effect=lambda k,default=None:'text/html' if k=='Content-Type' else default
    response.read.return_value=b'<p>ok</p>'
    monkeypatch.setattr(wp.http.client,'HTTPConnection',lambda *a,**k:conn)
    def route(dest=url,method='GET'):
        return SimpleNamespace(request=SimpleNamespace(url=dest,method=method,resource_type='document',redirected_from=None,post_data_buffer=None),fulfill=Mock(),abort=Mock())
    p=dict(policy(),limit=2,interval_ms=700)
    for dest,method in [(url+'outside','GET'),(url+'?x=1','GET'),(url,'POST'),(url,'PUT'),(url.replace('5101','5102'),'GET'),(url.replace('127.0.0.1','localhost'),'GET')]:
        relay=wp.WebRelay(url,p,None,False)
        relay.handle(route(dest,method))
        assert relay.block=='scope_denied' and sent==[]
    relay=wp.WebRelay(url,p,None,False)
    for i in range(3):relay.handle(route())
    assert sent==pytest.approx([100,100.7]) and relay.block
    relay=wp.WebRelay(url,dict(p),None,False)
    relay.policy['expires']=1
    relay.handle(route())
    assert relay.block and len(sent)==2
    relay=wp.WebRelay(url,p,None,False)
    relay.permit=tmp_path/'revoked'
    relay.handle(route())
    assert relay.block=='authorization_revoked' and len(sent)==2
