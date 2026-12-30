"""Reconcile final outcomes with independently collected evidence."""
import base64
from datetime import datetime, timezone
import json
import os
import re
import sqlite3
import time
from collections import Counter
from contextlib import closing
from pathlib import Path

from . import intelligence
from .report_evidence import checksum as file_hash


def external(path, attempt):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        return Counter(conn.execute("SELECT test,status FROM outcomes WHERE attempt=? LIMIT 101",(attempt,)))


def verify_report(r,a,folder,generated=False):
    generated = generated and not a.get('evidence_manifest') and not a.get('pending_members')
    expected = {key:v["status"] for key,v in a["results"].items()}
    native=dict(expected)
    mobile=a.get("notification",{})
    if mobile.get("test") and isinstance(mobile.get("passed"),bool):
        native[mobile["test"]]="passed" if mobile["passed"] else "failed"
    for cm in a.get("companion_notifications", []):
        if cm.get("test") and isinstance(cm.get("passed"), bool):
            native[cm["test"]] = "passed" if cm["passed"] else "failed"
    checks = {}
    conflicts=[]
    reasons={}
    def reconcile(source,observed):
        actual=Counter(observed)
        wanted=Counter((native if source in ("Allure","ExtentReports") else expected).items())
        for (test,status),n in (wanted-actual).items():
            conflicts.append(dict(source=source,test=test,expected=status,missing=n))
        for (test,status),n in (actual-wanted).items():
            # Never relay unknown strings from connected tools.
            conflicts.append(dict(source=source,test=test if test in native else "unknown",
                observed=status if status in ("passed","failed","blocked","cancelled","skipped") else "unknown",extra=n))
        return wanted==actual and bool(wanted)

    def compare(key,fn):
        try:
            checks[key]="match" if fn() else "mismatch"
        except Exception as exc:
            checks[key]="unavailable"
            if isinstance(exc,FileNotFoundError):
                reasons[key]="Required artifact is missing"
            elif isinstance(exc,PermissionError) or getattr(exc,"status",None)==403:
                reasons[key]="Read permission denied"
            elif isinstance(exc,sqlite3.Error):
                reasons[key]="Cannot read outcomes(attempt,test,status) from the configured database"
            elif getattr(exc,"status",None)==429:
                reasons[key]="Provider rate limit"
            elif key.startswith(("Jira ","Source story")):
                reasons[key]="Jira record inaccessible or credentials missing"
            elif key=="JUnit":
                reasons[key]="Invalid JUnit XML, unsafe link, missing name or file over 5 MB"
            else:
                reasons[key]="Missing or invalid evidence field or unreadable artifact"

    def logs():
        with (folder/"execution.log").open(encoding="utf8") as stream:
            actual={e["test"]:e for e in map(json.loads,stream) if "test" in e and "status" in e}
        ok=reconcile("Execution log",[(k,v["status"]) for k,v in actual.items()])
        for key in actual.keys() & expected.keys():
            for field in ("at","duration","step","error","retry","actual","expected","diagnostic"):
                if actual[key].get(field)!=a["results"][key].get(field):
                    conflicts.append(dict(source="Execution log",test=key,field=field))
                    ok=False
        return ok

    def allure():
        observed = {}
        for p in (folder/"allure-results").glob("*-result.json"):
            item=json.loads(p.read_bytes())
            name=item["name"]
            if name not in observed or item.get("stop",0)>observed[name].get("stop",0):
                observed[name]=item
        actual={k:v["status"] for k,v in observed.items()}
        names={("case_"+k.replace("-","_") if a.get("engine")=="java" or
                (not a.get("engine") and any(n.startswith("case_") for n in actual))
                else f"test_requirement[{k}]"):k for k in expected}
        ok = reconcile("Allure",[(names.get(k,k),v) for k,v in actual.items()])
        content=(folder/a['reports']['allure']).read_text(encoding='utf8')
        cases=[]
        for payload in re.findall(r"\bd\('data/test-cases/[\w-]+\.json','([A-Za-z0-9+/=]+)'\)",content):
            case=json.loads(base64.b64decode(payload,validate=True))
            if not case.get('retry'):
                cases.append(case)
        rendered=reconcile('Allure',[(names.get(c['name'],c['name']),c['status']) for c in cases])
        for case in cases:
            raw=observed.get(case['name'],{})
            t=case['time']
            if t['start']!=raw.get('start') or t['stop']!=raw.get('stop') or t['duration']!=t['stop']-t['start']:
                rendered=False
        payload=re.search(r"\bd\('widgets/summary.json','([A-Za-z0-9+/=]+)'\)",content)
        if not payload:
            return False
        stats=json.loads(base64.b64decode(payload[1],validate=True))['statistic']
        return ok and rendered and stats['total']==len(native) and all(stats.get(k,0)==n for k,n in Counter(native.values()).items())

    def extent():
        content=(folder/a["reports"]["extent"]).read_text(encoding="utf8")
        from .report_evidence import intervals
        timings=intervals(a)
        outcomes=[]
        correct=True
        for section in content.split('<li class="test-item"')[1:]:
            status=re.search(r'\bstatus="(\w+)"',section)[1]
            name=re.search(r'<p class="name">([\w-]+)</p>',section)[1]
            outcomes.append((name,{"fail":"failed","pass":"passed","skip":"skipped"}[status]))
            start,stop=timings[name]
            badge=re.search(r"class='badge badge-default'>(\d+):(\d+):(\d+):(\d+)</span>",section)
            if not badge:
                return False
            hr,minute,sec,ms=map(int,badge.groups())
            correct &= ((hr*60+minute)*60+sec)*1000+ms == stop-start
            for color,epoch in [('success',start),('danger',stop)]:
                date=re.search(r"class='badge badge-"+color+r"'>([^<]+)</span>",section)
                if not date:
                    return False
                correct &= datetime.strptime(' '.join(date[1].upper().split()),'%m.%d.%Y %I:%M:%S %p').replace(tzinfo=timezone.utc).timestamp()==epoch//1000
        timeline=re.search(r'var timeline\s*=\s*(\{[^}]*\})',content)
        if not timeline or not timings:
            return False
        correct &= json.loads(timeline[1])=={k:(stop-start)/1000 for k,(start,stop) in timings.items()}
        for label,epoch in [('Started',min(t[0] for t in timings.values())),('Ended',max(t[1] for t in timings.values()))]:
            stamp=datetime.fromtimestamp(epoch/1000,timezone.utc).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]+' UTC'
            correct &= bool(re.search(label+r'</p>\s*<h3>'+re.escape(stamp)+r'</h3>',content))
        counts=Counter(native.values())
        for label,status in [('Tests Passed','passed'),('Tests Failed','failed')]:
            correct &= bool(re.search(label+r'</p>\s*<h3>'+str(counts[status])+r'</h3>',content))
        return reconcile("ExtentReports",outcomes) and correct

    compare("ExtentReports results",extent)
    compare("Metrics",lambda: bool(expected) and dict(Counter(expected.values()))==a["metrics"]["counts"])
    if "notification" in a:
        passed=a["notification"].get("passed")
        checks["Android notification"]="unavailable" if passed is None else "match"
        if mobile.get("capture_error"):
            checks["Android evidence"]="unavailable"
    compare("Execution log",logs)
    compare("Allure results",allure)
    for key in ("log","extent","allure"):
        def integrity():
            path=folder/a["reports"][key]
            current=file_hash(path)
            if generated:
                a.setdefault("checksums",{})[key]=current
            return path.stat().st_size>0 and current==a["checksums"][key]
        compare(key+" integrity",integrity)
    from .db import digest
    for f in a.get("frames",[]):
        name=f["frame"]
        def evidence():
            path=folder/name
            if path.parent!=folder or path.is_symlink():
                return False
            current=file_hash(path)
            if generated:
                a.setdefault("evidence_hashes",{})[name]=current
            return current==a["evidence_hashes"][name]
        compare("Screenshot "+name,evidence)
    manifest=digest({k:a.get(k) for k in ("id","hash","config","results","datasets","bindings","evidence_hashes","checksums")})
    if mobile:
        manifest=digest([manifest,mobile])
    if generated:
        a["manifest"]=manifest
    compare("Attempt manifest",lambda:manifest==a["manifest"])
    if a.get('evidence_manifest'):
        from .report_evidence import verified_members
        def finalized():
            from .db import Problem
            try:
                verified_members(a,folder,names=())
                return True
            except Problem:
                return False
        compare('Finalized evidence',finalized)
    elif not generated:
        checks['Finalized evidence']='unavailable'
        reasons['Finalized evidence']='No post-triage evidence seal for this attempt'
    for key,link in a.get("datasets",{}).items():
        def mapped():
            c=next(c for c in a["cases"] if c["id"]==key)
            from .db import connection
            from .tdm import matches_row
            with connection() as conn:
                row=conn.execute("SELECT body FROM profiles WHERE kind='dataset' AND id=?",(link["id"],)).fetchone()
            if not row:
                return False
            return key in expected and matches_row(json.loads(row[0]),link,c,a.get("bindings",{}).get(key,[]))
        compare("Dataset "+key,mapped)
    for d in r["defects"]:
        if d.get("attempt")==a["id"] and d.get("test"):
            compare("Defect "+d["id"],lambda:native.get(d["test"])=="failed")
    directory=os.getenv("AEROTEST_JUNIT_DIR")
    if directory:
        def junit():
            from defusedxml import ElementTree
            source=Path(directory)/(a["id"]+".xml")
            if source.is_symlink() or source.stat().st_size>5000000:
                raise ValueError()
            doc=ElementTree.parse(source)
            return reconcile("JUnit",[(t.attrib["name"],"failed" if t.find("failure") is not None or
                t.find("error") is not None else "skipped" if t.find("skipped") is not None else "passed")
                for t in doc.iter("testcase")])
        compare("JUnit",junit)
    else:
        checks["JUnit"]="not configured"
    path=os.getenv("AEROTEST_VALIDATION_DB")
    if path:
        compare("SQLite",lambda:reconcile("SQLite",external(path,a["id"])))
    else:
        checks["SQLite"]="not configured"
    linked=[d["issue"] for d in r["defects"] if d.get("attempt")==a["id"] and d.get("issue")]
    if not linked:
        checks["Jira"]="no linked defects"
    story=a.get("story_issue")
    if story:
        compare("Source story",lambda:intelligence.jira("issue/"+story,params={"fields":"status"})["key"]==story)
    for issue in linked:
        def jira_status():
            fields=intelligence.jira("issue/"+issue,params={"fields":"status,issuelinks"})["fields"]
            if story and not any(link.get(side,{}).get("key")==story for link in fields.get("issuelinks",[])
                                 for side in ("inwardIssue","outwardIssue")):
                return False
            status=fields["status"]
            return status["statusCategory"]["key"]==os.getenv("AEROTEST_JIRA_CATEGORY","new")
        compare("Jira "+issue,jira_status)
    values=set(checks.values())
    status=("Mismatch" if "mismatch" in values else "Unavailable" if "match" not in values
            else "Partial" if values!={"match"} else "Verified")
    for key,value in checks.items():
        if value in ("mismatch","unavailable") and not any(x["source"]==key for x in conflicts):
            conflicts.append(dict(source=key,reason=value))
        if value!="match":
            reasons.setdefault(key,{"no linked defects":"No Jira issue linked to this attempt",
                                    "not configured":"External source not configured",
                                    "unavailable":"No completed assertion or capture available",
                                    "mismatch":"Source differs from the recorded attempt"}.get(value,value))
    a["validation"]=dict(at=time.time(),checks=checks,status=status,reasons=reasons,discrepancies=conflicts)


def verify_linked(r,ids):
    attempts={d.get("attempt") for d in r["defects"] if d["id"] in ids and d.get("issue")}
    from .db import FILES
    for a in r["attempts"]:
        if a["id"] in attempts and a.get("reports"):
            verify_report(r,a,FILES/r["run_id"]/a["id"])

