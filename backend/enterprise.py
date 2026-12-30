"""Enterprise endpoints inherit the Live localhost/session/CSRF middleware."""
import json
import re
from flask import request
from . import db, documents, records, tdm
from .db import require


def register(api,download,bundle,payload):
    @api.post("/records")
    def search():
        return records.search(payload())

    @api.post("/records/export")
    def export_records():
        rows=records.search(payload(),True)["rows"]
        return download(json.dumps(rows,indent=2).encode(),"records.json")

    @api.route("/presets",methods=["GET","POST"])
    def presets():
        with db.connection() as conn:
            if request.method=="POST":
                data=payload()
                name=data["name"].strip()
                require(0<len(name)<=50,"Name the preset")
                kind=data["kind"]
                require(kind in ("search","execution"),"Unknown preset type")
                key=db.digest([kind,name])
                if data.get("delete"):
                    conn.execute("DELETE FROM profiles WHERE kind='preset' AND id=?",(key,))
                else:
                    require(isinstance(data["filters"],dict),"Missing filter settings")
                    conn.execute("INSERT OR REPLACE INTO profiles VALUES(?,'preset',?)",(key,json.dumps(data)))
            return dict(presets=[json.loads(x[0]) for x in conn.execute("SELECT body FROM profiles WHERE kind='preset'")])

    @api.post("/datasets/parse")
    def parse_rows():
        upload=request.files["file"]
        parsed=documents.parse(upload)
        filename=(upload.filename or "").lower()
        require(isinstance(parsed,(list,dict)),"Expected tabular data")
        rows=parsed if isinstance(parsed,list) else parsed.get("rows",parsed.get("cases"))
        require(isinstance(rows,list) and 1<=len(rows)<=30,"Use 1 to 30 rows")
        for row in rows:
            require(isinstance(row,dict) and set(row) in ({"value","expected"},{"inputs","expected"}),"Require value or inputs, and expected columns")
            for k,v in row.items():
                if k=="inputs":
                    if isinstance(v,str) and not filename.endswith(".json"):
                        try:
                            row[k]=json.loads(v)
                        except ValueError:
                            raise db.Problem("Use a JSON object in each inputs cell") from None
                    continue
                if "inputs" in row:
                    require(isinstance(v,str),"Supply expected text")
                if v is None and k=="value" and filename.endswith((".xls",".xlsx")):
                    v=""
                require(v is not None and not str(v).lstrip().startswith("="),"No formulas or missing cells")
                row[k]=re.sub(r"^'(?=[+@-])","",str(v))
        return dict(rows=tdm.reviewed_rows(rows))

    @api.get("/datasets/usage")
    def dataset_usage():
        return dict(usage=tdm.usage())

    @api.get("/datasets/<key>/<fmt>")
    def export_dataset(key,fmt):
        from .features import catalog
        x=next((x for x in catalog() if x["id"]==key),None)
        require(x,"Unknown dataset",404)
        rows=x["rows"]
        if fmt!="json" and "inputs" in rows[0]:
            rows=[dict(inputs=json.dumps(v["inputs"],ensure_ascii=False),expected=v["expected"]) for v in rows]
        return download(documents.export(dict(cases=rows),fmt),"dataset."+fmt)

    @api.get("/runs/<rid>/logs/<agent>")
    def logs(rid,agent):
        r=db.read(rid)
        lines=[]
        for line in r.get("agent_logs",[]):
            if agent=="error" and line.startswith("{") and json.loads(line).get("level")=="ERROR":
                lines.append(line)
            elif agent=="combined" or line.startswith(agent+" ") or (
                    line.startswith("{") and json.loads(line).get("agent")==agent):
                lines.append(line)
        require(lines,"No matching events",404)
        return download(("\n".join(lines)+"\n").encode(),"events.log")

    @api.get("/logs/archives.zip")
    def archives():
        files={p.name:p.read_bytes() for p in db.AGENT_LOGS.glob("*.log.gz")
               if not p.is_symlink() and re.fullmatch(r"[\w.-]+\.log\.gz",p.name)}
        require(files,"No rotated logs available",404)
        return bundle(files,"log-archives.zip")
