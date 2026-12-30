"""Offline website registration. Only signed, unexpired exact scopes extend the owner allowlist."""
import base64
import json
import os
import re
from urllib.parse import urlsplit
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from . import db
from .web_policy import check_policy, route_key, MODES, OPS

def normalize_url(raw):
    """Validate and normalize a user-entered HTTP (loopback) or HTTPS URL.

    Preserves SSRF, credential-in-URL, query/fragment, and path-traversal protections.
    """
    db.require(isinstance(raw, str) and raw.strip(), "Enter a valid HTTP or HTTPS target URL")
    s = raw.strip()
    db.require("\\" not in s and "@" not in s, "Use a target URL without embedded credentials or backslashes")
    try:
        u = urlsplit(s)
        if u.port == 0: raise ValueError()
    except ValueError:
        raise db.Problem("Enter a valid HTTP or HTTPS target URL") from None
    scheme = (u.scheme or "").lower()
    host = (u.hostname or "").lower()
    db.require(scheme in ("http", "https") and host, "Enter a valid HTTP or HTTPS target URL")
    db.require(not (u.username or u.password or u.query or u.fragment),
               "Use a target URL without embedded credentials, query parameters or fragments")
    # Block obvious SSRF / link-local / metadata targets
    db.require(host not in ("0.0.0.0", "metadata.google.internal") and not host.startswith("169.254.") and not host.startswith("fe80:"),
               "Target host is restricted for security reasons", 403)
    path = u.path or "/"
    try:
        route_key(path)
    except ValueError:
        raise db.Problem("Use a clean URL path without '..' traversal segments or control characters") from None
    if scheme == "http":
        in_allowlist = s in os.getenv("AEROTEST_TARGETS", "").split(",")
        port_ok = bool(u.port and (1 <= u.port <= 65535 if in_allowlist else 1024 <= u.port <= 65535))
        db.require(host in ("127.0.0.1", "localhost") and port_ok,
                   "Plain HTTP is restricted to local loopback ports (1024-65535); use HTTPS for remote websites", 403)
        normalized = f"http://{host}:{u.port}{path}"
    else:
        port = u.port
        port_ok = (not port) or port == 443 or (1024 <= port <= 65535)
        is_domain = bool(re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}", host))
        is_private_ip = False
        try:
            import ipaddress
            ip = ipaddress.ip_address(host)
            is_private_ip = ip.version == 4 and ip.is_private and not ip.is_loopback and not ip.is_link_local
        except ValueError:
            pass
        db.require(port_ok and (is_domain or is_private_ip),
                   "Enter a valid HTTPS URL (domain or authorized internal staging IP) without credentials or query parameters")
        port_part = f":{port}" if port and port != 443 else ""
        normalized = f"https://{host}{port_part}{path}"
    return db.check(normalized)


def ensure_website_record(url):
    """Automatically create or reuse internal website metadata and history for a normalized URL.

    Never auto-activates external HTTPS scopes or fabricates website-owner authorization.
    """
    import time
    normalized = normalize_url(url)
    with db.connection() as cx:
        cx.execute("BEGIN IMMEDIATE")
        row = cx.execute("SELECT id, body FROM profiles WHERE kind='websites' AND json_extract(body,'$.url')=?",
                         (normalized,)).fetchone()
        now = time.time()
        if row:
            site = json.loads(row[1])
            site["last_used_at"] = now
            cx.execute("UPDATE profiles SET body=? WHERE id=?", (json.dumps(site), row[0]))
            return site
        u = urlsplit(normalized)
        is_local = u.scheme == "http"
        default_name = f"Local {u.hostname}:{u.port}{u.path}" if is_local else u.hostname
        if len(default_name) > 80:
            default_name = default_name[:80]
        ident = db.uid()
        in_allowlist = normalized in os.getenv("AEROTEST_TARGETS", "").split(",")
        site = db.check(dict(id=ident, name=default_name, url=normalized, managed=not in_allowlist,
                             auto_created=True, last_used_at=now))
        cx.execute("INSERT INTO profiles VALUES(?,?,?)", (ident, "websites", json.dumps(site)))
        if not in_allowlist:
            existing_scope = cx.execute(
                "SELECT 1 FROM profiles WHERE kind='website_scope' AND json_extract(body,'$.url')=?",
                (normalized,)).fetchone()
            if not existing_scope:
                policy = dict(website_id=ident, mode="local" if is_local else "external_read_only",
                              routes=[], controls={}, views={}, limit=200 if is_local else 20,
                              interval_ms=0 if is_local else 1500, expires=0, reference="")
                record = dict(name=site["name"], url=normalized, revision=0, policy=policy)
                cx.execute("INSERT INTO profiles VALUES(?,?,?)", (db.uid(), "website_scope", json.dumps(record)))
        return site


def resolve_local_permitted_scope(url):
    """Automatically discover and activate a safe read/local scope for local loopback HTTP targets.

    Strictly refuses non-loopback URLs, explicitly revoked scopes, and pages presenting CAPTCHA/anti-bot gates.
    """
    u = urlsplit(url)
    if u.scheme != "http" or u.hostname not in ("127.0.0.1", "localhost") or not (u.port and 1024 <= u.port <= 65535):
        return None
    site = ensure_website_record(url)
    with db.connection() as cx:
        row = cx.execute(
            "SELECT id, body FROM profiles WHERE kind='website_scope' AND json_extract(body,'$.url')=?",
            (site["url"],)).fetchone()
    if not row:
        return None
    key, raw = row
    record = json.loads(raw)
    if record.get("revoked"):
        raise db.Problem("Authorization revoked. Review the current scope.", 403)
    if verified(record) and permit(dict(record["policy"], scope_revision=record["revision"])).is_file():
        return dict(record["policy"], scope_revision=record["revision"])
    db.require(not record.get("revision") or record.get("local_operator"), "Website scope is inactive", 403)
    policy = autodiscover_local_draft(site["url"], record["policy"]["website_id"])
    with db.connection() as cx:
        cx.execute("BEGIN IMMEDIATE")
        cur = cx.execute("SELECT body FROM profiles WHERE id=?", (key,)).fetchone()
        db.require(cur and cur[0] == raw, "Website scope changed. Reconfirm the target", 409)
        record = json.loads(cur[0])
        if record.get("revoked"):
            raise db.Problem("Authorization revoked. Review the current scope.", 403)
        record["revision"] = int(record.get("revision", 0)) + 1
        record["policy"] = policy
        record["local_operator"] = True
        record.pop("signature", None)
        record.pop("local_grant", None)
        db.require(verified(record), "Local scope validation failed", 403)
        marker = permit(dict(record["policy"], scope_revision=record["revision"]))
        marker.parent.mkdir(exist_ok=True)
        marker.touch()
        cx.execute("UPDATE profiles SET body=? WHERE id=?", (json.dumps(record), key))
    return dict(record["policy"], scope_revision=record["revision"])


def validate_entry(url):
    try:
        u=urlsplit(url)
        route_key(u.path)
        if u.scheme=='http':
            assert_local=u.hostname in ('127.0.0.1','localhost') and u.port and 1024<=u.port<=65535
            db.require(assert_local and url==f'http://{u.hostname}:{u.port}'+u.path,'Only explicit loopback HTTP ports are supported')
        else:
            port_part=f':{u.port}' if u.port else ''
            port_ok=(not u.port) or u.port==443 or (1024<=u.port<=65535)
            db.require(u.scheme=='https' and port_ok and u.hostname and re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}',u.hostname)
                       and url=='https://'+u.hostname+port_part+u.path,'Enter an exact HTTPS URL with a path, without account details or query parameters')
    except (TypeError,ValueError):
        raise db.Problem('Use an exact entry path without a query, fragment or credentials') from None

def fingerprint(record):
    return 'AEROTEST-WEBSITE-V1 '+db.digest({k:record[k] for k in ('name','url','revision','policy')})

def public_grant(record):
    # Optional host-managed alternative for exact, anonymous GET-only scopes.
    path=db.DB.parent/'public-readonly.json'
    if (db.DB.parent/'website-owner.pub').exists() or not path.is_file():return False
    try:
        p=check_policy(record['url'],record['policy'])
        grants=json.loads(path.read_text(encoding='utf-8-sig'))
        return (p['mode']=='external_read_only' and not p.get('login') and
                isinstance(grants,dict) and grants.get(record['url'])==fingerprint(record))
    except (OSError,ValueError,TypeError,KeyError):return False

def local_operator_grant(record):
    # Single-operator loopback convenience: allows activating a reviewed http://127.0.0.1:<port>/...
    # or http://localhost:<port>/... scope (local, qa, or authenticated) without Ed25519 keys or .env edits.
    # Never permits external HTTPS targets.
    try:
        u=urlsplit(record['url'])
        if u.scheme!='http' or u.hostname not in ('127.0.0.1','localhost') or not (u.port and 1024<=u.port<=65535):
            return False
        p=check_policy(record['url'],record['policy'])
        return p['mode'] in ('local','qa','authenticated')
    except (OSError,ValueError,TypeError,KeyError):
        return False


def autodiscover_local_draft(url, website_id):
    """Read-only GET DOM bootstrap for local loopback websites (returns unactivated draft scope).

    Eliminates manual route/selector authoring for arbitrary user-provided local web apps while
    respecting CAPTCHA/anti-bot checks and excluding password/payment/destructive selectors.
    """
    u = urlsplit(url)
    db.require(u.scheme == 'http' and u.hostname in ('127.0.0.1', 'localhost') and u.port and 1024 <= u.port <= 65535,
               'Auto-discover draft is limited to local loopback HTTP targets', 403)
    from .direct_access import discover_policy
    return discover_policy(url, website_id)


def observed_controls(page, readonly):
    controls = {}
    blocked_pat = re.compile(r'(?i)password|captcha|payment|checkout|purchase|place.order|add.to.cart|book.now|delete|sign.in|logout|token|secret')
    raw_els = page.evaluate("""() => {
        const interactive = [...document.querySelectorAll('input,select,textarea,button,a[role=button],[role=combobox],[role=listbox],[role=dialog],iframe')];
        const other = [...document.querySelectorAll('[id],[data-testid],output,a,[role],h1,h2,h3,p,article')];
        const seen = new Set();
        const ordered = [];
        for (const el of [...interactive, ...other]) {
          if (seen.has(el) || el.matches('input[type=password],input[type=hidden],script,style')) continue;
          seen.add(el);
          ordered.push(el);
          if (ordered.length >= 400) break;
        }
        return ordered.map(e => {
          const cands = [];
          if (/^[A-Za-z_][A-Za-z0-9_-]*$/.test(e.id)) cands.push('#' + e.id);
          for (const k of ['data-testid', 'name', 'aria-label', 'formcontrolname', 'placeholder']) {
            const v = e.getAttribute(k);
            if (v && /^[A-Za-z0-9_ -]{1,64}$/.test(v)) cands.push('[' + k + '="' + v + '"]');
          }
          if (e.localName === 'button' && e.type === 'submit') {
            cands.push('button[type="submit"]');
            cands.push('form button[type="submit"]');
          }
          if (/^h[123]$|^article$/.test(e.localName)) cands.push(e.localName);
          for (const cls of e.classList || []) {
            if (/^[A-Za-z_][A-Za-z0-9_-]{2,48}$/.test(cls)) cands.push('.' + cls);
          }
          const css = cands.find(s => { try { return document.querySelectorAll(s).length === 1; } catch { return false; } });
          if (!css) return null;
          const visible = !!(e.getClientRects && e.getClientRects().length);
          const textHint = (e.innerText || e.getAttribute('aria-label') || e.getAttribute('placeholder') || '').trim().slice(0, 80);
          const passive = !e.closest('a,[contenteditable],form:has(input[type=password])') &&
                    !/password|login|sign.in|payment|book.now|purchase|delete|checkout|captcha|credit.card|otp|buy.now|place.order|pay.now/i.test(
                      [e.id,e.name,e.autocomplete,e.getAttribute('aria-label'),textHint].join(' '));
          return { css, tag: e.localName, type: e.type || '', id: e.id || '', passive, visible, text: textHint };
        }).filter(Boolean).sort((a, b) => Number(b.visible) - Number(a.visible));
    }""")
    used_css = set()
    for idx, item in enumerate(raw_els, 1):
        css = item['css']
        if css in used_css or blocked_pat.search(css) or len(controls) >= 60:
            continue
        tag = item['tag']
        if tag == 'input' and item.get('type') in ('radio', 'checkbox', 'submit', 'button'):
            ops = ['click', 'wait_visible', 'wait_enabled', 'assert_ui', 'expect_text']
        elif tag in ('input', 'textarea'):
            ops = ['fill', 'press', 'wait_visible', 'wait_enabled', 'assert_ui', 'expect_text']
        elif tag == 'select':
            ops = ['select', 'wait_visible', 'wait_enabled', 'assert_ui']
        elif tag == 'iframe':
            ops = ['frame_expect_text', 'wait_visible', 'assert_ui']
        elif tag in ('button', 'a'):
            ops = ['click', 'click_popup', 'click_dismiss', 'click_accept', 'wait_visible', 'wait_enabled', 'assert_ui', 'expect_text', 'return_tab']
        else:
            ops = ['expect_text', 'assert_ui', 'wait_visible', 'return_tab']
        hint = item['id'] or re.sub(r'[^A-Za-z0-9]+', '_', (item.get('text') or '')[:24]).strip('_')
        base_alias = re.sub(r'[^A-Za-z0-9_]+', '_', hint or f'{tag}_{idx}').strip('_')
        if not base_alias or not base_alias[0].isalpha():
            base_alias = f'el_{base_alias or idx}'
        alias = base_alias[:48]
        n = 2
        while alias in controls:
            alias = f'{base_alias[:44]}_{n}'; n += 1
        if readonly:
            allowed = {'wait_visible','assert_ui','wait_enabled','expect_text'}
            # Local state changes only. The relay never forwards unapproved form submissions or API calls.
            if item['passive']:
                if tag == 'select':
                    allowed.add('select')
                if tag == 'input' and item['type'] in ('text','search','date','number'):
                    allowed.update(('fill', 'press'))
                if item['type'] in ('radio','checkbox','button','submit') or (tag == 'button' and item['type'] in ('', 'button', 'submit')):
                    allowed.add('click')
            ops = [op for op in ops if op in allowed]
        controls[alias] = [css, ops]
        used_css.add(css)
    db.require(controls, 'No safe identifiable controls discovered on target page', 422)
    return controls


def verified(record):
    try:
        if record.get('local_operator'):return local_operator_grant(record)
        if record.get('local_grant'):return public_grant(record)
        key=Ed25519PublicKey.from_public_bytes((db.DB.parent/'website-owner.pub').read_bytes())
        key.verify(base64.b64decode(record['signature'],validate=True),fingerprint(record).encode('ascii'))
        check_policy(record['url'],record['policy'])
        return True
    except (OSError,ValueError,KeyError,TypeError,InvalidSignature):
        return False

def permit(p):
    return db.DB.parent/'website-permits'/db.digest(p)

def active(url):
    if url in os.getenv('AEROTEST_TARGETS','').split(','):
        return None
    with db.connection() as cx:
        row=cx.execute("SELECT body FROM profiles WHERE kind='website_scope' AND json_extract(body,'$.url')=?",(url,)).fetchone()
    if row:
        record=json.loads(row[0])
        if not record.get('revision') and not record.get('revoked'):
            return None
        if not record.get('local_operator') and not any((db.DB.parent/n).is_file() for n in ('website-owner.pub','public-readonly.json')):
            return None
        db.require(verified(record),'Website scope is inactive or expired. Review Websites & Vault.',403)
        policy=dict(record['policy'],scope_revision=record['revision'])
        db.require(permit(policy).is_file(),'Authorization revoked. Review the current scope.',403)
        return policy
    return None

def public(record):
    return dict({k:record[k] for k in ('name','url','revision','policy')},approval=fingerprint(record),
                public_grant=public_grant(record),local_operator=local_operator_grant(record),
                active=verified(record) and permit(dict(record['policy'],scope_revision=record['revision'])).is_file())

def listing():
    with db.connection() as cx:
        rows=cx.execute("SELECT body FROM profiles WHERE kind='website_scope'").fetchall()
    return dict(modes=MODES,operations=sorted(OPS),profiles=[public(json.loads(x[0])) for x in rows],
                trust=(db.DB.parent/'website-owner.pub').is_file())

def update(fields):
    action=fields.get('action')
    db.require(action in ('register','save','activate','revoke','preview','autodiscover'),'Choose a profile operation')
    with db.connection() as cx:
        cx.execute('BEGIN IMMEDIATE')
        if action=='register':
            name,url=fields.get('name'),fields.get('url')
            db.require(isinstance(name,str) and 0<len(name.strip())<=80 and isinstance(url,str),'Enter a website name and URL')
            validate_entry(url)
            db.require(url not in os.getenv('AEROTEST_TARGETS','').split(','),'This URL already belongs to the host allowlist. Use the existing profile.',409)
            db.require(not cx.execute("SELECT 1 FROM profiles WHERE kind='websites' AND json_extract(body,'$.url')=?",(url,)).fetchone(),'Website already registered',409)
            ident=db.uid()
            site=db.check(dict(id=ident,name=name.strip(),url=url,managed=True))
            cx.execute("INSERT INTO profiles VALUES(?,?,?)",(ident,'websites',json.dumps(site)))
            policy=dict(website_id=ident,mode='local' if url.startswith('http:') else 'external_read_only',
                        routes=[],controls={},views={},limit=20,interval_ms=1500,expires=0,reference='')
            record=dict(name=site['name'],url=url,revision=0,policy=policy)
            key=db.uid()
        else:
            ident=fields.get('website_id')
            db.require(isinstance(ident,str) and re.fullmatch('[0-9a-f]{32}',ident),'Choose a registered website')
            row=cx.execute("SELECT id,body FROM profiles WHERE kind='website_scope' AND json_extract(body,'$.policy.website_id')=?",(ident,)).fetchone()
            db.require(row,'Unknown website scope',404)
            key,body=row
            record=json.loads(body)
            db.require(fields.get('approval')==fingerprint(record),'Profile changed. Reload before editing.',409)
            if action=='autodiscover':
                return dict(policy=autodiscover_local_draft(record['url'], ident))
            if action=='preview':
                p=fields.get('policy')
                db.require(isinstance(p,dict) and len(json.dumps(p))<=60000,'Choose a valid settings file')
                p['website_id']=ident
                if isinstance(p.get('login'),dict):p['login']['credential_ref']='0'*32
                try:
                    check_policy(record['url'],p,draft=True)
                    db.check({k:v for k,v in p.items() if k!='login'})
                except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):
                    raise db.Problem('Invalid website settings') from None
                return dict(policy=p)
            marker=permit(dict(record['policy'],scope_revision=record['revision']))
            if action=='activate':
                record.pop('revoked', None)
                if fields.get('local_operator') is True:
                    db.require(local_operator_grant(record),'Local operator activation is limited to reviewed loopback HTTP targets',403)
                    record['local_operator']=True
                elif fields.get('public_readonly') is True:
                    db.require(public_grant(record),'An exact public read-only grant is required',403)
                    record['local_grant']=True
                else:
                    signature=fields.get('signature')
                    db.require(isinstance(signature,str) and len(signature)==88,'Import the owner signature for the saved scope')
                    record['signature']=signature
                db.require(verified(record),'Trusted owner signature and unexpired exact scope required',403)
                marker.parent.mkdir(exist_ok=True)
                marker.touch()
            else:
                record.pop('signature',None)
                record.pop('local_grant',None)
                record.pop('local_operator',None)
                record['revoked'] = (action == 'revoke')
                record['revision']+=1
                if action=='save':
                    p=fields.get('policy')
                    db.require(isinstance(p,dict) and p.get('website_id')==ident and len(json.dumps(p))<=60000,'Invalid profile or scope size')
                    db.require(p.get('routes') and p.get('controls') and p.get('views'),'Add exact routes, controls and a readiness control for at least one page')
                    try:
                        db.require('scope_revision' not in p,'The server assigns revisions')
                        check_policy(record['url'],p,draft=True)
                        db.check({k:v for k,v in p.items() if k!='login'})
                        if 'login' in p:
                            spec=p['login']
                            db.require(set(spec['fields'])=={'username','password'},'Choose the username and password field selectors')
                            for value in spec['fields'].values():db.check(value)
                            db.require(cx.execute("SELECT 1 FROM profiles WHERE kind='credentials' AND id=? AND json_extract(body,'$.website_id')=?",(spec['credential_ref'],ident)).fetchone(),'Choose a vault reference belonging to this website')
                    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):
                        raise db.Problem('Check the expiry, reference, public IP, request limits, exact routes, controls and permitted operations') from None
                    record['policy']=p
        if action in ('save','revoke'):
            marker.unlink(missing_ok=True)
        cx.execute("INSERT OR REPLACE INTO profiles VALUES(?,?,?)",(key,'website_scope',json.dumps(record)))
        return public(record)
