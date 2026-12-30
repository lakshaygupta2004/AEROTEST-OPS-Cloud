"""Live workspace operations under the existing run lock and CSRF checks."""
import json
import time

from . import db, pipeline
from .agentlog import record
from .db import require
from . import tdm
from .form_data import row_data
from .validation import verify_report


def catalog():
    with db.connection() as conn:
        return [json.loads(row[0]) for row in conn.execute(
            "SELECT body FROM profiles WHERE kind='dataset' ORDER BY rowid DESC")]


def field(data,key,limit=100):
    value=data[key]
    require(isinstance(value,str) and 0<len(value.strip())<=limit,"Check "+key)
    return value.strip()


def dataset(r,op,data):
    if op=="create":
        tdm.create(r,data)
    elif op=="approve":
        tdm.approve(data)
    elif op=="delete":
        with db.connection() as conn:
            require(conn.execute("DELETE FROM profiles WHERE kind='dataset' AND id=?",
                                 (data["id"],)).rowcount,"Unknown dataset",404)
    elif op=="apply":
        db.eligible(r,2)
        doc=r["documents"]
        require(doc.get("hash") and doc["hash"]==data["hash"] and
                r["agents"]["agent02"]["status"]=="completed","Refresh the current design",409)
        item=next((x for x in catalog() if x["id"]==data["id"]),None)
        require(item,"Unknown dataset",404)
        require(item.get("status")!="Draft","Approve this dataset version first",409)
        structured="inputs" in item["rows"][0]
        if structured:
            require(item["status"]=="Approved" and data.get("dataset_hash")==item["hash"]==tdm.dataset_digest(item)
                    and data.get("version")==item["version"],"Refresh the approved dataset version",409)
        links=r.setdefault("dataset_links",{})
        family=item.get("family",item["id"])
        require(data["case"] not in links,"Use an original case")
        cases=doc["body"]["cases"]
        base=next((c for c in cases if c["id"]==data["case"]),None)
        require(base,"Choose a base case")
        cases=[c for c in cases if links.get(c["id"],{}).get("family")!=family
               or links[c["id"]]["base"]!=base["id"]]
        prefix="D"+item["id"][:10]+"_"+db.digest(base["id"])[:10]
        copies=[dict(base,id=prefix+"_"+str(i),data=row_data(row),
                     expected=row["expected"],expected_ui_text=row["expected"],title=f"{base['title']} / {item['name']} {i}")
                for i,row in enumerate(item["rows"],1)]
        body=pipeline.validate_design(r,dict(cases=cases+copies))
        r.setdefault("data_sources",{}).update({c["id"]:item["hash"] for c in copies})
        for c in copies:
            links[c["id"]]=dict(id=item["id"],family=family,version=item.get("version",1),
                hash=item["hash"],environment=item.get("environment","local"),base=base["id"],
                selector=item.get("selector"),row_hash=db.digest([c["data"],c["expected"]]))
            if structured:
                links[c["id"]]["format"]="id-inputs-v1"
        db.revise(r,"documents",body)
    else:
        raise db.Problem("Unknown dataset operation",404)
    record(r,"tdm",op)


def ticket(r,data):
    tickets=r.setdefault("tickets",[])
    if data.get("id"):
        t=next((t for t in tickets if t["id"]==data["id"]),None)
        require(t,"Unknown request",404)
        require(len(t["history"])==data["version"],"Reload updated request",409)
    else:
        t=dict(id=db.uid(),title=field(data,"title"),history=[])
        tickets.append(t)
    require(data["status"] in ("Open","Investigating","Resolved") and
            data["priority"] in ("P0","P1","P2","P3","P4"),"Invalid request state")
    severity=data.get("severity","Medium")
    require(severity in ("Critical","High","Medium","Low"),"Unknown severity")
    if data.get("case"):
        require(any(c["id"]==data["case"] for c in r["documents"].get("body",{}).get("cases",[])),"Unknown case")
        t["case"]=data["case"]
    if data.get("defect"):
        d=next((d for d in r["defects"] if d["id"]==data["defect"]),None)
        require(d and (not t.get("case") or d["test"]==t["case"]),"Unrelated defect")
        t.update(defect=d["id"],issue=d.get("issue"))
    if data.get("frame"):
        require(any(a["id"]==data["attempt"] and any(f["frame"]==data["frame"] and
                (not t.get("case") or f.get("test")==t["case"]) for f in a.get("frames",[])) for a in r["attempts"]),"Unknown evidence")
        t.update(attempt=data["attempt"],frame=data["frame"])
    if data["status"]=="Resolved":
        t["resolution"]=field(data,"note",1500)
    t["history"].append(dict(at=time.time(),severity=severity,owner=field(data,"owner",50),
        status=data["status"],priority=data["priority"],note=field(data,"note",1500)))


def apply_tool(r,op,data):
    if op.startswith("dataset/"):
        dataset(r,op[8:],data)
    elif op=="ticket":
        ticket(r,data)
        record(r,"support","ticket")
    elif op=="verify":
        a=next((a for a in r["attempts"] if a["id"]==data["attempt"]),None)
        require(a and a.get("reports"),"Generate reports first",409)
        verify_report(r,a,db.FILES/r["run_id"]/a["id"])
        record(r,"validation",a["validation"]["status"],attempt=a["id"])
    elif op in ("mail","draft","queue","probe","preview","mobile","devices","schedule"):
        from .integrations import connect
        connect(r,op,data)
        record(r,"mobile" if op in ("mobile","devices","schedule") else "outlook",op)
    else:
        raise db.Problem("Unknown tool",404)

