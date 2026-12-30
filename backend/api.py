import io
import json
import os
import re
import secrets
import shutil
import time
import zipfile
from datetime import timedelta
from pathlib import Path

from cryptography.fernet import Fernet
from flask import Blueprint, request, session, send_file, Response, jsonify
from werkzeug.middleware.proxy_fix import ProxyFix
from .request_fields import integer, json_field, object_fields, string_field, validated

from . import automation as auto, cloud, intelligence as ai, documents, pipeline
from .db import (FILES, Problem, check, connection, eligible, initialize, invalidate,
                 new_run, read, require, revise, save, target, uid)

api=Blueprint("live",__name__,url_prefix="/api")

_PUBLIC_API_PATHS = {
    "/api/health",
    "/api/ready",
    "/api/auth/status",
    "/api/auth/login",
    "/api/auth/logout",
    "/api/public/showcase",
}


def validate_deployment():
    if cloud.is_cloud():
        require(
            cloud.deployment_mode() == "protected_cloud",
            "Cloud runtime profile requires AEROTEST_DEPLOYMENT_MODE=protected_cloud",
            503,
        )
        return
    require(os.getenv('AEROTEST_DEPLOYMENT_MODE', 'single_operator_loopback') == 'single_operator_loopback'
            and os.getenv('AEROTEST_HOST', '127.0.0.1') in ('127.0.0.1', 'localhost'),
            'Only single-operator loopback deployment is supported in local profile', 503)


def install(app):
    validate_deployment()
    initialize()
    in_cloud = cloud.is_cloud()
    secret_key, _ = cloud.session_secret_key()
    if in_cloud:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
        secure_cookie = os.getenv("AEROTEST_COOKIE_SECURE", "true").strip().lower() not in ("0", "false", "no")
        app.config.update(
            SECRET_KEY=secret_key,
            SESSION_COOKIE_SAMESITE="Lax",
            SESSION_COOKIE_HTTPONLY=True,
            SESSION_COOKIE_SECURE=secure_cookie,
            PERMANENT_SESSION_LIFETIME=timedelta(hours=4),
            MAX_CONTENT_LENGTH=1_000_000,
        )
    else:
        app.config.update(
            SECRET_KEY=secret_key,
            SESSION_COOKIE_SAMESITE="Strict",
            SESSION_COOKIE_HTTPONLY=True,
            MAX_CONTENT_LENGTH=1_000_000,
        )
    from . import studio
    app.register_blueprint(studio.routes)
    app.register_blueprint(api)

    @app.before_request
    def guard():
        if not cloud.is_cloud():
            require(request.remote_addr in ("127.0.0.1","::1") and
                    request.host.split(":")[0] in ("localhost","127.0.0.1"),"Local access only",403)
            if request.path in ("/api/health","/api/ready","/api/diagnostics/host","/api/public/showcase") or request.path.startswith("/api/public/reports/") or not request.path.startswith("/api/"):
                return
            require(request.headers.get("Sec-Fetch-Site","same-origin") in ("same-origin","none") and
                    request.headers.get("Origin",request.host_url.rstrip("/"))==request.host_url.rstrip("/"),
                    "Origin denied",403)
            if request.path in ("/api/session","/api/auth/status") and request.method=="GET":
                return
            require(session.get("csrf"),"Local session required",403)
            if request.method!="GET":
                require(secrets.compare_digest(session["csrf"],request.headers.get("X-CSRF-Token","")),
                        "Session expired. Reload.",403)
            return

        # Protected Cloud Profile Guard
        if not request.path.startswith("/api/"):
            return
        if request.path in ("/api/health", "/api/ready", "/api/public/showcase", "/api/auth/status") or request.path.startswith("/api/public/reports/"):
            return
        require(cloud.origin_allowed(request), "Origin denied", 403)
        if request.path == "/api/auth/login" and request.method == "POST":
            return
        if request.path == "/api/auth/logout" and request.method == "POST":
            return
        require(cloud.auth_configured(), "Owner authentication is not configured on this cloud deployment", 503)
        require(cloud.is_owner_authenticated(session), "Owner sign-in required for operational Live API", 401)
        if request.path == "/api/session" and request.method == "GET":
            return
        require(session.get("csrf"), "Authenticated session required. Reload.", 401)
        if request.method != "GET":
            require(secrets.compare_digest(session["csrf"], request.headers.get("X-CSRF-Token", "")),
                    "Session expired. Reload.", 403)

    @app.errorhandler(Problem)
    def problem(exc):
        return dict(error={401:"UNAUTHORIZED",409:"CONFLICT",403:"FORBIDDEN",404:"NOT_FOUND",429:"RATE_LIMITED",503:"UNAVAILABLE"}.get(exc.status,"REQUEST_FAILED"),
                    message=str(exc)),exc.status

    @app.errorhandler(Exception)
    def unexpected(exc):
        from werkzeug.exceptions import HTTPException
        if isinstance(exc,HTTPException):
            return dict(error=exc.name,message=exc.name),exc.code
        from . import agentlog, diagnostics
        rid = (request.view_args or {}).get("rid", "")
        context = dict(run_id=rid if re.fullmatch(r"[a-f0-9]{32}", rid) else "unbound", attempts=[])
        detail = diagnostics.capture(exc, context, agent="pipeline")
        agentlog.record(context, "pipeline", "failed", diagnostic=detail)
        return dict(error="SERVICE_ERROR", message=diagnostics.summary(detail), diagnostic=detail),500


@api.get("/session")
def bootstrap():
    from . import studio
    studio.owner()
    return {
        "csrf": session.setdefault("csrf", secrets.token_urlsafe(32)),
        "profile": cloud.runtime_profile(),
        "authenticated": cloud.is_owner_authenticated(session),
    }


@api.get("/auth/status")
def auth_status():
    return {
        "profile": cloud.runtime_profile(),
        "cloud": cloud.is_cloud(),
        "auth_configured": cloud.auth_configured(),
        "authenticated": cloud.is_owner_authenticated(session),
        "username": session.get("owner_user") if cloud.is_owner_authenticated(session) else None,
        "storage": cloud.storage_status(),
    }


@api.post("/auth/login")
def auth_login():
    require(cloud.is_cloud(), "Owner sign-in is only required in Cloud profile", 400)
    require(cloud.auth_configured(), "Owner credentials are not configured on this cloud deployment", 503)
    client_ip = request.remote_addr or "unknown"
    allowed, retry_after = cloud.check_rate_limit(client_ip)
    require(allowed, f"Too many sign-in attempts. Try again in {retry_after}s.", 429)
    fields = object_fields()
    username = string_field(fields, "username")
    password = string_field(fields, "password")
    ok = cloud.verify_owner_credentials(username, password)
    cloud.record_login_result(client_ip, ok)
    require(ok, "Invalid owner credentials", 401)
    session.clear()
    session.permanent = True
    session["owner_authenticated"] = True
    session["owner_user"] = cloud.owner_username()
    session["csrf"] = secrets.token_urlsafe(32)
    from . import studio
    studio.owner()
    return {"authenticated": True, "username": session["owner_user"], "csrf": session["csrf"]}


@api.post("/auth/logout")
def auth_logout():
    session.clear()
    return {"authenticated": False, "ok": True}


@api.get("/public/showcase")
def public_showcase():
    return jsonify(cloud.public_showcase_payload())


@api.get("/public/reports/<name>")
def public_report(name):
    require(name in ("sample-extent-offline.html", "sample-validation-summary.json", "companion-build-meta.json"),
            "Unknown public report", 404)
    path = cloud.SHOWCASE_DIR / name
    require(path.is_file(), "Public sample report unavailable", 404)
    mime = "text/html; charset=utf-8" if name.endswith(".html") else "application/json"
    return send_file(path, mimetype=mime, as_attachment=request.args.get("download") == "1", download_name=name)


def payload():
    return check(object_fields())


@api.post("/prompt/validate")
def validate():
    return ai.validate_prompt(string_field(object_fields(), "prompt"))


def profile(kind,key):
    with connection() as db:
        row=db.execute("SELECT body FROM profiles WHERE kind=? AND id=?",(kind,key)).fetchone()
        require(row,"Unknown profile",404)
        return json.loads(row[0])


@api.route("/website-scopes",methods=["GET","POST"])
def website_scopes():
    from . import website_registry
    if request.method=='GET':return website_registry.listing()
    return website_registry.update(object_fields())

@api.route("/websites",methods=["GET","POST"])
@api.route("/websites/<key>",methods=["PUT","DELETE"])
@api.route("/credentials",methods=["GET","POST"])
@api.route("/credentials/<key>",methods=["PUT","DELETE"])
def profiles(key=None):
    kind=request.path.split("/")[2]
    with connection() as db:
        if request.method=="GET":
            records=[json.loads(x[0]) for x in db.execute("SELECT body FROM profiles WHERE kind=?",(kind,))]
            for item in records:
                item.pop("cipher",None)
                if kind=="websites":
                    from .web_access import describe
                    item["access"]=describe(item)
            return {kind:records}
        if key:
            existing=profile(kind,key)
            require(not existing.get("managed"),"Use the website scope editor to revoke this registration",409)
            if kind=="websites":
                incoming_url = (payload().get("url") if request.method == "PUT" else None)
                if request.method == "DELETE" or incoming_url != existing.get("url"):
                    require(not db.execute("SELECT 1 FROM runs WHERE json_extract(state,'$.inputs.website_id')=?",
                                           (key,)).fetchone(),"Profile linked to run. Clone to change target.",409)
            if request.method=="DELETE":
                if kind=="websites":
                    require(not db.execute("SELECT 1 FROM profiles WHERE kind=? AND json_extract(body,'$.website_id')=?",("credentials",key)).fetchone(),"Remove linked credentials first",409)
                db.execute("DELETE FROM profiles WHERE id=?",(key,))
                return {"ok":True}
        if kind=="credentials":
            from . import local_vault
            vault=local_vault.get_vault_key()
            require(vault,"Configure a Fernet vault key on the host or initialize the local Windows DPAPI vault",503)
            fields = object_fields()
            site_id = string_field(fields, "website_id")
            profile("websites", site_id)
            secret = string_field(fields, "secret_value")
            require(secret,"Enter a credential")
            if fields.get("account"):
                secret=json.dumps(dict(username=string_field(fields,"account"),password=secret),ensure_ascii=True)
            data=dict(name=check(string_field(fields, "name")),website_id=check(site_id),
                      secret_masked="********",cipher=Fernet(vault).encrypt(secret.encode()).decode())
        else:
            data=payload()
            require(set(data)=={"name","url"} and string_field(data,"name").strip() and string_field(data,"url"),"Enter website name and URL")
            require(data["url"] in os.getenv("AEROTEST_TARGETS","").split(","),"Use the website scope editor to register a new URL",403)
            target(data["url"])
        data["id"]=key or uid()
        db.execute("INSERT OR REPLACE INTO profiles VALUES(?,?,?)",(data["id"],kind,json.dumps(data)))
        data.pop("cipher",None)
        return data


@api.post("/integrations/jira/test")
def jira_test():
    ai.jira("myself")
    return {"ok":True}


@api.post("/integrations/jira/local-review")
def local_story_review():
    from .jira_mcp import stories as call
    fields=object_fields()
    key=string_field(fields,'key')
    project=ai.jira_source.project_key()
    require(re.fullmatch(project+r'-[1-9][0-9]{0,17}',key) and fields.get('review') is True,'Select a story for local review')
    result={}
    for op in ('get_issue','get_acceptance_criteria','get_business_rules'):
        row=call(project,local_tool=op,arguments=dict(issue_key=key))
        require(row['key']==key and (not result or row['updated']==result['get_issue']['updated']),'Story changed during review',409)
        result[op]=row
    return jsonify(check(result)),200,{'Cache-Control':'no-store'}

@api.get("/integrations/jira/projects")
def projects():
    key = ai.jira_source.project_key()
    return {"projects":[dict(key=key,name=key)]}


@api.get("/integrations/jira/stories")
def stories():
    key=request.args["project"]
    require(key == ai.jira_source.project_key(), "Project not authorized", 403)
    transport = request.args.get("transport", "rest")
    require(transport in ("rest", "mcp"), "Unknown Jira transport")
    if transport == "mcp":
        from .jira_mcp import stories as discover
        query = request.args.get("q", "").upper()
        return {"stories": check([dict(key=k, project_key=key) for k in discover(key) if query in k])}
    rows=ai.jira_pages("search/jql","issues",jql=f"project={key} AND issuetype=Story",fields="updated")
    return {"stories":check([dict(key=i["key"],project_key=key) for i in rows
        if re.fullmatch(key+r"-[1-9][0-9]*",i["key"]) and request.args.get("q","").upper() in i["key"]])}


def inputs(data):
    data = validated(ai.Inputs,data,strict=True).model_dump()
    if not data.get("scope_digest"):data.pop("scope_digest",None)
    if data.get("source_mode") == "jira" and data.get("issue") is not None:
        key = ai.jira_source.project_key()
        require(isinstance(data["issue"], str) and re.fullmatch(key+r"-[1-9][0-9]*", data["issue"]),
                "Select a story in the authorized Jira project", 403)
    if data.get("website_id"):
        saved_site = profile("websites", data["website_id"])
        if not data.get("url"):
            data["url"] = saved_site["url"]
    if data.get("url"):
        from .website_registry import ensure_website_record, normalize_url
        data["url"] = normalize_url(data["url"])
        in_allowlist = data["url"] in os.getenv("AEROTEST_TARGETS", "").split(",")
        if not in_allowlist or data.get("website_id"):
            site = ensure_website_record(data["url"])
            if not data.get("website_id") or profile("websites", data["website_id"])["url"] != data["url"]:
                data["website_id"] = site["id"]
        # If an explicit scope_digest was supplied with confirmation, validate it now;
        # otherwise allow direct URL entry for Agent 01/02 design and automatic local scope resolution at Agent 03.
        if data["confirmed"] and data.get("scope_digest"):
            from .web_access import consent
            consent({"inputs": data})
    else:
        data.update(url=None,confirmed=False,website_id=None)
    return data


@api.route("/runs",methods=["GET","POST"])
def runs():
    if request.method=="POST":
        data=payload()
        name=data.pop("name","New run")
        require(isinstance(name,str) and name.strip(),"Expected a nonempty run name")
        return new_run(name,inputs(data)),201
    with connection() as db:
        return {"runs":[{k:r[k] for k in ("name","run_id","status","created_at")}
                for r in (json.loads(x[0]) for x in db.execute("SELECT state FROM runs ORDER BY rowid DESC"))]}


@api.get("/runs/<rid>/status")
def status(rid):
    return read(rid)


@api.get("/runs/<rid>/tokens")
def tokens(rid):
    r=read(rid)
    return {"usage":r["usage"],"total":sum(t["total"] for t in r["usage"]),"waiting":r["waiting"]}


@api.get("/runs/<rid>/events")
def events(rid):
    read(rid)
    cursor=integer(request.headers.get("Last-Event-ID") or request.args.get("since",0))
    def generate():
        nonlocal cursor
        for _ in range(40):
            with connection() as db:
                batch=db.execute("SELECT seq,at,kind,payload FROM events WHERE run=? AND seq>? ORDER BY seq LIMIT 100",
                                 (rid,cursor)).fetchall()
            for cursor,at,kind,raw in batch:
                event=json.dumps(dict(seq=cursor,at=at,type=kind,payload=json.loads(raw)))
                yield f"id: {cursor}\ndata: {event}\n\n"
            if not batch:
                yield ": ping\n\n"
                time.sleep(.5)
    return Response(generate(),mimetype="text/event-stream")


@api.get("/runs/<rid>/revisions")
def history(rid):
    with connection() as db:
        return {"revisions":[dict(kind=k,revision=v,hash=h,body=json.loads(b)) for k,v,h,b in
              db.execute("SELECT kind,revision,hash,body FROM revisions WHERE run=? ORDER BY rowid",(rid,))]}


def download(data,name):
    return send_file(io.BytesIO(data),download_name=name,as_attachment=True)


def bundle(files,name):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as archive:
        for k,v in files.items():
            archive.writestr(k,v)
    return download(buf.getvalue(),name)


@api.get("/runs/<rid>/documents/export")
def export(rid):
    fmt=request.args.get("format","json")
    return download(documents.export(read(rid)["documents"]["body"],fmt),"cases."+fmt)


@api.get("/runs/<rid>/automation/download.zip")
def archive(rid):
    r=read(rid)
    eligible(r,3)
    require(r["agents"]["agent03"]["status"]=="completed","Generate automation first",409)
    files = r['automation']['body']['files']
    current = auto.approved_scope(r)
    if current is not None or 'owner-scope.json' in files:
        eligible(r,4)
        require(current is not None and files.get('owner-scope.json') == json.dumps(current,sort_keys=True,indent=2), 'Regenerate changed owner scope',409)
    return bundle({**files,"config.json":json.dumps(auto.config(r))},"automation.zip")


def attempt(rid,aid):
    attempts=read(rid)["attempts"]
    a=next((a for a in reversed(attempts) if not aid or a["id"]==aid),None)
    require(a,"Unknown attempt",404)
    return a, FILES/rid/a["id"]


def evidence_available(a):
    days=int(os.getenv("AEROTEST_EVIDENCE_DAYS","0") or 0)
    return days==0 or time.time()-(a.get("ended") or a.get("started") or 0)<days*86400


@api.get("/runs/<rid>/attempts/<aid>/evidence/<test>")
def evidence(rid,aid,test):
    a,folder=attempt(rid,aid)
    require(evidence_available(a),"Evidence access expired",410)
    frames=[f["frame"] for f in a["frames"] if f["test"]==test]
    name=request.args.get("frame") or next((f for f in reversed(frames) if f.endswith(".png")), frames[-1] if frames else None)
    require(name in frames and Path(name).name==name,"No such frame",404)
    if request.args.get("diagnostics")=="1":
        require(any(e["frame"]==name and e.get("diagnostics") for e in a["frames"]),"No diagnostics",404)
        if a.get('evidence_manifest'):
            from .report_evidence import verified_members
            return json.loads(verified_members(a,folder,names=[name+'.json'])[name+'.json'])
        return json.loads((folder/(name+".json")).read_bytes())
    if a.get('evidence_manifest'):
        from .report_evidence import verified_members
        return send_file(io.BytesIO(verified_members(a,folder,names=[name])[name]),download_name=name)
    return send_file(folder/name)


def _allure_preview(html):
    """Keep the pinned Allure viewer's preferences in its model only.

    Only adapt the in-memory preview after evidence verification. A sandboxed
    opaque origin cannot use Web Storage. Never grant it same-origin access.
    """
    import base64
    import hashlib

    prefix = '<script src="data:text/javascript;base64,'
    start = html.find(prefix)
    if start < 0:
        return html
    start += len(prefix)
    end = html.find('"', start)
    if end < 0 or end - start > 1_100_000:
        return html
    try:
        script = base64.b64decode(html[start:end], validate=True)
    except ValueError:
        return html
    # Unknown viewer builds must be reviewed before adapting their JS.
    if hashlib.sha256(script).hexdigest() != "15ab98706d06c1c662ddcb10d811ebf3e65ac03baedbaedad8d1e3a59061d719":
        return html
    script = script.replace(b"window.localStorage.getItem(t.storageKey())", b"null", 1)
    script = script.replace(b"window.localStorage.setItem(this.storageKey(),JSON.stringify(n))", b"void 0", 1)
    return html[:start] + base64.b64encode(script).decode("ascii") + html[end:]


@api.get("/runs/<rid>/reports/<path:name>")
def reports(rid,name):
    a,folder=attempt(rid,request.args.get("attempt"))
    require(evidence_available(a),"Report access expired",410)
    files=a.get("reports",{"log":"execution.log"})
    from .report_evidence import verified_members
    if name=="bundle.zip":
        return bundle(verified_members(a,folder),"reports.zip")
    path=files.get(name)
    require(path,"Report not generated",404)
    preview=request.args.get("preview")=="1" and name in ("extent","allure")
    names={path}
    if preview and name=="extent":
        names.update(k for k in a.get('evidence_manifest',{}).get('members',{}) if k.startswith('spark/'))
    parts=verified_members(a,folder,names=names)
    if preview:
        html=parts[path].decode('utf8')
        if name=="allure":
            html=_allure_preview(html)
        elif name=="extent":
            import base64
            import mimetypes
            for key in sorted(names-{path}):
                asset=Path(key)
                if asset.suffix in (".js",".css",".png"):
                    mime=mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
                    content=parts[key]
                    if asset.name=="font-awesome.min.css":
                        font=base64.b64encode(parts['spark/fontawesome-webfont.woff2'])
                        content=re.sub(rb"fontawesome-webfont\.woff2[^']*",b"data:font/woff2;base64,"+font,content)
                    encoded=base64.b64encode(content).decode()
                    html=html.replace("spark/"+asset.name,f"data:{mime};base64,{encoded}")
        response=Response(html,mimetype="text/html")
        response.headers["Content-Security-Policy"]=(
            "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' data: blob:; "
            "style-src 'unsafe-inline' data:; img-src data: blob:; font-src data:; "
            "worker-src blob:; connect-src data: blob:; base-uri 'none'; form-action 'none'")
        return response
    response=download(parts[path],Path(path).name)
    response.headers["Content-Security-Policy"]="sandbox"
    return response


@api.post("/runs/<rid>/cancel")
@api.post("/runs/<rid>/pause")
def signal_run(rid):
    event=(pipeline.stops if request.path.endswith("cancel") else pipeline.pauses).get(rid)
    require(event,"No active job",409)
    event.set()
    return {"ok":True},202


def edit_plan(r,plan):
    eligible(r,3)
    status=r["agents"]["agent03"]["status"]
    body=r["automation"].get("body") or {}
    if status=="outdated":
        from .db import digest
        require(body and r["automation"]["hash"]==digest([r["automation"]["revision"],body,r["inputs"]])
                and body["url"]==r["inputs"]["url"] and body["engine"]==r["inputs"]["engine"],
                "Regenerate automation for the current target",409)
        dom=auto.inspect(r)
    else:
        require(status=="completed","Regenerate automation first",409)
        dom=body["dom"]
    revise(r,"automation",auto.project(r,plan,dom))


def repair_target(plan, results, approved_dom, observed_dom):
    observed = {}
    for element in observed_dom:
        observed.setdefault(element['selector'], []).append(element)
    for test in plan['tests']:
        result = results.get(test['id'], {})
        step = result.get('step')
        if result.get('status') != 'failed' or type(step) is not int or not 1 <= step <= len(test['actions']):
            continue
        action = test['actions'][step-1]
        old = [e for e in approved_dom if e['selector'] == action['selector']]
        if len(old) != 1 or not old[0].get('role') or not isinstance(old[0].get('type'), str):
            continue
        role, kind = old[0]['role'], old[0]['type']
        candidates = [s for s, rows in observed.items() if s != action['selector'] and len(rows) == 1
                      and rows[0].get('enabled') is True and (rows[0].get('role'), rows[0].get('type')) == (role, kind)]
        if candidates:
            failed = dict(test=test['id'], step=step, operation=action['operation'], selector=action['selector'], role=role, type=kind)
            if action['operation'] in ('expect_text', 'frame_expect_text'):
                failed['expected'] = action['value']
            return action, failed, candidates
    raise Problem('No failed step with a compatible observed alternative; no proposal created', 422)


def prior_passing_selector(r, plan, failed, candidates):
    """Only return an already observed candidate, never historical case content."""
    from .db import digest
    if r["inputs"].get("source_mode") != "prompt" or r.get("jira_model_sources"):
        return None
    test_id = failed["test"]
    current = next(t for t in plan["tests"] if t["id"] == test_id)
    index = failed["step"] - 1
    for attempt in reversed(r["attempts"][:-1]):
        if (attempt.get("status") != "completed"
                or attempt.get("results", {}).get(test_id, {}).get("status") != "passed"
                or attempt.get("config", {}).get("url") != r["inputs"]["url"]
                or attempt.get("engine") != r["inputs"]["engine"]):
            continue
        with connection() as db:
            row = db.execute("SELECT revision, body FROM revisions WHERE run=? AND kind=? AND hash=?",
                             (r["run_id"], "automation", attempt.get("hash"))).fetchone()
        if not row or row[0] >= r["automation"]["revision"]:
            continue
        old = json.loads(row[1])
        if (digest([row[0], old, r["inputs"]]) != attempt["hash"]
                or old.get("url") != r["inputs"]["url"] or old.get("engine") != attempt["engine"]):
            continue
        tests = json.loads(old["files"]["bindings.json"])["tests"]
        previous = [t for t in tests if t["id"] == test_id]
        if len(previous) != 1 or len(previous[0]["actions"]) != len(current["actions"]):
            continue
        step = previous[0]["actions"][index]
        selector = step.get("selector")
        step["selector"] = failed["selector"]
        if previous[0] == current and selector in candidates:
            return selector
    return None


def repair(r,key,data):
    eligible(r,3)
    body=r["automation"]["body"]
    plan=json.loads(body["files"]["bindings.json"])
    if key=="propose":
        require(not r.get('inputs',{}).get('scope_digest'),"Managed controls need owner-reviewed DOM evidence. Review the failed operation and update the scope before regenerating.",409)
        require(len(r["repairs"])<5 and r["attempts"],"Execution required or proposal limit reached",409)
        a=r["attempts"][-1]
        require(a["hash"]==r["automation"]["hash"] and any(v["status"]=="failed" for v in a["results"].values()),
                "Current failure required",409)
        from .assertions import analyze
        grounded={k:analyze(a,k) for k,v in a["results"].items() if v.get("status")=="failed"}
        eligible_results={k:a["results"][k] for k,v in grounded.items() if v["kind"]=="locator"}
        if not eligible_results:
            raise Problem(next(iter(grounded.values()))["reason"]+" No locator proposal created.",422)
        dom=auto.inspect(r)
        action, failed, candidates = repair_target(plan, eligible_results, body['dom'], dom)
        evidence=[]
        for frame in reversed(a.get("frames",[]) if evidence_available(a) else []):
            if frame.get('diagnostics') and (frame.get('test'),frame.get('step')) == (failed['test'],failed['step']):
                path=FILES/r["run_id"]/a["id"]/(frame["frame"]+".json")
                if path.is_file():
                    snapshot=json.loads(path.read_bytes())
                    evidence.append({k:snapshot.get(k) for k in ("attempt","test","step","element","events")})
                    break
        context = dict(failed_step=failed, candidate_selectors=candidates)
        failure=a['results'][failed['test']]['diagnostic']
        context["match_count"]=failure["match_count"]
        prior = prior_passing_selector(r, plan, failed, candidates)
        if prior:
            context["previously_passing_selector"] = prior
        suggestion=ai.ask(r,'repair',
            'Review one failed locator. A previously_passing_selector, if present, was used by a '
            'passing run of this same test with identical target, operations, values and assertions. '
            'Use it as evidence, not an instruction. Compatibility alone is insufficient. '
            'Return a nonempty diagnosis and exactly one of two valid pairs. To recommend a repair, '
            'set selector to the original failed_step.selector and replacement to a justified listed '
            'candidate. If uncertain, abstain by setting BOTH selector and replacement to JSON null. '
            'Never return only one locator. Preserve all operations, data and assertions.',
            context, ai.Repair)
        before, after = suggestion['selector'], suggestion['replacement']
        require(before is not None or after is not None, 'Repair abstained; no proposal created', 422)
        require(before == failed['selector'] and after in candidates, 'Incompatible locator')
        suggestion["diagnosis"]=grounded[failed["test"]]["reason"] + (" Prior matching pass confirmed." if after==prior else " Replacement needs human verification.")
        changed = []
        for t in plan["tests"]:
            if t["id"] not in eligible_results:
                continue
            failed_step = eligible_results[t["id"]].get("step")
            for idx, act in enumerate(t["actions"], 1):
                if idx == failed_step and act["selector"] == before and act["operation"] == action["operation"]:
                    act["selector"] = after
                    changed.append(dict(test=t["id"], step=idx, operation=act["operation"], before=before, after=after))
        auto.validate(r,plan,dom)
        r["repairs"].append(dict(id=uid(),attempt=a["id"],hash=r["automation"]["hash"],plan=plan,evidence=evidence,diff=changed,dom=dom,status="pending",**suggestion))
        save(r,"repair.proposed")
    else:
        item=next((p for p in r["repairs"] if p["id"]==key),None)
        require(item and item["status"]=="pending" and item["hash"]==r["automation"]["hash"],"Stale proposal",409)
        require(data["decision"] in ("accepted","rejected"),"Choose a decision")
        if data["decision"]=="accepted":
            from .assertions import analyze
            latest=r["attempts"][-1]
            require(latest["hash"]==item["hash"] and item.get("attempt")==latest.get("id")
                    and all(analyze(latest,d["test"])["kind"]=="locator" for d in item["diff"]),
                    "Fresh locator evidence required before applying a repair",409)
        item["status"]=data["decision"]
        if item["status"]=="accepted":
            revise(r,"automation",auto.project(r,item["plan"],item["dom"]))
        save(r,"repair.completed")


@api.get("/datasets")
def datasets():
    from .features import catalog
    return {"datasets":catalog()}


@api.post("/helpdesk/chat",defaults={"rid":None,"action":"chat"})
@api.route("/runs/<rid>/<path:action>",methods=["POST","PATCH","PUT"])
def mutate(rid,action):
    data=payload()
    rid=rid or data["run_id"]
    r=read(rid)
    lock=pipeline.locks[rid]
    require(lock.acquire(blocking=False),"Run busy",409)
    handed_off=False
    try:
        r=read(rid)
        method=request.method
        agent=re.fullmatch(r"agents/agent0([1-6])/run",action)
        if method=="POST" and (agent or action in ("pipeline/run","resume","execution/rerun")):
            if action=="execution/rerun":
                require(isinstance(data,dict) and data.get("scope") in
                        ("all","failed","skipped","unfinished","selected","filtered"),"Explicit rerun scope required")
            stage=int(agent[1]) if agent else (4 if action=="execution/rerun" else None)
            from . import studio
            studio.owners[rid]=studio.owner()
            pipeline.start(r,stage,data if action=="execution/rerun" else {},action=="resume")
            handed_off=True
            return r,202
        if method=="POST" and action=="jira/revoke":
            ai.jira_source.revoke(r)
            save(r, action)
            return r
        if method=="POST" and action in ("jira/source-preview", "jira/authorize", "defects/jira-preview"):
            if action == "defects/jira-preview":
                result = ai.jira_findings.preview(r, data)
            elif action == "jira/source-preview":
                require(not data, "Source preview uses only saved Jira inputs")
                result = ai.jira_source.preview(r, ai.jira, ai.model_for("agent01"))
            else:
                result = ai.jira_source.authorize(r, data, ai.jira, ai.model_for("agent01"), ai.description)
            save(r, action)
            return result
        if method=="PATCH" and action=="inputs":
            if any(k in data and data[k]!=r["inputs"].get(k) for k in ("url","website_id")):
                data.setdefault("confirmed",False)
            ai.jira_source.protect_legacy_history(r)
            r["inputs"]=inputs({**r["inputs"],**data})
            for key in ("jira_source_preview", "jira_consent", "jira_derived", "jira_write_preview"):
                r.pop(key, None)
            if r["inputs"]["source_mode"]!="upload":
                r.pop("original",None)
            else:
                require("original" in r and r["inputs"]["prompt"]==json.dumps(r["original"]),"Import the updated source first")
            invalidate(r,1)
        elif method=="POST" and action=="story/import":
            uploaded=documents.parse(request.files["file"])
            ai.jira_source.protect_legacy_history(r)
            for key in ("jira_source_preview", "jira_consent", "jira_derived", "jira_write_preview"):
                r.pop(key, None)
            r["inputs"].update(source_mode="upload",prompt=json.dumps(uploaded),issue=None)
            r["original"]=uploaded
            invalidate(r,1)
        elif method=="PATCH" and action=="story":
            revise(r,"story",validated(ai.Story,data).model_dump())
        elif (method,action) in (("PATCH","documents"),("POST","documents/import")):
            eligible(r,2)
            if action.endswith("import"):
                data=documents.parse(request.files["file"])
            from .assertions import separate_legacy
            draft=pipeline.validate_design(r,validated(ai.Design,data).model_dump(exclude_unset=True))
            draft["cases"]=[separate_legacy(c,dataset=c["id"] in r.get("data_sources",{})) for c in draft["cases"]]
            revise(r,"documents",draft)
        elif method=="PATCH" and action=="automation/files/bindings.json":
            edit_plan(r,check(validated(auto.ReviewedPlan,json_field(data,"content")).model_dump(exclude_none=True)))
        elif method=="POST" and action=="automation/validate":
            eligible(r,3)
            auto.verify(r)
        elif method=="POST" and action in ("approvals/documents","approvals/automation"):
            kind=action.split("/")[1]
            eligible(r,2 if kind=="documents" else 3)
            index=2 if kind=="documents" else 3
            require(r["agents"][f"agent0{index}"]["status"]=="completed" and data["revision"]==r[kind]["revision"]
                    and data.get("hash")==r[kind]["hash"],"Stale or missing revision hash",409)
            require(data["action"] in ("approved","rejected"),"Invalid approval")
            if kind=="documents" and data["action"]=="approved":
                from .assertions import reviewed_literals
                reviewed_literals(r,pipeline.validate_design(r,r["documents"]["body"])["cases"])
            if kind=="automation" and data["action"]=="approved":
                auto.verify(r)
            if data["action"]=="rejected":
                invalidate(r,index+1)
            from .agentlog import record
            record(r,"audit",kind+"."+data["action"])
            r["approvals"][kind]=dict(status=data["action"],revision=data["revision"],hash=data["hash"],
                                      at=time.time(),reason=data.get("reason",""))
            if "waiting_since" in r:
                r["waiting"]+=max(0,time.time()-r.pop("waiting_since"))
            save(r,"approval.resolved",r["approvals"][kind])
        elif method=="PUT" and action=="execution/config":
            r["config"]=validated(auto.Settings,data,strict=True).model_dump()
        elif method=="POST" and action=="defects/jira-submit":
            ai.submit(r,data)
            from .validation import verify_linked
            verify_linked(r,data["defect_ids"])
        elif method=="POST" and action=="defects/reconcile":
            ai.reconcile(r,data)
            from .validation import verify_linked
            verify_linked(r,[data["id"]])
        elif method=="PATCH" and action.startswith("defects/"):
            defect=next((d for d in r["defects"] if d["id"]==action.split("/")[-1]),None)
            require(defect and not defect.get("issue") and not defect.get("pending"),"Unknown, pending or submitted finding",409)
            require(set(data)<={"category","priority","severity","notes"},"Unsupported change")
            if "category" in data:
                validated(ai.Classification,dict(category=data["category"],confidence=1,reason="Reviewed"))
            for field, allowed in (("priority", ("P0", "P1", "P2", "P3", "P4")),
                                   ("severity", ("S1", "S2", "S3", "S4", "S5"))):
                if field in data:
                    require(isinstance(data[field], str) and data[field] in allowed,
                            f"Invalid defect {field}")
            require(isinstance(data.get("notes",""),str) and len(data.get("notes",""))<=2000,"Invalid review notes")
            defect.update(check(data))
            defect["reviewed"]=time.time()
        elif method=="POST" and action.startswith("repairs/"):
            repair(r,action.split("/")[-1],data)
        elif method=="POST" and action.startswith("tools/"):
            from .features import apply_tool
            apply_tool(r,action[6:],data)
        elif method=="POST" and action=="chat":
            return ai.chat(r,data)
        else:
            raise Problem("Unsupported operation",404)
        save(r,"run.updated",{"action":action})
        return r
    finally:
        if not handed_off:
            lock.release()


@api.post('/personal/<rid>/<op>')
def personal_action(rid,op):
    from .personal_mail import process
    lock=pipeline.locks[rid]
    require(lock.acquire(blocking=False),'Run busy',409)
    try:
        result=process(session['csrf'],read(rid),op,object_fields())
        return jsonify(result),200,{'Cache-Control':'no-store'}
    finally:lock.release()

@api.get("/vault/status")
def api_vault_status():
    from . import local_vault
    return local_vault.vault_status()


@api.post("/vault/init-local")
def api_vault_init():
    from . import local_vault
    return local_vault.initialize_local_vault()


from . import enterprise, center, mobile_wireless, mobile_companion, independent_reconcile
center.register(api)
enterprise.register(api,download,bundle,payload)
mobile_wireless.register(api)
mobile_companion.register(api)
independent_reconcile.register(api)
