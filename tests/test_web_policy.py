import json,time,threading
import pytest
from flask import Flask,request
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
from backend import db,web_policy as wp,web_access as access,automation as auto

def policy():
    return dict(mode='local',reference='local-review',website_id='b'*32,expires=int(time.time()+300),
        limit=40,interval_ms=0,views={'/':'search'},controls={'search':['#term',['fill','press','return_tab']],
        'suggestion':['#hint',['wait_visible','expect_text']],'details':['a',['click_popup']],
        'sortRows':['#sort',['click']],'firstRow':['li:first-child',['expect_text']],'confirm':['button',['click']],'date':['#date',['fill']]},
        routes=[dict(method='GET',resource='document',path=x) for x in ('/','/view')]+[
        dict(method='GET',resource='script',path='/script.js'),
        dict(method='POST',resource='document',purpose='search',path='/find',trigger='confirm',format='form',
             bodies=[dict(term='sample',date='2027-01-01')])])

@pytest.mark.parametrize('path',['//x','/../a','/a?token=x','/a?q=x&q=y','/a?x=%0A','/a?x=%zz'])
def test_invalid_path(path):
    with pytest.raises(ValueError):wp.route_key(path)

def test_external_and_revisions(monkeypatch):
    url='https://example.test/'
    p=dict(policy(),mode='external_read_only',ip='127.0.0.1',interval_ms=600)
    with pytest.raises(ValueError):wp.check_policy(url,p)
    p['ip']='93.184.216.34'
    with pytest.raises(ValueError):wp.check_policy(url,p)
    p['routes'].pop()
    wp.check_policy(url,p)
    monkeypatch.setenv('AEROTEST_TARGETS',url)
    monkeypatch.setenv('AEROTEST_OWNER_SCOPES',json.dumps({url:p}))
    monkeypatch.delenv('AEROTEST_EXTERNAL_APPROVALS',raising=False)
    r=dict(inputs=dict(confirmed=True,url=url,scope_digest=db.digest(p),website_id=p['website_id']))
    with pytest.raises(db.Problem):access.consent(r)
    monkeypatch.setenv('AEROTEST_EXTERNAL_APPROVALS',db.digest(p))
    assert access.consent(r)==p
    r['inputs']['scope_digest']='c'*64
    with pytest.raises(db.Problem):access.consent(r)

def test_tabs_async_form_and_denials():
    site=Flask('review')
    hits=[]
    @site.before_request
    def count():hits.append(request.path)
    @site.get('/')
    def index():
        return """<script defer src="/script.js"></script><form method="post" action="/find">
          <input name="term" id="term"><input type="date" name="date" id="date"><button>Find</button></form>
          <ul id="items"><li>Beta</li><li>Alpha</li></ul><input type="button" id="sort" value="Sort"><a target="_blank" href="/view">Open</a><output hidden id="hint"></output>"""
    @site.get('/script.js')
    def script():
        return "sort.onclick=()=>items.prepend(items.lastChild);term.oninput=()=>setTimeout(()=>{hint.hidden=false;hint.textContent=term.value},120)",200,{'Content-Type':'application/javascript'}
    @site.get('/view')
    def view():return '<output id="hint">Details</output>'
    @site.post('/find')
    def find():return '<output id="hint">Ready</output>',303,{'Location':'/view'}
    server=make_server('127.0.0.1',0,site,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    entry=f'http://127.0.0.1:{server.server_port}/'
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch(env=auto.safe_env(),args=auto.SCOPED_CHROMIUM_ARGS)
            for term in ['sample','changed']:
                ctx=b.new_context(service_workers='block')
                relay=wp.web_guard(ctx,entry,policy())
                page=ctx.new_page()
                page.goto(entry)
                def act(alias,op,value='-'):
                    nonlocal page
                    page=wp.controlled_action(relay,page,dict(selector=alias,operation=op,value=value),4000)
                act('sortRows','click')
                act('firstRow','expect_text','Alpha')
                act('search','fill',term)
                act('search','press','ArrowDown')
                act('suggestion','wait_visible')
                act('suggestion','expect_text',term)
                act('details','click_popup')
                act('suggestion','expect_text','Details')
                act('search','return_tab')
                act('date','fill','2027-01-01')
                if term=='sample':
                    act('confirm','click')
                    act('suggestion','expect_text','Details')
                else:
                    try:act('confirm','click')
                    except Exception:pass
                    page.wait_for_timeout(200)
                    assert relay.block=='scope_denied'
                ctx.close()
            b.close()
        assert hits.count('/find')==1
    finally:server.shutdown()
