"""Bind browser access to an exact allowlisted entry and consent for this policy revision."""
import os,json
from urllib.parse import urlsplit
from . import db
from .web_policy import check_policy,unique_fields,MODES,web_guard

def policy_for(url, auto_local=False):
    if url not in os.getenv('AEROTEST_TARGETS','').split(','):
        from .website_registry import active, resolve_local_permitted_scope
        signed=active(url)
        if not signed and auto_local:
            signed=resolve_local_permitted_scope(url)
        if not signed:
            u=urlsplit(url)
            if u.scheme=='https':
                raise db.Problem('External website execution requires owner authorization or a configured read-only grant',403)
            raise db.Problem('Inactive website profile',403)
        return signed
    try:
        policies=json.loads(os.getenv('AEROTEST_OWNER_SCOPES') or '{}',object_pairs_hook=unique_fields)
        p=policies.get(url)
        if isinstance(p,dict) and 'mode' in p:
            check_policy(url,p)
            db.check({k:v for k,v in p.items() if k!='login'})
            if 'login' in p:
                for selector in p['login']['fields'].values():
                    db.check(selector)
            if url.startswith('https:'):
                db.require(db.digest(p) in os.getenv('AEROTEST_EXTERNAL_APPROVALS','').split(','),
                           'External execution requires exact owner and operator approval',403)
            return p
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):
        raise db.Problem('Invalid or expired website scope. Review owner settings.',403) from None
    # Legacy fallback is limited to loopback. Never downgrade a missing external policy.
    db.require(urlsplit(url).hostname in ('localhost','127.0.0.1','::1') and url.startswith('http://'),
               'An approved HTTPS website policy is required',403)
    return None

def consent(r, auto_local=False):
    source=r.get('inputs') or {}
    url=source.get('url')
    if not url:return None
    if auto_local and source.get('confirmed') and not source.get('scope_digest'):
        from .website_registry import normalize_url
        normalized = normalize_url(url)
        if normalized.startswith("https://") and normalized not in os.getenv("AEROTEST_TARGETS","").split(","):
            from .direct_access import for_run
            return for_run(r, normalized)
        policy = policy_for(normalized, auto_local=True)
        if policy and policy.get("mode") in ("authenticated","qa") and policy.get("scope_revision"):
            raise db.Problem("Review the website scope and confirm it in Agent 01", 403)
        return policy
    p=policy_for(db.target(url))
    if p:
        db.require(source.get('confirmed') and p['website_id']==source.get('website_id') and
                   source.get('scope_digest')==db.digest(p),'Review the website scope and confirm it in Agent 01',403)
    else: db.require(not source.get('scope_digest'),'Website scope changed. Reconfirm the target',409)
    return p

def describe(site):
    try:
        policy=policy_for(db.target(site['url']))
    except db.Problem:
        u=urlsplit(site.get('url',''))
        if u.scheme=='http' and u.hostname in ('127.0.0.1','localhost') and u.port and 1024<=u.port<=65535:
            return dict(mode=MODES['local'],auto_local=True,blocked=False)
        return dict(mode='Anonymous inspection subject to site and network checks',blocked=False,design_ready=True)
    if not policy:return dict(mode=MODES['local'],legacy=True)
    if policy['website_id']!=site['id']:return dict(mode='Unavailable',blocked=True)
    return dict(mode=MODES[policy['mode']],reference=policy['reference'],expires=policy['expires'],
                limit=policy['limit'],interval_ms=policy['interval_ms'],scope_digest=db.digest(policy),routes=[dict(method=r['method'],path=r['path'],purpose=r.get('purpose','read')) for r in policy['routes']],
                controls={k:v[1] for k,v in policy['controls'].items()},login='login' in policy)

def discover(r,p,pw,env,args):
    from .scope_vault import resolve
    db.eligible(r,3)
    if (p.get('reference') == 'DIRECT-READ-ONLY'
            and isinstance(r.get('direct_access'), dict)
            and r['direct_access'].get('dom')
            and r['direct_access'].get('design') == (r.get('documents') or {}).get('hash')
            and p.get('expires', 0) > __import__('time').time()):
        return r['direct_access']['dom']
    entry=r['inputs']['url']
    credential=resolve(r,p,discovery=True) if 'login' in p else None
    browser=pw.chromium.launch(env=env,args=args)
    try:
        ctx=browser.new_context(service_workers='block',accept_downloads=False)
        relay=web_guard(ctx,entry,p,credential,discovery=True)
        page=ctx.new_page()
        page.set_default_timeout(10000)
        if p.get('reference') == 'DIRECT-READ-ONLY':
            page.set_default_navigation_timeout(120000)
            import time
            relay.last = time.monotonic()
        seen={}
        def collect():
            path=page.url[len(relay.origin):]
            if path in p['views']:
                page.locator(p['controls'][p['views'][path]][0]).wait_for(state='attached')
            for alias,(css,ops) in p['controls'].items():
                node=page.locator(css)
                count=node.count()
                if not count or count>2000: continue
                if count>1:
                    if 'assert_ui' not in ops:continue
                    ops=['assert_ui']
                    if node.evaluate_all("els=>els.some(e=>e.matches('input[type=password],input[type=hidden],script,style'))"):continue
                    node=node.first
                tag=node.evaluate("""e => e.matches('input[type=password],input[type=hidden],script,style') ? null : e.localName""")
                if tag not in ('a','input','textarea','button','output','select','div','span','p','section','li','ul','h1','h2','h3','label','strong','table','tr','td','tbody','dialog','option','form','article','iframe'):continue
                if alias in seen and tag!=seen[alias]['role']:
                    raise db.Problem('Ambiguous control across reviewed pages',409)
                meta=dict(selector=alias,role=tag,type=tag,operations=ops,enabled=node.is_enabled())
                info=node.evaluate("""e => ({
                    inputType: e.localName==='input' ? (e.type||'') : '',
                    label: (e.getAttribute('aria-label') || e.getAttribute('placeholder') || (e.localName==='button' || e.localName==='a' || /^h[1-3]$/.test(e.localName) ? (e.innerText||'') : '')).trim().replace(/\\s+/g,' ').slice(0,60),
                    visible: !!(e.getClientRects && e.getClientRects().length)
                })""")
                if info.get('inputType'):
                    meta['input_type']=info['inputType']
                if info.get('label'):
                    lbl=db.clean(info['label'])
                    if lbl==info['label']:
                        meta['label']=lbl
                meta['visible']=bool(info.get('visible'))
                if tag=='select':
                    meta['options']=node.evaluate("e => [...e.options].map(o => o.value).slice(0,25)")
                seen[alias]=meta
        page.goto(entry,wait_until='load' if p.get('reference') == 'DIRECT-READ-ONLY' else 'domcontentloaded')
        collect()
        if credential:
            relay.sign_in(page,10000)
            collect()
        for path in p['views']:
            if relay.origin+path not in (entry,page.url):
                page.goto(relay.origin+path,wait_until='domcontentloaded')
                collect()
        if p.get('reference') == 'DIRECT-READ-ONLY' and (relay.block or not seen):
            from .direct_access import stop
            stop(relay.block or 'empty')
        db.require(not relay.block and seen,'Scope or site restricted inspection. Review approved routes.',403)
        return list(seen.values())
    except db.Problem:raise
    except Exception:
        if p.get('reference') == 'DIRECT-READ-ONLY':
            from .direct_access import stop
            stop(relay.block or 'scope_denied')
        raise db.Problem('Scoped inspection blocked. Check session, permitted routes and readiness controls.',403) from None
    finally:
        browser.close()
