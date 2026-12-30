import json,copy
from backend import db,api
from unittest.mock import patch
from contextlib import closing
import sqlite3

def test_prior_selector():
    inputs=dict(source_mode="prompt",url="http://127.0.0.1:5099/",engine="python")
    oldplan=dict(tests=[dict(id="A",actions=[dict(operation="expect_text",selector="#result",value="Accepted")])])
    body=dict(url=inputs["url"],engine="python",files={"bindings.json":json.dumps(oldplan)})
    prior=dict(status="completed",engine="python",config=dict(url=inputs["url"]),hash=db.digest([3,body,inputs]),results={"A":dict(status="passed")})
    plan=copy.deepcopy(oldplan)
    plan["tests"][0]["actions"][0]["selector"]="#alternate"
    failed=dict(test="A",step=1,selector="#alternate")
    run=dict(run_id="one",inputs=inputs,automation=dict(revision=4),attempts=[prior,{}])
    with closing(sqlite3.connect(":memory:")) as c,patch.object(api,"connection",return_value=c):
        c.execute("create table revisions(run,kind,hash,revision,body)")
        c.execute("insert into revisions values(?,?,?,?,?)",("one","automation",prior["hash"],3,json.dumps(body)))
        def select(r=run,p=plan,choices=("#result",)):
            return api.prior_passing_selector(r,p,failed,choices)
        assert select()=="#result"
        assert select(dict(run,run_id="two")) is None
        assert select(dict(run,inputs=dict(inputs,url="http://127.0.0.1:5098/"))) is None
        assert select(dict(run,inputs=dict(inputs,source_mode="jira"))) is None
        assert select(dict(run,jira_model_sources=["prior"])) is None
        assert select(dict(run,inputs=dict(inputs,prompt="changed"))) is None
        assert select(dict(run,attempts=[dict(prior,status="failed"),{}])) is None
        assert select(choices=["#other"]) is None
        changed=copy.deepcopy(plan)
        changed["tests"][0]["actions"][0]["value"]="Rejected"
        assert select(p=changed) is None
        c.execute("update revisions set body=?", (json.dumps(dict(body,url="changed")),))
        assert select() is None
