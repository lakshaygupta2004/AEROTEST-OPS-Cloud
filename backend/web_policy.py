"""Opt-in, exact-request browser policy. Shared verbatim with the reviewed Python project."""
import http.client
import ipaddress
import json
import re
import secrets
import ssl
import time
from http.cookies import SimpleCookie
from urllib.parse import parse_qsl, urlencode, urlsplit

MODES={'local':'Local Synthetic','external_read_only':'Authorized External Read-Only',
       'qa':'Authorized QA/Staging','authenticated':'Authorized Authenticated Testing'}
OPS={'assert_ui','click','fill','select','press','wait_visible','wait_enabled','expect_text','frame_expect_text',
     'click_popup','return_tab','click_accept','click_dismiss','vault_login'}
MIME={'stylesheet':('text/css',),'script':('text/javascript','application/javascript'),
      'image':('image/png','image/jpeg','image/webp','image/x-icon'),'document':('text/html',),
      'fetch':('application/json',),'xhr':('application/json',)}

def ensure(ok):
    if not ok:
        raise ValueError('Outside reviewed browser scope')

def unique_fields(items):
    ensure(len(items)==len(dict(items)))
    return dict(items)

def route_key(path):
    part,_,query=path.partition('?')
    ensure(len(path)<=1024 and re.fullmatch(r'/(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*/?)?',part))
    ensure(not query or (re.fullmatch(r'[A-Za-z0-9_.~%+=&-]+',query) and not re.search(r'%(?![A-Fa-f0-9]{2})',query)))
    for k,v in unique_fields(parse_qsl(query,keep_blank_values=True,strict_parsing=True,errors='strict')).items():
        ensure(re.fullmatch(r'[\w.-]{1,60}',k) and not re.search(r'(?i)token|secret|session|password|auth|signature|api.?key',k))
        ensure(not re.search(r'[\x00-\x1f\\/#]',v))
    return path

def check_policy(entry,p,*,draft=False):
    ensure(set(p)<={'mode','reference','expires','website_id','routes','controls','views','login','headers','ip','limit','interval_ms','scope_revision'})
    if 'scope_revision' in p:ensure(type(p['scope_revision']) is int and p['scope_revision']>0)
    parsed=urlsplit(entry)
    local=parsed.scheme=='http' and parsed.hostname in ('127.0.0.1','localhost')
    ensure(p['mode'] in MODES and ((draft and p['reference']=='') or re.fullmatch(r'[A-Za-z0-9._-]{1,80}',p['reference'])))
    ensure(type(p['expires']) is int and ((draft and p['expires']==0) or time.time()<p['expires']<253402300800))
    ensure(re.fullmatch('[a-f0-9]{32}',p['website_id']))
    ensure(not parsed.query and not parsed.fragment and not parsed.username and not parsed.password)
    if local:
        ensure(p['mode']!='external_read_only' and parsed.port and 1024<=parsed.port<=65535 and entry==f'http://{parsed.hostname}:{parsed.port}'+parsed.path)
    else:
        port_part=f':{parsed.port}' if parsed.port else ''
        ensure(p['mode']!='local' and parsed.scheme=='https' and entry=='https://'+parsed.hostname+port_part+parsed.path)
        ensure(not parsed.port or parsed.port==443 or 1024<=parsed.port<=65535)
        ensure(re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}',parsed.hostname))
        if not draft or p.get('ip'):
            ensure(isinstance(p.get('ip'),str))
            ip=ipaddress.IPv4Address(p['ip'])
            allow_internal=p['mode'] in ('qa','authenticated') and ip.is_private
            ensure((ip.is_global or allow_internal) and not ip.is_loopback and not ip.is_link_local and not ip.is_multicast and not ip.is_unspecified)
    ensure(type(p['limit']) is int and 1<=p['limit']<=(400 if local else 60))
    ensure(type(p['interval_ms']) is int and (0 if local else 500)<=p['interval_ms']<=5000)
    for key,value in p.get('headers',{}).items():
        ensure(re.fullmatch(r'X-[A-Za-z0-9-]+',key) and not re.search('(?i)auth|forward|method|host|token|secret|proxy|cookie|key|origin|rewrite|url',key))
        ensure(value=='1')
    ensure(1<=len(p['routes'])<=128 and 1<=len(p['controls'])<=200)
    selectors=set()
    for alias,(css,ops) in p['controls'].items():
        ensure(re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_]{0,55}',alias) and css not in selectors)
        ensure(isinstance(css,str) and 0<len(css)<=160 and not re.search(r'[\r\n<>]|>>|(?i:password|captcha|payment|checkout|purchase|place.order|add.to.cart|book.now|delete)',css))
        ensure(isinstance(ops,list) and ops and set(ops)<=OPS)
        selectors.add(css)
    seen=set()
    docs=set()
    login=p.get('login')
    ensure(('login' in p)==(p['mode']=='authenticated'))
    for rule in p['routes']:
        method=rule['method']
        path=route_key(rule['path'])
        kind=rule['resource']
        key=method,path,kind
        ensure(key not in seen and kind in MIME)
        seen.add(key)
        if method=='GET':
            ensure(set(rule)=={'method','path','resource'})
            if kind=='document':docs.add(path)
        else:
            ensure(method=='POST' and p['mode']!='external_read_only' and kind in ('document','fetch','xhr'))
            ensure(set(rule)=={'method','path','resource','purpose','trigger','format','bodies'})
            ensure(rule['format'] in ('form','json') and rule['purpose'] in ('login','logout','submit','search'))
            ensure(rule['trigger'] in p['controls'] and isinstance(rule['bodies'],list) and 1<=len(rule['bodies'])<=20)
            for body in rule['bodies']:
                ensure(isinstance(body,dict) and len(json.dumps(body))<=4096 and all(type(x) in (str,int,bool) for x in body.values()))
                ensure(not any(re.search('(?i)password|token|cookie|auth|secret|session|api.?key',k) for k in body))
            needed={'login':'vault_login','logout':'click','search':'click','submit':'click_accept'}[rule['purpose']]
            ensure(needed in p['controls'][rule['trigger']][1])
            if rule['purpose']=='login':
                ensure(login and path==login['path'] and rule['trigger']==login['submit'])
            elif rule['purpose']=='logout': ensure(login)
            elif rule['purpose']=='submit':
                ensure(local or p['mode']=='qa')
                ensure('click_accept' in p['controls'][rule['trigger']][1])
    ensure(parsed.path in docs and 1<=len(p['views'])<=20)
    for path,ready in p['views'].items():
        ensure(path in docs and ready in p['controls'])
    if login:
        ensure(set(login)=={'path','submit','credential_ref','fields','cookie','success'})
        ensure(re.fullmatch('[a-f0-9]{32}',login['credential_ref']) and re.fullmatch(r'[A-Za-z0-9_-]+',login['cookie']))
        ensure(login['success'] in docs and 'vault_login' in p['controls'][login['submit']][1])
        ensure(sum(r.get('purpose')=='login' for r in p['routes'])==1)
        ensure(len(login['fields'])==2 and len(set(login['fields'].values()))==2)
        for k,v in login['fields'].items():
            ensure(re.fullmatch(r'[\w.-]{1,64}',k) and isinstance(v,str) and 0<len(v)<=128)
    return p

def documents(url,policy):
    u=urlsplit(url)
    return [u.scheme+'://'+u.netloc+r['path'] for r in policy['routes'] if r['resource']=='document']

class WebRelay:
    def __init__(self,entry,policy,credential,discovery):
        self.policy=check_policy(entry,policy)
        self.permit=None
        if 'scope_revision' in policy:
            if __package__:
                from .website_registry import permit
                self.permit=permit(policy)
            else:
                import os
                from pathlib import Path
                self.permit=Path(os.environ.get('AEROTEST_SESSION_PERMIT',''))
            ensure(self.permit.is_file())
        u=urlsplit(entry)
        self.origin=u.scheme+'://'+u.netloc
        self.host,self.port=u.hostname,u.port
        self.entry=entry
        self.rules={(r['method'],self.origin+r['path'],r['resource']):r for r in policy['routes']}
        self.credential=credential
        self.session=None
        self.login=self.origin+policy['login']['path'] if 'login' in policy else None
        self.discovery=discovery
        self.remaining=policy['limit']
        self.last=0
        self.block=None
        self.interacted=False
        self.armed=None
        self.used=set()
        self.login_armed=False
        self.placeholders={}

    def arm(self,action):
        self.armed=None
        for r in self.rules.values():
            trigger=r.get('trigger')
            if trigger and self.policy['controls'][trigger][0]==action['selector']:
                allowed={'login':'vault_login','logout':'click','submit':'click_accept','search':'click'}
                if action['operation']==allowed[r['purpose']]:
                    self.armed=(trigger,time.monotonic()+8)

    def sign_in(self,page,timeout):
        spec=self.policy['login']
        ensure(page.url==self.entry and not self.session and self.credential and self.login not in self.used)
        ensure(len(page.context.pages)==1)
        css=self.policy['controls'][spec['submit']][0]
        self.placeholders={name:secrets.token_hex(8) for name in spec['fields']}
        for name,selector in spec['fields'].items():
            page.locator(selector).fill(self.placeholders[name],timeout=timeout)
        self.arm(dict(operation='vault_login',selector=css))
        self.login_armed=True
        try:
            page.locator(css).click(timeout=timeout)
            page.wait_for_url(self.origin+spec['success'],timeout=timeout)
            ensure(self.session and not self.block)
        finally:
            self.login_armed=False
            self.placeholders.clear()

    def encode(self,q,rule):
        ensure(self.armed and self.armed[0]==rule['trigger'] and self.armed[1]>=time.monotonic())
        self.armed=None
        purpose=rule['purpose']
        ensure(not self.discovery or purpose=='login')
        ensure(q.frame==q.frame.page.main_frame and ('GET',q.frame.url,'document') in self.rules)
        ensure(q.headers.get('origin')==self.origin)
        raw=q.post_data_buffer or b''
        ensure(len(raw)<=16384)
        fmt=rule['format']
        mime='application/json' if fmt=='json' else 'application/x-www-form-urlencoded'
        ensure(q.headers.get('content-type','').split(';')[0]==mime)
        data=json.loads(raw,object_pairs_hook=unique_fields) if fmt=='json' else unique_fields(parse_qsl(raw.decode(),keep_blank_values=True,strict_parsing=True))
        ensure(isinstance(data,dict))
        if purpose=='login':
            ensure(q.frame.url==self.entry and self.login_armed and q.url==self.login and not self.session)
            ensure(self.credential and self.placeholders and all(data.pop(k)==v for k,v in self.placeholders.items()))
        if purpose in ('login','submit','logout'):
            ensure(q.url not in self.used)
            self.used.add(q.url)
        ensure(any(json.dumps(data,sort_keys=True)==json.dumps(candidate,sort_keys=True) for candidate in rule['bodies']))
        if purpose=='login':
            secrets_map=json.loads(self.credential)
            ensure(set(secrets_map)==set(self.placeholders) and all(isinstance(s,str) and s for s in secrets_map.values()))
            data.update(secrets_map)
        return mime,(json.dumps(data) if fmt=='json' else urlencode(data)).encode()

    def handle(self,route):
        try:
            self.forward(route)
        except (ssl.SSLError, OSError) as exc:
            q = route.request
            direct = self.policy['reference']=='DIRECT-READ-ONLY' and self.policy['mode']=='external_read_only'
            if direct and q.method=='GET' and q.resource_type in ('stylesheet','image') and not isinstance(exc, ssl.SSLError):
                try: route.abort()
                except Exception: pass
                return
            self.block=self.block or ('tls' if isinstance(exc, ssl.SSLError) else 'network')
            try: route.abort()
            except Exception: pass
        except Exception:
            self.block=self.block or 'scope_denied'
            try: route.abort()
            except Exception: pass

    def forward(self,route):
        q=route.request
        # ChromeDriver can classify a favicon as 'other'. Deny locally without forwarding it.
        if q.resource_type=='other' and q.method=='GET' and ('GET',q.url,'image') in self.rules:
            return route.abort()
        rule=self.rules.get((q.method,q.url,q.resource_type))
        direct = self.policy['reference']=='DIRECT-READ-ONLY' and self.policy['mode']=='external_read_only'
        # Deny background API reads locally during initial rendering. After any
        # interaction an unreviewed data dependency must fail the test.
        if (direct and not rule and not self.interacted and q.method == 'GET'
                and q.resource_type in ('xhr','fetch') and not q.redirected_from):
            return route.abort()
        if direct and not rule and q.method=='GET' and q.resource_type in ('image','stylesheet','script','font','other'):
            return route.abort()
        ensure(not self.block and rule and not q.redirected_from and self.remaining>0)
        ensure(time.time()<self.policy['expires'])
        self.remaining-=1
        headers={'Accept-Encoding':'identity','Cache-Control':'no-store','User-Agent':'AEROTEST-OPS approved browser check'}
        if direct:
            headers['User-Agent']='AEROTEST-OPS'
        payload=None
        if q.method=='POST':
            headers['Content-Type'],payload=self.encode(q,rule)
            headers.update(self.policy.get('headers',{}))
            headers['Origin']=self.origin
        else:ensure(not q.post_data_buffer)
        if self.session:headers['Cookie']=self.session
        time.sleep(max(0,self.last+self.policy['interval_ms']/1000-time.monotonic()))
        ensure(time.time()<self.policy['expires'])
        if self.permit is not None and not self.permit.is_file():
            self.block='authorization_revoked'
            raise ValueError()
        self.last=time.monotonic()
        def _open_conn():
            c = http.client.HTTPConnection(self.host,self.port,timeout=15)
            if self.origin.startswith('https:'):
                c = http.client.HTTPSConnection(self.host,self.port or 443,timeout=15,context=ssl.create_default_context())
                # Connect only to an explicitly approved IP address. Keep TLS hostname verification.
                import socket
                target_port=self.port or 443
                c._create_connection=lambda addr,timeout,source_address:socket.create_connection((self.policy['ip'],target_port),timeout,source_address)
            return c
        conn = _open_conn()
        try:
            for attempt in range(3):
                try:
                    conn.request(q.method,rule['path'],body=payload,headers=headers)
                    response=conn.getresponse()
                    break
                except (http.client.RemoteDisconnected, ConnectionResetError, TimeoutError):
                    if q.method != 'GET' or attempt == 2:
                        raise
                    conn.close()
                    time.sleep(0.5 * (attempt + 1))
                    conn = _open_conn()
            status=response.status
            if direct and 300<=status<400:
                self.block='redirect'
                raise ValueError()
            if direct and status==401:
                self.block='login_denied'
                raise ValueError()
            if status in (403,407,429,451) or status>=500:
                self.block='rate_limited' if status==429 else 'access_denied' if status<500 else 'service_unavailable'
                raise ValueError()
            mime=response.getheader('Content-Type','').split(';')[0]
            body=response.read(2097153)
            ensure(len(body)<=2097152 and not response.getheader('Content-Encoding'))
            if mime=='text/html':
                stripped=re.sub(rb'(?is)<(script|style)\b[^>]*>.*?</\1>',b' ',body)
                if (re.search(rb'(?i)g-recaptcha|h-captcha|cf-turnstile|recaptcha/api\.js|challenges\.cloudflare\.com/turnstile',body)
                        or re.search(rb'(?i)captcha|verify you are human|multi.factor authentication|one.time (code|password)|access denied',stripped)):
                    self.block='challenge'
                    raise ValueError()
            current=self.session
            if status==401:
                self.session=None
                self.block='session_expired' if current else 'login_denied'
            if rule.get('purpose')=='login':
                if status not in (200,204,302,303):
                    self.block='login_denied'
                    raise ValueError()
                cookies=SimpleCookie()
                for value in response.headers.get_all('Set-Cookie',[]):cookies.load(value)
                name=self.policy['login']['cookie']
                item=cookies[name]
                ensure(item['httponly'] and not item['domain'] and item['path']=='/' and (self.port or item['secure']))
                ensure(re.fullmatch(r'[A-Za-z0-9_.~=-]{12,1024}',item.value))
                self.session=name+'='+item.value
            if rule.get('purpose')=='logout':self.session=None
            if status in (301,302,303,307,308):
                dest=response.getheader('Location','')
                ensure(q.resource_type=='document' and ('GET',self.origin+dest,'document') in self.rules and (q.method=='GET' or status in (302,303)))
                import html
                body=('<meta http-equiv="refresh" content="0;url='+html.escape(dest,quote=True)+'">').encode()
                status,mime=200,'text/html'
            elif status==204:
                body,mime=b'','application/json'
            else:ensure(mime in MIME[q.resource_type])
            for cookie in [current,self.session]:
                if cookie:ensure(cookie.partition('=')[2].encode() not in body)
            if self.credential:
                for value in json.loads(self.credential).values():
                    if value.encode() in body:
                        ensure(mime in ('text/html','application/json'))
                        body=body.replace(value.encode(),b'[masked]')
            csp="default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-src 'self'; form-action 'self'; base-uri 'none'; object-src 'none'; worker-src 'none'"
            if response.getheader('Content-Security-Policy'):csp+=', '+response.getheader('Content-Security-Policy')
            route.fulfill(status=status,headers={'Content-Type':mime+'; charset=utf-8' if not mime.startswith('image/') else mime,'Cache-Control':'no-store','Content-Security-Policy':csp,'Referrer-Policy':'same-origin'},body=body)
        finally:
            conn.close()

def web_guard(context,entry,policy,credential=None,discovery=False):
    relay=WebRelay(entry,policy,credential,discovery)
    context.route_web_socket('**/*',lambda ws:ws.close())
    context.set_offline(True)
    context.route('**/*',relay.handle)
    return relay

def controlled_action(relay,page,action,timeout):
    """No scripting surface in a test plan. All locators originate in the owner manifest."""
    op=action['operation']
    css,ops=relay.policy['controls'][action['selector']]
    ensure(op in ops and not relay.block)
    allowed={relay.origin+r['path'] for r in relay.rules.values() if r['resource']=='document'}
    if op=='return_tab':
        ensure(len(page.context.pages)>1 and page.url in allowed)
        page.close()
        page=page.context.pages[-1]
        page.bring_to_front()
    if page.url not in allowed:
        page.wait_for_url(lambda url:url in allowed,timeout=timeout)
    ensure(page.url in allowed and not relay.block)
    if op=='vault_login':
        relay.sign_in(page,timeout)
        return page
    locator=page.locator(css)
    relay.armed=None
    if op in ('fill','click','select','press'):
        relay.interacted=True
    if op=='click':relay.arm(dict(action,selector=css))
    value=action['value']
    # Playwright actions and assertions use strict, retrying locators across navigation.
    if op=='assert_ui':
        relay.assert_reviewed(page,css,action,timeout,allowed)
    elif op=='click':locator.click(timeout=timeout)
    elif op=='fill':locator.fill(value,timeout=timeout)
    elif op=='select':locator.select_option(value=value,timeout=timeout)
    elif op=='press':
        ensure(value in ('Enter','ArrowDown','ArrowUp','Escape','Tab','Space'))
        locator.press(value,timeout=timeout)
    elif op=='click_popup':
        with page.expect_popup(timeout=timeout) as popup:locator.click(timeout=timeout)
        page=popup.value
        page.wait_for_url(lambda url:url in allowed,timeout=timeout)
    elif op in ('click_dismiss','click_accept'):
        handled=[]
        def dialog(d):
            approved=d.type=='confirm' and op=='click_accept' and d.message==value
            handled.append(approved or (op=='click_dismiss' and d.type in ('confirm','alert')))
            if approved:
                relay.arm(dict(action,selector=css))
                d.accept()
            else:d.dismiss()
        page.once('dialog',dialog)
        try:
            locator.click(timeout=timeout)
            ensure(handled==[True])
        finally:
            if not handled: page.remove_listener('dialog',dialog)
    elif op=='frame_expect_text':
        from playwright.sync_api import expect
        frame=locator.element_handle(timeout=timeout).content_frame()
        ensure(frame is not None)
        frame.wait_for_url(lambda url:url in allowed,timeout=timeout)
        expect(frame.locator('body')).to_have_text(value,timeout=timeout)
    elif op in ('return_tab','wait_visible','wait_enabled','expect_text'):
        from playwright.sync_api import expect
        if op=='expect_text':expect(locator).to_have_text(value,timeout=timeout)
        elif op=='wait_enabled':expect(locator).to_be_enabled(timeout=timeout)
        else:expect(locator).to_be_visible(timeout=timeout)
    else:raise ValueError()
    ensure(not relay.block)
    return page
