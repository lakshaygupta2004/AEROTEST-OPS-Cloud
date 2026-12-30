"""Owner-defined synthetic HTTP routes. Also embedded in the reviewed Python runner."""
import html
import http.client
import json
import re
from urllib.parse import urlsplit


SCOPED_CHROMIUM_ARGS = ['--disable-background-networking', '--force-webrtc-ip-handling-policy=disable_non_proxied_udp',
                        '--proxy-server=http://relay.invalid:1', '--proxy-bypass-list=<-loopback>', '--host-resolver-rules=MAP * ~NOTFOUND']


class ScopeError(ValueError):
    def __init__(self):
        super().__init__('Invalid or unavailable synthetic site policy')


def _path(path):
    return isinstance(path, str) and len(path) <= 256 and re.fullmatch(r'/(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*/?)?', path)


def validated_scope(entry, policy):
    if not isinstance(policy, dict) or set(policy) not in ({'routes'}, {'routes', 'login'}):
        raise ScopeError()
    parsed = urlsplit(entry)
    if not re.fullmatch(r'http://127\.0\.0\.1:[1-9][0-9]{0,4}/[^?#]*', entry) or not _path(parsed.path) or not 1024 <= int(parsed.netloc.partition(':')[2]) <= 65535:
        raise ScopeError()
    routes = policy['routes']
    if not isinstance(routes, list) or not 1 <= len(routes) <= 40:
        raise ScopeError()
    seen = set()
    for rule in routes:
        if not isinstance(rule, dict) or set(rule) != {'path', 'method', 'resource'} or not _path(rule['path']):
            raise ScopeError()
        key = (rule['path'], rule['method'], rule['resource'])
        if key in seen or key[1] not in ('GET', 'POST') or key[2] not in ('document', 'stylesheet', 'script', 'image', 'fetch', 'xhr') or key[1] == 'POST' and key[2] not in ('fetch', 'xhr'):
            raise ScopeError()
        seen.add(key)
    if (parsed.path, 'GET', 'document') not in seen:
        raise ScopeError()
    if 'login' in policy:
        login = policy['login']
        if not isinstance(login, dict) or set(login) != {'path', 'website_id', 'credential_ref'} or not _path(login['path']) or not all(isinstance(login[k], str) and re.fullmatch('[a-f0-9]{32}', login[k]) for k in ('website_id','credential_ref')) or (login['path'], 'POST', 'fetch') not in seen or any(path == login['path'] and (method,resource) != ('POST','fetch') for path,method,resource in seen):
            raise ScopeError()
    return policy


def owner_scope(entry, raw):
    if raw is None:
        return None
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ScopeError()
        return result
    try:
        policies = json.loads(raw, object_pairs_hook=unique)
        if not isinstance(policies, dict):
            raise ScopeError()
        return validated_scope(entry, policies[entry]) if entry in policies else None
    except (TypeError, ValueError, KeyError):
        raise ScopeError() from None


def needs_vault(tests, selected, browser):
    return any(test['id'] in selected and (not test.get('only_browsers') or browser in test['only_browsers']) and
               any(action['operation'] == 'vault_login' for action in test['actions']) for test in tests)


def scoped_documents(entry, policy):
    origin = 'http://' + urlsplit(entry).netloc
    return [origin + rule['path'] for rule in policy['routes'] if rule['resource'] == 'document']


class ScopedRelay:
    """No browser headers, request payloads, redirects, proxies or ambient cookies forwarded."""
    def __init__(self, entry, policy, credential=None, discovery=False):
        self.policy = validated_scope(entry, policy)
        parsed = urlsplit(entry)
        self.origin, self.port = f'http://{parsed.netloc}', parsed.port
        self.rules = {(self.origin+r['path'], r['method'], r['resource']) for r in policy['routes']}
        self.login = self.origin + policy['login']['path'] if 'login' in policy else None
        self.credential, self.session, self.discovery = credential, None, discovery
        self.login_armed = False
        self.remaining_requests, self.remaining_redirects = 400, 12

    def handle(self, route):
        q = route.request
        try:
            if (q.url, q.method, q.resource_type) not in self.rules or q.redirected_from or q.post_data_buffer or self.discovery and q.method != 'GET':
                raise ScopeError()
            if self.remaining_requests <= 0:
                raise ScopeError()
            self.remaining_requests -= 1
            headers = {}
            login = q.url == self.login
            if login:
                if not self.login_armed or not self.credential or self.session or self.discovery:
                    raise ScopeError()
                self.login_armed = False
                headers['Authorization'] = 'Bearer ' + self.credential
            elif self.session:
                headers['Cookie'] = self.session
            conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=4)
            try:
                conn.request(q.method, urlsplit(q.url).path, headers=headers)
                response = conn.getresponse()
                status = response.status
                if login:
                    cookie = response.getheader('Set-Cookie', '')
                    if status != 204 or not re.fullmatch(r'session=[a-zA-Z0-9_-]{16,128}(?:; HttpOnly)?', cookie):
                        raise ScopeError()
                    self.session = cookie.split(';')[0]
                    return route.fulfill(status=204, body='')
                if status in (301,302,303,307,308):
                    location = response.getheader('Location','')
                    if self.remaining_redirects <= 0 or q.resource_type != 'document' or not _path(location) or (self.origin+location,'GET','document') not in self.rules:
                        raise ScopeError()
                    self.remaining_redirects -= 1
                    # Browser routers can skip redirect hops. Issue a new intercepted document request instead.
                    body = b'' if self.discovery else ('<meta http-equiv="refresh" content="0;url='+html.escape(location, quote=True)+'">').encode()
                    status, mime = 200, 'text/html'
                else:
                    mime = response.getheader('Content-Type','').split(';')[0].strip().lower()
                    types = {'document':('text/html',), 'stylesheet':('text/css',), 'script':('text/javascript','application/javascript'), 'image':('image/png','image/jpeg'), 'fetch':('application/json',),'xhr':('application/json',)}
                    if mime not in types[q.resource_type] or response.getheader('Content-Encoding'):
                        raise ScopeError()
                    body = response.read(1024*1024+1)
                    if len(body) > 1024*1024 or any(v and v.encode() in body for v in (self.credential, self.session and self.session[8:])):
                        raise ScopeError()
            finally:
                conn.close()
            csp = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-src 'self'; form-action 'none'; base-uri 'none'; object-src 'none'; worker-src 'none'"
            route.fulfill(status=status, headers={'Content-Type':mime,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':csp}, body=body)
        except Exception:
            route.abort()


def install_guard(context, entry, policy=None, credential=None, discovery=False):
    context.route_web_socket('**/*', lambda ws: ws.close())
    if policy is not None:
        relay = ScopedRelay(entry, policy, credential, discovery)
        context.set_offline(True)
        context.route('**/*', relay.handle)
        return relay
    def exact(route):
        q = route.request
        if q.url != entry or q.method != 'GET' or q.redirected_from:
            return route.abort()
        try:
            response = route.fetch(max_redirects=0, timeout=10000)
            try:
                if 300 <= response.status < 400:
                    return route.abort()
                route.fulfill(response=response)
            finally:
                response.dispose()
        except Exception:
            route.abort()
    context.route('**/*', exact)
