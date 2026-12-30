"""Automatic, anonymous browser policy for confirmed direct URLs."""
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass
from urllib.robotparser import RobotFileParser

from . import db
from .web_policy import WebRelay, check_policy, route_key


MESSAGES = {
    'dns': 'The target hostname did not resolve to a reachable public IPv4 address.',
    'network': 'Direct HTTPS is unavailable on this network or a configured proxy is required.',
    'tls': 'The HTTPS handshake or certificate validation failed.',
    'policy': 'The site crawling policy could not be verified or restricts this request.',
    'redirect': 'The server redirected the request outside the reviewed entry.',
    'restricted': 'This address or operation requires advanced access configuration.',
    'expired': 'The anonymous inspection expired. Regenerate automation and review Gate 2.',
    'scope_denied': 'The page requested an unsupported resource or operation during inspection.',
    'access_denied': 'The website or network gateway refused the request.',
    'login_denied': 'The website requires authentication.',
    'challenge': 'The page contains a CAPTCHA, human verification, or access challenge.',
    'rate_limited': 'The website returned HTTP 429. Stop and respect its rate limit.',
    'service_unavailable': 'The website returned a server error.',
    'empty': 'No stable observable controls were found in the permitted DOM.',
}


def stop(reason):
    raise db.Problem(MESSAGES.get(reason, MESSAGES['scope_denied']), 403)


def public_address(u):
    if u.port not in (None, 443) or not re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}', u.hostname):
        stop('restricted')
    if re.search(r'(?i)admin|login|sign.in|logout|auth|account|pay|checkout|delete|remove|buy|submit|confirm|cancel|unsubscribe|token|reset|api/|booking', u.path):
        stop('restricted')
    proxies = getproxies()
    if (proxies.get('https') or proxies.get('all')) and not proxy_bypass(u.hostname):
        stop('network')
    try:
        addresses = [ipaddress.ip_address(row[4][0]) for row in socket.getaddrinfo(
            u.hostname, 443, type=socket.SOCK_STREAM)]
    except OSError:
        stop('dns')
    if any(not ip.is_global or ip.is_multicast or ip.is_reserved or
           (ip.version == 6 and ip.is_site_local) for ip in addresses):
        stop('restricted')
    for ip in addresses:
        if ip.version == 4:
            return str(ip)
    stop('dns')


class RobotsPolicy:
    """RFC 9309 compliant robots.txt matcher supporting * and $ wildcards."""
    def __init__(self, lines=None, *, allow_all=False):
        self.allow_all = allow_all
        self.groups = {}
        self.crawl_delay_found = False
        self.request_rate_found = False
        if lines is not None:
            self._parse(lines)

    def _parse(self, lines):
        agents = []
        seen_rule = False
        for raw in lines:
            line = raw.split('#', 1)[0].strip()
            if not line or ':' not in line:
                continue
            key, val = line.split(':', 1)
            key = key.strip().lower()
            val = val.strip()
            if key == 'user-agent':
                if seen_rule:
                    agents = []
                    seen_rule = False
                if val:
                    agents.append(val.lower())
                    self.groups.setdefault(val.lower(), [])
            elif key in ('allow', 'disallow') and agents:
                seen_rule = True
                for ag in agents:
                    self.groups[ag].append((key == 'allow', val))
            elif key in ('crawl-delay', 'request-rate') and agents:
                seen_rule = True
                for ag in agents:
                    if ag in ('*', 'aerotest-ops'):
                        if key == 'crawl-delay':
                            self.crawl_delay_found = True
                        else:
                            self.request_rate_found = True

    @staticmethod
    def _matches(pattern, path):
        if not pattern:
            return False
        anchored = pattern.endswith('$')
        body = pattern[:-1] if anchored else pattern
        parts = [re.escape(seg) for seg in body.split('*')]
        rx = '^' + '.*'.join(parts) + ('$' if anchored else '')
        return re.match(rx, path) is not None

    def can_fetch(self, user_agent, path):
        if self.allow_all:
            return True
        ua = (user_agent or '*').lower()
        rules = self.groups.get(ua)
        if rules is None:
            rules = self.groups.get('*')
        if not rules:
            return True
        best_len = -1
        best_allow = True
        for is_allow, pattern in rules:
            if not pattern:
                # Empty Disallow means allow all per RFC 9309
                if not is_allow and best_len < 0:
                    best_allow = True
                continue
            if self._matches(pattern, path):
                plen = len(pattern)
                if plen > best_len or (plen == best_len and is_allow):
                    best_len = plen
                    best_allow = is_allow
        return best_allow


def robots(u, ip):
    conn = http.client.HTTPSConnection(u.hostname, timeout=8, context=ssl.create_default_context())
    conn._create_connection = lambda addr, timeout, source_address: socket.create_connection(
        (ip, 443), timeout, source_address)
    try:
        conn.request('GET', '/robots.txt', headers={'User-Agent': 'AEROTEST-OPS', 'Accept-Encoding': 'identity'})
        response = conn.getresponse()
        if response.status == 404:
            parser = RobotsPolicy(allow_all=True)
        elif response.status == 200 and response.headers.get_content_type() == 'text/plain':
            data = response.read(512001)
            if len(data) > 512000 or response.getheader('Content-Encoding'):
                stop('policy')
            lines = data.decode('utf-8-sig').splitlines()
            parser = RobotsPolicy(lines)
        else:
            stop({401:'login_denied',403:'access_denied',429:'rate_limited'}.get(response.status,
                 'redirect' if 300 <= response.status < 400 else 'policy'))
        if not parser.can_fetch('AEROTEST-OPS', u.path) or parser.crawl_delay_found or parser.request_rate_found:
            stop('policy')
        return parser
    except ssl.SSLError:
        stop('tls')
    except UnicodeError:
        stop('policy')
    except (OSError, http.client.HTTPException):
        stop('network')
    finally:
        conn.close()


def for_run(r, url):
    source = r['inputs']
    with db.connection() as cx:
        rows = cx.execute("SELECT body FROM profiles WHERE kind='website_scope' AND json_extract(body,'$.url')=?", (url,)).fetchall()
    if len(rows) != 1:
        stop('restricted')
    record = json.loads(rows[0][0])
    if (record.get('revoked') or record.get('revision') != 0 or record['policy']['controls']
            or record['policy']['routes'] or record['policy']['mode'] != 'external_read_only'
            or source.get('website_id') != record['policy']['website_id'] or source['url'] != url):
        stop('restricted')
    db.eligible(r, 3)
    key = r['documents']['hash']
    cache = r.get('direct_access', {})
    if cache.get('design') == key:
        policy = cache['policy']
        if policy['expires'] <= time.time():
            stop('expired')
        return check_policy(url, policy)
    policy, dom = discover_policy(url, source['website_id'], with_dom=True)
    r['direct_access'] = dict(design=key, policy=policy, dom=dom)
    return policy


def public_asset(path, kind):
    # Preserve versioned asset URLs exactly. Never accept arbitrary query arguments.
    extensions = {'script':'js', 'stylesheet':'css', 'image':'png|jpg|jpeg|webp|ico'}
    ext = extensions.get(kind)
    return bool(ext and re.fullmatch(
        rf'(?i)/[a-z0-9_./-]+\.(?:{ext})(?:\?(?:v|ver|version)=[a-z0-9_.-]{{1,32}})?', path))


def collect_dom_metadata(page, p, relay_origin):
    seen = {}
    path = page.url[len(relay_origin):]
    if path in p['views']:
        page.locator(p['controls'][p['views'][path]][0]).wait_for(state='attached')
    for alias, (css, ops) in p['controls'].items():
        node = page.locator(css)
        count = node.count()
        if not count or count > 2000:
            continue
        if count > 1:
            if 'assert_ui' not in ops:
                continue
            ops = ['assert_ui']
            if node.evaluate_all("els=>els.some(e=>e.matches('input[type=password],input[type=hidden],script,style'))"):
                continue
            node = node.first
        tag = node.evaluate("""e => e.matches('input[type=password],input[type=hidden],script,style') ? null : e.localName""")
        if tag not in ('a','input','textarea','button','output','select','div','span','p','section','li','ul','h1','h2','h3','label','strong','table','tr','td','tbody','dialog','option','form','article','iframe'):
            continue
        meta = dict(selector=alias, role=tag, type=tag, operations=ops, enabled=node.is_enabled())
        info = node.evaluate("""e => ({
            inputType: e.localName==='input' ? (e.type||'') : '',
            label: (e.getAttribute('aria-label') || e.getAttribute('placeholder') || (e.localName==='button' || e.localName==='a' || /^h[1-3]$/.test(e.localName) ? (e.innerText||'') : '')).trim().replace(/\\s+/g,' ').slice(0,60),
            visible: !!(e.getClientRects && e.getClientRects().length)
        })""")
        if info.get('inputType'):
            meta['input_type'] = info['inputType']
        if info.get('label'):
            lbl = db.clean(info['label'])
            if lbl == info['label']:
                meta['label'] = lbl
        meta['visible'] = bool(info.get('visible'))
        if tag == 'select':
            meta['options'] = node.evaluate("e => [...e.options].map(o => o.value).slice(0,25)")
        seen[alias] = meta
    return list(seen.values())


def discover_policy(url, site_id, *, with_dom=False):
    from playwright.sync_api import sync_playwright, Error
    from .automation import safe_env, SCOPED_CHROMIUM_ARGS
    from .website_registry import observed_controls
    u = urlsplit(url)
    public = u.scheme == 'https'
    if not public and not (u.scheme == 'http' and u.hostname in ('localhost','127.0.0.1') and u.port and u.port >= 1024):
        stop('restricted')
    policy = dict(website_id=site_id, mode='external_read_only' if public else 'local',
                  reference='DIRECT-READ-ONLY' if public else 'LOCAL-AUTO-DISCOVERED',
                  expires=int(time.time()) + (3600 if public else 2592000),
                  routes=[dict(method='GET', path=u.path, resource='document')],
                  views={u.path:'root'}, controls={'root':['body',['wait_visible']]},
                  limit=20 if public else 200, interval_ms=1500 if public else 0)
    if public:
        policy['ip'] = public_address(u)
        rules = robots(u, policy['ip'])
    relay = WebRelay(url, policy, None, True)
    relay.last = time.monotonic()

    def intercept(route):
        q = route.request
        allowed_types = ('stylesheet','script','image') if public else ('stylesheet','script','image','document','xhr','fetch')
        if q.method == 'GET' and q.resource_type in allowed_types and q.url.startswith(relay.origin + '/'):
            path = q.url[len(relay.origin):]
            try:
                route_key(path)
            except ValueError:
                return route.abort()
            if public and (not public_asset(path, q.resource_type)
                           or not rules.can_fetch('AEROTEST-OPS', path)):
                return route.abort()
            if public and q.resource_type == 'image' and len(policy['routes']) >= 4:
                return route.abort()
            key = ('GET', q.url, q.resource_type)
            if key not in relay.rules and len(policy['routes']) < min(policy['limit'], 60):
                relay.rules[key] = dict(method='GET',path=path,resource=q.resource_type)
                policy['routes'].append(relay.rules[key])
        relay.handle(route)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(env=safe_env(), args=SCOPED_CHROMIUM_ARGS)
        try:
            ctx = browser.new_context(service_workers='block', accept_downloads=False)
            ctx.route_web_socket('**/*', lambda ws: ws.close())
            ctx.set_offline(True)
            ctx.route('**/*', intercept)
            page = ctx.new_page()
            response = page.goto(url, wait_until='load', timeout=95000)
            if relay.block or not response or not response.ok or page.url != url:
                stop(relay.block or 'access_denied')
            html_doc = page.content()
            visible_html = re.sub(r'(?is)<(script|style)\b[^>]*>.*?</\1>', ' ', html_doc)
            if (re.search(r'(?i)g-recaptcha|h-captcha|cf-turnstile|recaptcha/api\.js|challenges\.cloudflare\.com/turnstile', html_doc)
                    or re.search(r'(?i)captcha|verify you are human|multi.factor authentication|one.time (code|password)|access denied', visible_html)):
                stop('challenge')
            policy['controls'] = observed_controls(page, public)
            policy['views'][u.path] = next(iter(policy['controls']))
            checked = check_policy(url, policy)
            if with_dom:
                dom = collect_dom_metadata(page, checked, relay.origin)
                return checked, dom
            return checked
        except Error:
            stop(relay.block or 'network')
        finally:
            browser.close()


def revalidate(url, policy):
    u = urlsplit(url)
    if public_address(u) != policy['ip']:
        stop('expired')
    rules = robots(u, policy['ip'])
    if any(not rules.can_fetch('AEROTEST-OPS', route['path']) for route in policy['routes']):
        stop('policy')
    time.sleep(policy['interval_ms'] / 1000)
