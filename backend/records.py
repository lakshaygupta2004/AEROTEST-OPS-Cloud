"""Allowlisted projections for local search. Never serialize raw run states."""
import json
from collections import Counter
from datetime import datetime
from . import db

KINDS = ("Cases","Results","Defects","Reports","Requirements","Scenarios","Datasets",
         "Support","Logs","Runs","Activity","Trends")
FIELDS = "run attempt Status Priority Severity Type Suite Outcome Browser Engine Website Jira Owner Agent Level".split()


def index_run(r,kind):
    rid=r["run_id"]
    inputs=r["inputs"]
    doc=r["documents"]
    cases=doc.get("body",{}).get("cases",[])
    attempts=r["attempts"]
    def row(key,title,at,status,detail,**values):
        return dict(id=key,title=title,run=rid,at=at or 0,Status=status,detail=detail,
                    **{"Engine":inputs.get("engine"),"Website":inputs.get("url"),
                       "Jira":inputs.get("issue"),**values})
    if kind=="Runs":
        yield row(rid,r["name"],r["created_at"],r["status"],dict(agents=r["agents"],
                  attempts=[dict(id=a["id"],metrics=a.get("metrics")) for a in attempts]))
    if kind=="Requirements":
        for i,criterion in enumerate(r["story"].get("body",{}).get("acceptance",[])):
            ids=[c["id"] for c in cases if c["requirement"]==criterion]
            yield row("AC-"+str(i+1),criterion,r["story"].get("at"),r["agents"]["agent01"]["status"],
                      dict(cases=ids,defects=[d["id"] for d in r["defects"] if d["test"] in ids]))
    if kind=="Support":
        for t in r.get("tickets",[]):
            h=t["history"][-1]
            yield row(t["id"],t["title"],h["at"],h["status"],t,Owner=h["owner"],
                      Priority=h["priority"],Severity=h.get("severity"),Jira=t.get("issue") or inputs.get("issue"))
    if kind=="Logs":
        for i,line in enumerate(r.get("agent_logs",[])):
            try:
                e=json.loads(line)
                yield row(e["correlation"],e["message"],datetime.fromisoformat(e["timestamp"]).timestamp(),
                          e["event"],e,Agent=e["agent"],Level=e["level"],attempt=e.get("attempt"))
            except (ValueError,KeyError):
                yield row(str(i),line,None,"legacy",dict(line=line),Agent=line.split()[0])
    if kind=="Trends":
        for c in cases:
            observations=[dict(attempt=a["id"],status=v["status"]) for a in attempts
                if a.get("hash")==r["automation"].get("hash") for v in a.get("trials",[dict(result,test=k) for k,result in a["results"].items()])
                if v.get("test")==c["id"]]
            counts=Counter(t["status"] for t in observations)
            if counts:
                yield row(c["id"],c["title"],doc.get("at"),"Flaky" if counts["failed"] and counts["passed"]
                          else "Consistent",dict(counts=counts,history=observations),Priority=c["priority"])
    def record(test,a=None,c=None,d=None):
        a=a or {}
        if c is None:
            c=next((x for x in a.get("cases",[]) if x["id"]==test),{})
        v=a.get("results",{}).get(test,{})
        if a.get("notification",{}).get("test")==test:
            c=dict(id=test,title="Android notification assertion",technique="Android",suite="Notifications")
            v=dict(a["notification"],status="passed" if a["notification"]["passed"] else "failed")
        related=[x for x in r["defects"] if x["test"]==test and x["attempt"]==a.get("id")]
        detail=dict(description=c.get("title"),case=c,result=v,defects=related,attempt=a.get("id"),assertions=a.get("bindings",{}).get(test),
                    script=a.get("script"),dataset=a.get("datasets",{}).get(test),
                    screenshots=[f["frame"] for f in a.get("frames",[]) if f.get("test")==test],
                    logs=[s for s in a.get("logs",[]) if json.loads(s).get("test")==test],
                    source_issue=a.get("story_issue",inputs.get("issue")))
        status=a.get("status")
        at=a.get("started")
        key=test
        title=c.get("title",test)
        if kind in ("Cases","Scenarios"):
            status=r["approvals"]["documents"]["status"]
            at=doc.get("at")
            if kind=="Scenarios":
                title=c["scenario"]
        if kind=="Reports":
            detail.update(reports=a["reports"],metrics=a.get("metrics"),validation=a.get("validation"))
            status=a.get("validation",{}).get("status","Pending")
        if d:
            key=d["id"]
            title=d["title"]
            at=d.get("at",at)
            status=d["category"]
            detail.update(defect=d,review=d.get("reviewed","Pending"),
                          submission=d.get("issue") or ("Pending" if d.get("pending") else "Unsubmitted"))
        return row(key,title,at,status,detail,attempt=a.get("id"),Priority=(d or c).get("priority"),
                   Severity=(d or c).get("severity"),Type=c.get("technique"),Suite=c.get("suite"),
                   Outcome=v.get("status"),Browser=a.get("config",{}).get("browser"),
                   Website=a.get("config",{}).get("url",inputs.get("url")),Engine=a.get("engine",inputs.get("engine")),
                   Jira=(d or {}).get("issue") or detail["source_issue"])
    if kind in ("Cases","Scenarios"):
        for c in cases:
            a=next((x for x in reversed(attempts) if x.get("hash")==r["automation"].get("hash")
                    and c["id"] in x["results"] and r["agents"]["agent04"]["status"]!="outdated"),None)
            yield record(c["id"],a,c)
    if kind in ("Results","Reports"):
        for a in attempts:
            if kind=="Results" or a.get("reports"):
                for test in a["results"]:
                    yield record(test,a)
        for ev in r.get("mobile_companion_evidence",[]):
            outcome = "passed" if ev.get("status") == "passed" else "failed"
            yield row(
                ev.get("test_id", ev.get("id", "MOB")),
                f"Mobile Companion Notification · {ev.get('marker', '')} ({ev.get('source_package', '')})",
                ev.get("imported_at", 0),
                ev.get("verification_origin", "offline_imported_device_evidence"),
                dict(mobile_companion=ev, report_url=f"/api/mobile/companion/evidence/{ev.get('id','')}/report"),
                Type="Android Companion",
                Suite="Notifications",
                Outcome=outcome,
                Engine="Zero-Debug Companion",
            )
    if kind=="Defects":
        for d in r["defects"]:
            a=next((a for a in attempts if a["id"]==d["attempt"]),None)
            yield record(d["test"],a,d=d)


def records(kind,rid):
    with db.connection() as conn:
        if kind=="Datasets":
            for (raw,) in conn.execute("SELECT body FROM profiles WHERE kind='dataset'"):
                x=json.loads(raw)
                if not rid or rid==x.get("run"):
                    yield dict(id=x["id"],run=x.get("run"),title=x["name"],at=x.get("at",0),
                               Status=x.get("status","Legacy"),Type=x.get("type"),detail=x)
        elif kind=="Activity":
            for seq,run,at,event in conn.execute("SELECT seq,run,at,kind FROM events WHERE ?='' OR run=?",(rid,rid)):
                yield dict(id=str(seq),title=event,Status=event,at=at,run=run,detail=dict(event=event))
        else:
            for (raw,) in conn.execute("SELECT state FROM runs WHERE ?='' OR id=?",(rid,rid)):
                yield from index_run(json.loads(raw),kind)


def search(q,export=False):
    kind=q.get("kind","Cases")
    sort=q.get("sort","at")
    db.require(kind in KINDS and sort in FIELDS+["at","id","title"],"Invalid record filter")
    from .request_fields import integer
    page=max(1,integer(q.get("page",1)))
    limit=max(1,min(100,integer(q.get("limit",25))))
    db.require(isinstance(q.get("search",""),str),"Expected a text search")
    term=q.get("search","").strip().casefold()
    try:
        start,end=float(q.get("from") or 0),float(q.get("until") or "inf")
    except (TypeError,ValueError,OverflowError):
        raise db.Problem("Expected numeric date bounds") from None
    db.require(0<=start<=end and start<8640000000000 and (not q.get("until") or end<8640000000000),
               "Check date range")
    rows=[]
    facets={key:Counter() for key in FIELDS}
    for x in records(kind,q.get("run","")):
        if not start<=x["at"]<=end or (q.get("id") and x["id"]!=q["id"]):
            continue
        if term and term not in json.dumps(x,ensure_ascii=False).casefold():
            continue
        if any(q.get(k) and x.get(k)!=q[k] for k in FIELDS):
            continue
        rows.append(x)
        for k in FIELDS:
            if x.get(k):
                facets[k][x[k]]+=1
    rows.sort(key=lambda x:(x.get(sort) or (0 if sort=="at" else ""),x["id"]),reverse=q.get("order")!="asc")
    return dict(total=len(rows),facets=facets,kinds=KINDS,rows=rows if export else rows[(page-1)*limit:page*limit])
