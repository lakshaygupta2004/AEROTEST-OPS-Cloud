"""Immutable local synthetic dataset versions. Editing forks a draft."""
import json
import random
import re
import time

from . import automation, db, intelligence
from .db import require
from .form_data import FormCases, bind_row, reviewed_rows, row_data, snapshot_digest


class Row(intelligence.Schema):
    value: str
    expected: str


class Generated(intelligence.Schema):
    rows: list[Row]


def generate(r,data):
    n=int(data.get("count",3))
    require(1<=n<=30,"Choose 1 to 30 rows")
    mode=data.get("mode","sequence")
    kind=data.get("type","Positive")
    expected=data.get("expected","")
    first=int(data.get("start",1))
    require(abs(first)<1000000,"Start outside synthetic range")
    if mode=="sequence":
        return [dict(value=str(i),expected=expected) for i in range(first,first+n)]
    rng=random.Random(int(data.get("seed",1)))
    if mode=="AI":
        answer=intelligence.ask(r,"tdm","Generate unique, synthetic, non-personal input values for a single field. "
            "Use the supplied expectation. No real names or contact details.",
            dict(type=kind,count=n,expected=expected,field=data.get("name")),Generated)
        require(len(answer["rows"])==n,"Incorrect AI row count")
        return answer["rows"]
    numeric=True
    if mode=="DOM":
        dom=automation.inspect(r)
        fields=[f for f in dom if f["role"] in ("input","textarea","textbox","spinbutton")
                and f["type"] in ("text","number","textarea","search") and f.get("enabled",True)]
        field=next((f for f in fields if f["selector"]==data.get("selector")),None)
        require(field,"Choose an observed editable text or number selector")
        numeric=field["type"]=="number"
        if numeric and re.fullmatch(r"-?\d{1,6}",field.get("min","")):
            first=int(field["min"])
    else:
        require(mode=="seeded","Unknown generation mode")
    samples=rng.sample(range(1,10000),n)
    def value(i):
        if kind=="Boundary":
            return first+((i+1)//2)*(-1 if i%2 else 1)
        return first+samples[i]*(-1 if kind=="Negative" else 1)
    return [dict(value=str(value(i)) if numeric else "Synthetic-"+str(value(i)),expected=expected)
            for i in range(n)]


def dataset_digest(item):
    structured="inputs" in item["rows"][0]
    model=FormCases(cases=[dict(id="R"+str(i),page=item["name"],scenario=item["type"],
        inputs=row["inputs"] if structured else {"value":row["value"]},expected_result=row["expected"])
        for i,row in enumerate(item["rows"],1)])
    snapshot=dict(model=model.model_dump(),env=item.get("environment","local"),selector=item.get("selector",""))
    if structured:
        snapshot["format"]="id-inputs-v1"
    return snapshot_digest(snapshot)


def matches_row(stored,link,case,actions):
    if (stored["id"]!=link["id"] or stored["hash"]!=link["hash"] or stored.get("version",1)!=link["version"]
            or db.digest([case["data"],case["expected"]])!=link["row_hash"]):
        return False
    structured="inputs" in stored["rows"][0]
    if structured!=(link.get("format")=="id-inputs-v1"):
        return False
    if structured:
        if stored["status"]!="Approved" or stored["hash"]!=dataset_digest(stored):
            return False
        try:
            bind_row(actions,case["data"],case["expected"],link)
        except db.Problem:
            return False
    return any(db.digest([row_data(row),row["expected"]])==link["row_hash"] for row in stored["rows"])


def create(r,data):
    from .features import field
    name=field(data,"name",60)
    env=field(data,"environment",40) if "environment" in data else "local"
    kind=data.get("type","Positive")
    require(kind in ("Positive","Negative","Boundary"),"Unknown dataset type")
    rows=reviewed_rows(data["rows"] if "rows" in data else generate(r,data))
    structured="inputs" in rows[0]
    item=db.check(dict(id=db.uid(),name=name,environment=env,type=kind,at=time.time(),run=r["run_id"],
        rows=rows,status="Draft" if structured or "environment" in data or data.get("parent") else "Gate 1 review",
        version=1,mode=data.get("mode","custom"),seed=str(data.get("seed","")),
        selector=data.get("selector","") if data.get("mode")=="DOM" else ""))
    item["hash"]=dataset_digest(item)
    with db.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        items=[json.loads(x[0]) for x in conn.execute("SELECT body FROM profiles WHERE kind='dataset'")]
        require(not any(x["hash"]==item["hash"] for x in items),"Duplicate dataset revision",409)
        item["family"]=item["id"]
        if data.get("parent"):
            parent=next((x for x in items if x["id"]==data["parent"]),None)
            require(parent,"Missing parent",404)
            family=parent.get("family",parent["id"])
            require(not any(x.get("family")==family and x["version"]>parent.get("version",1) for x in items),
                    "Revise the latest version",409)
            item.update(family=family,parent=parent["id"],version=parent.get("version",1)+1)
        conn.execute("INSERT INTO profiles VALUES(?,'dataset',?)",(item["id"],json.dumps(item)))


def approve(data):
    with db.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        result=conn.execute("SELECT body FROM profiles WHERE kind='dataset' AND id=?",(data["id"],)).fetchone()
        require(result,"Unknown dataset",404)
        item=json.loads(result[0])
        version=item.get("version",1)
        require(data.get("confirmed") is True and item["hash"]==data.get("hash")
                and data.get("version",version)==version and ("inputs" not in item["rows"][0]
                or item["hash"]==dataset_digest(item)),"Review current data first",409)
        item.update(status="Approved",approved_at=time.time())
        conn.execute("UPDATE profiles SET body=? WHERE id=?",(json.dumps(item),item["id"]))


def usage():
    result=[]
    with db.connection() as conn:
        for (state,) in conn.execute("SELECT state FROM runs"):
            r=json.loads(state)
            for a in [*r["attempts"],dict(datasets=r.get("dataset_links",{}))]:
                for key,link in a.get("datasets",{}).items():
                    result.append(dict(run=r["run_id"],attempt=a.get("id"),case=key,**link))
    return result
