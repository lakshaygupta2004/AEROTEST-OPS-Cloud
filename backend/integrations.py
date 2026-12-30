"""Explicit Live actions. Transport details and device payloads stay server-side."""
import json
import base64
import hashlib
import hmac
import io
import subprocess
import secrets
import zipfile

_preview_key = secrets.token_bytes(32)
from . import db,agentlog
import os
import re
import time
from urllib.parse import urlsplit

import requests

from .db import Problem, require, save, uid


def send_mail(url, arguments, action="mail"):
    parsed=urlsplit(url)
    require(parsed.hostname and not parsed.username and (parsed.scheme=="https" or
            (parsed.scheme=="http" and parsed.hostname in ("localhost","127.0.0.1","::1"))),
            "Configure a trusted Outlook MCP endpoint",503)
    headers={"Accept":"application/json, text/event-stream"}
    if os.getenv("OUTLOOK_MCP_TOKEN"):
        headers["Authorization"]="Bearer "+os.environ["OUTLOOK_MCP_TOKEN"]

    def rpc(method,params,number=None):
        msg=dict(jsonrpc="2.0",method=method,params=params)
        if number:
            msg["id"]=number
        with requests.post(url,json=msg,headers=headers,timeout=15,stream=True,allow_redirects=False) as res:
            require(200<=res.status_code<300,"Outlook MCP request failed",502)
            if not number:
                return
            if number==1 and res.headers.get("Mcp-Session-Id"):
                headers["Mcp-Session-Id"]=res.headers["Mcp-Session-Id"]
            if "text/event-stream" in res.headers.get("Content-Type",""):
                replies=(json.loads(line[5:]) for line in res.iter_lines() if line.startswith(b"data:"))
            else:
                replies=[res.json()]
            for reply in replies:
                if reply.get("id")==number and "result" in reply:
                    return reply["result"]
            raise Problem("Missing Outlook MCP result",502)

    version="2025-06-18"
    result=rpc("initialize",dict(protocolVersion=version,capabilities={},
                                clientInfo=dict(name="aerotest",version="1")),1)
    require(result["protocolVersion"]==version,"Unsupported MCP version",502)
    headers["MCP-Protocol-Version"]=version
    rpc("notifications/initialized",{})
    names={"mail":os.getenv("OUTLOOK_MCP_TOOL","send_mail"),"draft":os.getenv("OUTLOOK_MCP_DRAFT","create_draft"),
           "queue":os.getenv("OUTLOOK_MCP_SCHEDULE","schedule_mail")}
    if action=="probe":
        tools=rpc("tools/list",{},2)["tools"]
        return {k:any(t.get("name")==v and t.get("inputSchema",{}).get("type")=="object" for t in tools)
                for k,v in names.items()}
    result=rpc("tools/call",dict(name=names[action],arguments=arguments),2)
    flag={"mail":"sent","draft":"drafted","queue":"scheduled"}[action]
    return not result.get("isError") and result.get("structuredContent",{}).get(flag) is True


def message(r,kind):
    require(kind in ("Report","Defects","Update","Support","Failure","Approval","Summary"),"Choose a notification")
    lines=["Run "+r["run_id"],"Defects "+str(len(r["defects"]))]
    if r["attempts"]:
        latest=r["attempts"][-1]
        lines.extend(["Attempt "+latest["id"],json.dumps(latest.get("metrics",{}).get("counts",{})),
                      "Recorded validation (not a live provider check): "+latest.get("validation",{}).get("status","Pending"),
                      "Manifest "+latest.get("manifest","unavailable")])
    if kind=="Report":
        require(r["attempts"] and r["attempts"][-1].get("reports"),"Generate a report first",409)
        a=r["attempts"][-1]
        lines.extend(["Attempt "+a["id"],json.dumps(a["metrics"]["counts"],sort_keys=True)])
        lines.extend(k+" "+v["status"] for k,v in sorted(a["results"].items()))
    elif kind=="Defects":
        require(r["defects"],"No defects to share",409)
        lines.extend(" ".join([d["test"],d["priority"],d.get("issue") or d["id"]]) for d in r["defects"])
    elif kind=="Support":
        require(r.get("tickets"),"No requests")
        lines.extend(t["id"]+" "+t["history"][-1]["status"] for t in r["tickets"])
    elif kind=="Approval":
        lines.extend(k+" "+v["status"] for k,v in r["approvals"].items())
    else:
        if kind=="Failure":
            require(r["status"]=="failed" or any(a["status"]=="failed" for a in r["agents"].values()),"No failed pipeline")
        lines.extend(k+" "+v["status"] for k,v in r["agents"].items())
    def template(key,default):
        return os.getenv(key,default).replace("{kind}",kind).replace("{run}",r["run_id"])
    subject=template("OUTLOOK_SUBJECT","AEROTEST {kind}")
    require("\n" not in subject and "\r" not in subject,"Invalid subject")
    return db.check(dict(subject=subject,body=template("OUTLOOK_BODY","{kind}")+"\n"+"\n".join(lines)))


def devices():
    from .automation import safe_env
    result=subprocess.run(["adb","devices","-l"],env=safe_env(),capture_output=True,text=True,timeout=8,check=True)
    return [dict(alias=db.digest(parts[0])[:8],kind="Emulator" if parts[0].startswith("emulator-") else "Device",
                  state=parts[1]) for line in result.stdout.splitlines()[1:] if len(parts:=line.split())>=2
            and parts[1] in ("device","offline","unauthorized","recovery")]


def _android_target():
    return (os.getenv("AEROTEST_ANDROID_PACKAGE",""), os.getenv("AEROTEST_APPIUM_SESSION",""),
            os.getenv("AEROTEST_APPIUM","http://127.0.0.1:4723"))


def _notification_scope(spec, target, view):
    package, session, host = target
    port = re.fullmatch(r"http://(?:localhost|127\.0\.0\.1):([0-9]{1,5})", host)
    require(port and 0 < int(port[1]) <= 65535 and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)+", package)
            and re.fullmatch(r"[a-zA-Z0-9_-]+", session), "Configure a valid local Android target", 503)
    require(spec.get("operation") in ("present", "absent", "unique") and isinstance(spec.get("title"), str)
            and re.fullmatch(r"[\w .!?:-]{1,100}", spec["title"]) and isinstance(spec.get("content"), str)
            and isinstance(spec.get("capture"), bool), "Choose a synthetic notification assertion")
    require(not spec['capture'] or re.fullmatch(r"[a-zA-Z0-9_]+", view), "Configure a dedicated test-only view", 503)
    # An exact endpoint/session pair routes to one device. Keep the N2 evidence shape.
    return dict(device=db.digest([host, session]), app=db.digest(package),
                test=db.digest(['notification-review-v2', spec['operation'], spec['title'], spec['content'],
                                spec['capture'], view if spec['capture'] else None]))


def _schedule_notification(r, data):
    op = data.get('operation')
    if op == 'cancel':
        r.pop('next_notification', None)
        r.pop('notification_review', None)
        return
    target = _android_target()
    view = os.getenv('AEROTEST_ANDROID_EVIDENCE_ID', '')
    if op == 'confirm':
        review = r.get('notification_review') or {}
        require(set(data) == {'operation', 'id', 'confirmed'} and data['confirmed'] is True and
                review.get('id') and data['id'] == review['id'], 'Review this Android schedule first', 409)
        spec = review['assertion']
        scope = _notification_scope(spec, target, view)
        require(scope == review['scope'], 'Android target changed; review again', 409)
        r['next_notification'] = dict(spec, scope=scope, confirmed=True)
        del r['notification_review']
        return
    require(data.get('review') is True and set(data) <= {'operation', 'title', 'content', 'capture', 'review'},
            'Review this Android schedule first', 409)
    spec = dict(operation=op, title=data.get('title'), content=data.get('content', ''), capture=data.get('capture', False))
    scope = _notification_scope(spec, target, view)
    r['notification_review'] = dict(id=uid(), assertion=spec, scope=scope, endpoint=db.digest(target[2]))


def mobile(data, *, readiness=False, target=None):
    package,session,host=target if target is not None else _android_target()
    require(re.fullmatch(r"http://(?:localhost|127\.0\.0\.1):\d+",host) and
            re.fullmatch(r"[\w.-]+",package) and re.fullmatch(r"[\w-]+",session),
            "Configure a local Android Appium session and package",503)
    url=host+"/session/"+session
    op=data["operation"]
    title=data.get("title","")
    require(readiness or op in ("evidence","grant","revoke","present","absent","tap","dismiss","granted","denied","foreground","background","unique"),"Unknown notification action")
    require(data.get("confirmed") is True,"Confirm Android test",409)

    def command(path,args=None):
        response=requests.request("GET" if args is None else "POST",url+path,json=args,
                                  timeout=12,allow_redirects=False)
        require(response.status_code==200,"Appium action failed",502)
        return response.json()["value"]

    def script(name,**args):
        return command("/execute/sync",dict(script="mobile: "+name,args=[args]))

    if readiness:
        return script("queryAppState",appId=package)
    if op=="evidence":
        target=data.get("view", "")
        require(re.fullmatch(r"[a-zA-Z0-9_]+",target) and script("getCurrentPackage")==package,
                "Configure a dedicated test-only view",409)
        found=command("/elements",dict(using="id",value=package+":id/"+target))
        require(len(found)==1,"Expected one evidence view")
        key=found[0]["element-6066-11e4-a52e-4f735466cecf"]
        require(re.fullmatch(r"[\w-]+",key),"Invalid element")
        raw=base64.b64decode(command("/element/"+key+"/screenshot"),validate=True)
        require(len(raw)<4000000 and raw.startswith(b"\x89PNG\r\n\x1a\n"),"Expected small PNG")
        return raw
    if op in ("foreground","background"):
        state=script("queryAppState",appId=package)
        return state==4 if op=="foreground" else state in (2,3)
    if op in ("granted","denied"):
        return ("android.permission.POST_NOTIFICATIONS" in script("getPermissions",appPackage=package,type="granted"))==(op=="granted")
    if op in ("grant","revoke"):
        permission="android.permission.POST_NOTIFICATIONS"
        script("changePermissions",appPackage=package,permissions=[permission],action=op)
        return (permission in script("getPermissions",appPackage=package,type="granted"))==(op=="grant")
    require(re.fullmatch(r"[\w .!?:-]{1,100}",title),"Use a simple synthetic notification title")
    for i in range(6):
        events=script("getNotifications")["statusBarNotifications"]
        matches=[e for e in events if e.get("packageName")==package and not e.get("isRemoved")
                 and e.get("notification",{}).get("title")==title]
        if matches or i==5:
            break
        time.sleep(1)
    if data.get("content"):
        matches=[e for e in matches if e["notification"].get("text")==data["content"]]
    if op=="unique":
        return len(matches)==1
    if op not in ("tap","dismiss"):
        return bool(matches)==(op=="present")
    same_title=[e for e in events if not e.get("isRemoved") and e.get("notification",{}).get("title")==title]
    require(len(matches)==len(same_title)==1,"Expected one matching active notification",409)
    script("openNotifications")
    elements=command("/elements",dict(using="xpath",value=f'//*[@text="{title}"]'))
    require(len(elements)==1,"Ambiguous notification title",409)
    element=elements[0]["element-6066-11e4-a52e-4f735466cecf"]
    require(re.fullmatch(r"[\w-]+",element),"Invalid device element",502)
    if op=="dismiss":
        script("swipeGesture",elementId=element,direction="right",percent=.9)
        for _ in range(6):
            time.sleep(.5)
            if not any(not e.get("isRemoved") and e.get("packageName")==package and
                       e.get("notification",{}).get("title")==title
                       for e in script("getNotifications")["statusBarNotifications"]):
                return True
        return False
    command("/element/"+element+"/click",{})
    for _ in range(6):
        if script("getCurrentPackage")==package:
            return not data.get("activity") or script("getCurrentActivity")==data["activity"]
        time.sleep(.5)
    return False


def check_after_run(r,attempt):
    spec=r.pop("next_notification",None)
    if not spec:
        return
    spec = spec if isinstance(spec, dict) else {}
    operation = spec.get('operation')
    result=dict(operation=operation if operation in ('present', 'absent', 'unique') else 'unavailable',
                attempt=attempt["id"],test="ANDROID_"+attempt["id"],at=time.time())
    target = _android_target()
    view = os.getenv('AEROTEST_ANDROID_EVIDENCE_ID', '')
    try:
        scope = _notification_scope(spec, target, view)
        require(spec.get('confirmed') is True and scope == spec.get('scope'), 'Review this Android schedule again', 409)
        passed = mobile(spec, target=target)
        require(isinstance(passed, bool), "Expected a completed Android assertion", 502)
        result["passed"] = passed
        from .jira_findings import notification_binding
        result["scope"] = scope
        result["binding"] = notification_binding(attempt, result)
    except Exception:
        result["error"]="Device unavailable or check incomplete"
    result["elapsed_ms"]=round((time.time()-result["at"])*1000)
    if spec.get("capture") and "passed" in result:
        try:
            image=mobile(dict(operation="evidence",confirmed=True,view=view), target=target)
            name="android-view.png"
            (db.FILES/r["run_id"]/attempt["id"]/name).write_bytes(image)
            attempt["frames"].append(dict(test=result["test"],frame=name,at=time.time(),step=0))
            result["frame"]=name
        except Exception:
            result["capture_error"]="Dedicated view unavailable"
    status = "unavailable" if "error" in result else "passed" if result["passed"] else "failed"
    agentlog.record(r,"mobile",status,result["elapsed_ms"],attempt["id"],result["test"])
    attempt["notification"]=result
    r.setdefault("mobile_checks",[]).append(result)


def future(value):
    from datetime import datetime
    try:
        return value.endswith("Z") and datetime.fromisoformat(value).timestamp()>time.time()
    except (ValueError,AttributeError):
        return False


_MAIL_LIMIT = 2 * 1024 * 1024
_EXTENT_MEMBERS = ("extent.html", *("spark/" + name for name in (
    "FontAwesome.otf", "font-awesome.min.css", "fontawesome-webfont.eot", "fontawesome-webfont.svg",
    "fontawesome-webfont.ttf", "fontawesome-webfont.woff", "fontawesome-webfont.woff2", "jsontree.js",
    "logo.png", "spark-script.js", "spark-style.css")))


def _mail_scope(recipient):
    values = [recipient, *(os.getenv(k, "") for k in ("OUTLOOK_MCP_URL", "OUTLOOK_MCP_TOKEN", "OUTLOOK_MCP_TOOL",
                                                      "OUTLOOK_MCP_DRAFT", "OUTLOOK_MCP_SCHEDULE"))]
    return hmac.digest(_preview_key, json.dumps(values).encode(), "sha256").hex()


def _mail_revision(r):
    artifacts = [(r.get(k, {}).get('revision'), r.get(k, {}).get('hash'))
                 for k in ('story', 'documents', 'automation')]
    return db.digest([r['run_id'], artifacts, r.get('inputs'), r.get('approvals'), r.get('config')])


def _validation_snapshot(a):
    from collections import Counter

    members = a['evidence_manifest']['members']
    reports = {'log': 'execution.log', 'extent': 'extent.html', 'allure': 'allure/index.html'}
    checksums = {k: members[path] for k, path in reports.items()}
    frames = {f['frame']: members[f['frame']] for f in a.get('frames', [])}
    # Match validation.verify_report's recorded attempt manifest without recontacting its providers.
    manifest = db.digest({k: a.get(k) for k in ('id', 'hash', 'config', 'results', 'datasets', 'bindings',
                                                  'evidence_hashes', 'checksums')})
    if a.get('notification'):
        manifest = db.digest([manifest, a['notification']])
    v = a.get('validation') or {}
    checks = v.get('checks') or {}
    local = ('Execution log', 'Allure results', 'ExtentReports results', 'Metrics', 'Attempt manifest',
             'Finalized evidence', *(k+' integrity' for k in reports), *('Screenshot '+k for k in frames))
    require(a.get('reports') == reports and a.get('checksums') == checksums and a.get('evidence_hashes', {}) == frames
            and a.get('manifest') == manifest and a.get('metrics', {}).get('counts') == dict(Counter(
                result['status'] for result in a['results'].values())) and all(checks.get(k) == 'match' for k in local)
            and 'mismatch' not in checks.values() and v.get('status') in ('Partial', 'Verified')
            and (v['status'] == 'Verified') == (set(checks.values()) == {'match'})
            and type(v.get('at')) in (int, float) and 0 < v['at'] <= time.time(),
            'Report validation is missing or stale. Validate the current attempt first.', 409)
    return dict(run=a['evidence_manifest']['run'], attempt=a['id'], seal=a['evidence_seal'], validatedAt=v['at'],
                snapshot=db.digest(v), manifest=manifest, scope='Sealed local evidence; external checks as recorded')


def _mail_attachment(r, choice):
    from .report_evidence import verified_members

    require(choice in ('extent', 'extent_offline', 'validation', 'allure', 'bundle', 'cases_xlsx', 'execution_log'), 'Unknown report attachment')
    if choice == 'cases_xlsx':
        from . import documents
        body = (r.get('documents') or {}).get('body')
        require(body and body.get('cases'), 'Generate test cases before attaching spreadsheet', 409)
        content = documents.export(body, 'xlsx')
        require(0 < len(content) <= _MAIL_LIMIT, 'Report attachment exceeds the 2 MiB limit', 409)
        return dict(kind='cases_xlsx', run=r['run_id'], name='cases-' + r['run_id'][:8] + '.xlsx',
                    size=len(content), sha256=hashlib.sha256(content).hexdigest(), members=[]), content
    attempt = r["attempts"][-1]
    rid, aid = r["run_id"], attempt["id"]
    require(all(re.fullmatch(r"[a-f0-9]{32}", ident) for ident in (rid, aid)), "Invalid report identity", 409)
    folder = db.FILES / rid / aid
    require(folder.resolve() == folder, 'Invalid report location', 409)
    needed = (_EXTENT_MEMBERS if choice in ('extent', 'extent_offline') else
              ('allure/index.html',) if choice == 'allure' else
              ('execution.log',) if choice == 'execution_log' else
              None if choice == 'bundle' else ())
    files = verified_members(attempt, folder, names=needed, max_bytes=8 * 1024 * 1024)
    binding = _validation_snapshot(attempt)
    if choice == "validation":
        checked = db.check(dict(**binding, validation=attempt['validation'], checksums=attempt['checksums']))
        content = json.dumps(checked, sort_keys=True, separators=(",", ":")).encode()
        name, members = "validation.json", []
    elif choice == "execution_log":
        content = files["execution.log"]
        name, members = "execution-" + aid + ".log", ["execution.log"]
    elif choice == "allure":
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr(zipfile.ZipInfo("allure/index.html"), files["allure/index.html"], compress_type=zipfile.ZIP_DEFLATED)
        content = output.getvalue()
        name, members = "allure-" + aid + ".zip", ["allure/index.html"]
    elif choice == "bundle":
        output = io.BytesIO()
        included = []
        with zipfile.ZipFile(output, "w") as archive:
            for member in sorted(files):
                archive.writestr(zipfile.ZipInfo(member), files[member], compress_type=zipfile.ZIP_DEFLATED)
                included.append(member)
        content = output.getvalue()
        name, members = "evidence-" + aid + ".zip", included
    elif choice == "extent_offline":
        # Gmail blocks .js files inside .zip attachments (SMTP 552). Inline all verified
        # spark assets directly into one self-contained offline HTML inside the ZIP.
        import mimetypes
        from pathlib import Path
        html_doc = files["extent.html"].decode("utf8")
        for key in sorted(set(_EXTENT_MEMBERS) - {"extent.html"}):
            asset = Path(key)
            if asset.suffix in (".js", ".css", ".png"):
                mime = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
                raw_asset = files[key]
                if asset.name == "font-awesome.min.css" and "spark/fontawesome-webfont.woff2" in files:
                    font = base64.b64encode(files["spark/fontawesome-webfont.woff2"])
                    raw_asset = re.sub(rb"fontawesome-webfont\.woff2[^']*", b"data:font/woff2;base64," + font, raw_asset)
                encoded = base64.b64encode(raw_asset).decode("ascii")
                html_doc = html_doc.replace("spark/" + asset.name, f"data:{mime};base64,{encoded}")
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr(zipfile.ZipInfo("extent-offline.html"), html_doc.encode("utf8"), compress_type=zipfile.ZIP_DEFLATED)
        content = output.getvalue()
        name, members = "extent-offline-" + aid + ".zip", ["extent-offline.html"]
    else:
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            for member in _EXTENT_MEMBERS:
                archive.writestr(zipfile.ZipInfo(member), files[member], compress_type=zipfile.ZIP_DEFLATED)
        content = output.getvalue()
        name, members = "extent-" + aid + ".zip", list(_EXTENT_MEMBERS)
    limit = 6 * 1024 * 1024 if choice in ("allure", "bundle") else _MAIL_LIMIT
    limit_label = "6 MiB" if choice in ("allure", "bundle") else "2 MiB"
    require(0 < len(content) <= limit, f"Report attachment exceeds the {limit_label} limit", 409)
    return dict(kind=choice, **binding, name=name, size=len(content), sha256=hashlib.sha256(content).hexdigest(),
                members=members), content


def connect(r,op,data):
    try:
        if op=="devices":
            r["android_devices"]=devices()
            return
        if op=="probe":
            r["outlook_capabilities"]=dict(at=time.time(),scope=_mail_scope(os.getenv("OUTLOOK_REPORT_TO","")),
                                           **send_mail(os.getenv("OUTLOOK_MCP_URL",""),{},"probe"))
            return
        if op=="schedule":
            _schedule_notification(r, data)
            return
        if op=="mobile":
            require(data["operation"]!="evidence","Use scheduled capture")
            start=time.monotonic()
            result=mobile(data)
            r.setdefault("mobile_checks",[]).append(dict(operation=data["operation"],passed=result,elapsed_ms=round(1000*(time.monotonic()-start)),
                                                          at=time.time()))
            return
        require(op in ("preview", "mail", "draft", "queue"), "Unknown mail action")
        preview=message(r,data.get("kind"))
        revision = _mail_revision(r)
        recipient=os.getenv("OUTLOOK_REPORT_TO","")
        configured = re.fullmatch(r"[^@\s,;]+@[a-zA-Z0-9.-]+", recipient)
        scope = _mail_scope(recipient)
        if op=="preview":
            action = data.get('action')
            require(set(data) <= {'action', 'kind', 'attachment', 'sendAt'} and action in ('draft', 'mail', 'queue'),
                    'Choose draft, mail or queue for this preview')
            masked=recipient[:1]+"***@"+recipient.partition("@")[2] if configured else "Unconfigured"
            choice = data.get("attachment", False)
            choice = "validation" if choice is True else "none" if choice is False else choice
            require(choice in ("none", "validation", "extent"), "Choose a supported report attachment")
            require(choice == "none" or data["kind"] == "Report", "Choose Report to attach evidence")
            attachment, content = (None, None) if choice == 'none' else _mail_attachment(r, choice)
            send_at=data.get("sendAt","")
            if action == 'queue':
                require(data["kind"]=="Summary" and configured and future(send_at),"Select Summary, a recipient and future UTC time")
            else:
                require(send_at == '', 'A delivery time requires a scheduled summary')
            r["mail_preview"]=dict(**preview,action=action,revision=revision,sendAt=send_at,kind=data["kind"],id=uid(),recipient=masked,
                                   target=scope,attachment=attachment,at=time.time())
            if choice == 'validation':
                r['mail_preview']['validationPreview'] = json.loads(content)
            return
        draft=r.get("mail_preview",{})
        require(set(data) == {"confirmed", "id", "kind"} and data.get("confirmed") is True and draft.get("id") == data["id"]
                and draft.get('action') == op and draft.get('revision') == revision
                and draft.get("target") == scope and 0 <= time.time()-draft["at"] < 900 and draft["subject"]==preview["subject"]
                and draft["body"]==preview["body"] and draft["kind"]==data["kind"],
                "Review and approve a fresh preview",409)
        url=os.getenv("OUTLOOK_MCP_URL")
        require(url and configured,"Configure Outlook MCP and recipient",503)
        caps = r.get("outlook_capabilities", {})
        require(caps.get("scope") == scope and caps.get(op) and 0 <= time.time()-caps["at"] < 900,
                "Verify Outlook tools first",409)
        require(bool(draft.get("sendAt"))==(op=="queue"),"Review delivery time",409)
        if op=="queue":
            require(future(draft["sendAt"]),"Schedule has expired",409)
            preview["sendAt"]=draft["sendAt"]
        if draft["attachment"]:
            metadata, content = _mail_attachment(r, draft["attachment"]["kind"])
            require(metadata == draft["attachment"], "Report attachment changed. Review a new preview.", 409)
            preview["attachments"]=[dict(name=metadata["name"],contentBytes=base64.b64encode(content).decode("ascii"))]
        fingerprint=db.digest([op,recipient,preview])
        require(not any(x.get("fingerprint")==fingerprint and time.time()-x["at"]<900 for x in r.get("mail_history",[])),
                "Duplicate notification within 15 minutes",409)
        del r["mail_preview"]
        entry=dict(id=data["id"],sendAt=draft.get("sendAt"),action=op,fingerprint=fingerprint,kind=data["kind"],at=time.time(),status="unconfirmed")
        if draft["attachment"]:
            entry["attachment"] = {k: draft["attachment"][k] for k in
                                   ("attempt", "seal", "snapshot", "validatedAt", "name", "size", "sha256")}
        r.setdefault("mail_history",[]).append(entry)
        save(r,"mail.requested")
        if send_mail(url,dict(**preview,to=recipient),op):
            entry["status"]={"mail":"sent","draft":"drafted","queue":"scheduled"}[op]
    except Problem:
        raise
    except Exception:
        raise Problem("Integration unavailable or response unconfirmed. Check before retrying.",502) from None

