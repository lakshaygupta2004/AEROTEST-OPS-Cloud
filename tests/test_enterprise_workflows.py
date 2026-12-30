"""Additional local acceptance checks with the existing isolated target."""
import copy
import json
import os
import time
import unittest
from unittest.mock import patch

import test_live as f
from backend import automation, db, execution, intelligence, tdm


class Workflows(unittest.TestCase):
    setUp=f.Live.setUp
    call=f.Live.call

    def test_automation_preserves_approved_expectations(self):
        self.r["documents"]["body"] = dict(cases=copy.deepcopy(f.CASES))
        plan = dict(tests=copy.deepcopy(f.BINDINGS))
        dom = [dict(selector=s) for s in ("#quantity", "#check", "#result")]
        automation.validate(self.r, plan, dom)
        plan["tests"][1]["actions"][-1]["value"] = "Accepted"
        with self.assertRaisesRegex(db.Problem, "approved expectation"):
            automation.validate(self.r, plan, dom)

    def test_dataset_reuse_across_cases_invalidates_downstream(self):
        self.call("story", f.STORY, method="PATCH")
        self.r = self.call("documents", dict(cases=f.CASES), method="PATCH")
        f.Live.approve(self, "documents")
        self.call("tools/dataset/create", dict(name="Reusable", environment="Lab",
                  mode="sequence", start=0, count=1, expected="Rejected"))
        item = self.c.get("/api/datasets").json["datasets"][0]
        self.call("tools/dataset/approve", dict(id=item["id"], hash=item["hash"], confirmed=True))
        for base in ("Valid", "Invalid"):
            self.r = self.call("tools/dataset/apply", dict(id=item["id"], case=base,
                               hash=self.r["documents"]["hash"]))
            self.assertEqual(self.r["approvals"]["documents"]["status"], "outdated")
            self.assertEqual(self.r["approvals"]["automation"]["status"], "outdated")
            self.call("agents/agent03/run", status=409)
        links = self.r["dataset_links"]
        self.assertEqual({link["base"] for link in links.values()}, {"Valid", "Invalid"})
        self.assertEqual(len(links), 2)
        self.assertEqual(len(self.r["documents"]["body"]["cases"]), len(f.CASES)+2)
        self.r = self.call("tools/dataset/apply", dict(id=item["id"], case="Valid",
                           hash=self.r["documents"]["hash"]))
        self.assertEqual(len(self.r["dataset_links"]), 2)
        self.assertEqual(len(self.r["documents"]["body"]["cases"]), len(f.CASES)+2)

    def test_triage_retries_unclassified_findings(self):
        db.revise(self.r, "story", f.STORY)
        db.revise(self.r, "documents", dict(cases=copy.deepcopy(f.CASES)))
        self.r["attempts"] = [dict(id="classification", hash="current", status="completed",
            results={"Valid":dict(status="passed"), "Invalid":dict(status="passed"),
                     "Intentional":dict(status="failed", step=3, error="AssertionError")})]
        suggestion = dict(category="Uncertain finding", confidence=0.5, reason="Review evidence")
        with patch.dict(os.environ, OPENAI_API_KEY="fixture-only"), \
                patch.object(execution, "classify_failure", side_effect=[db.Problem("Unavailable", 503), suggestion]) as classify:
            with self.assertRaises(db.Problem):
                execution.triage(self.r)
            self.assertEqual(len(self.r["defects"]), 1)
            self.assertEqual(self.r["defects"][0]["test"], "Intentional")
            execution.triage(self.r)
            self.assertEqual(classify.call_count, 2)
            self.assertEqual(self.r["defects"][0]["suggestion"], suggestion)
            execution.triage(self.r)
            self.assertEqual(classify.call_count, 2)
            self.assertEqual(len(self.r["defects"]), 1)

    def test_skipped_native_report_status(self):
        db.revise(self.r, "story", f.STORY)
        db.revise(self.r, "documents", dict(cases=f.CASES))
        attempt = dict(id="skipped", results={"Valid":dict(status="skipped",at=1.5,duration=0)}, started=1, ended=2)
        self.r["attempts"] = [attempt]
        folder = db.FILES/self.r["run_id"]/attempt["id"]
        folder.mkdir(parents=True)
        with patch.object(execution.subprocess, "run") as runner:
            runner.return_value.returncode = 1
            with self.assertRaises(db.Problem):
                execution.report(self.r)
        self.assertEqual((folder/"outcomes.tsv").read_text(), "Valid\tSKIP\t0.000 seconds\t1500\t1500")

    def test_rerun_filters_and_zero_matches(self):
        self.r["documents"]["body"] = dict(cases=f.CASES)
        self.r["automation"]["hash"] = "current"
        self.r["config"] = dict(priority=[])
        with self.assertRaisesRegex(db.Problem, "No matching tests"):
            execution.select(self.r, {})
        self.r["config"] = dict(test_ids=["Invalid"])
        self.assertEqual(execution.select(self.r, {}), ["Invalid"])
        self.r["attempts"] = [dict(hash="current", results={
            "Valid":dict(status="skipped"), "Invalid":dict(status="passed"),
            "Intentional":dict(status="failed")})]
        self.assertEqual(execution.select(self.r, dict(scope="failed")), ["Intentional"])
        self.assertEqual(execution.select(self.r, dict(scope="skipped")), ["Valid"])
        for selected in ([], ["Missing"], ["Valid", "Valid"]):
            with self.assertRaises(db.Problem):
                execution.select(self.r, dict(scope="selected", test_ids=selected))
        self.r["automation"]["hash"] = "changed"
        with self.assertRaisesRegex(db.Problem, "No matching prior attempt"):
            execution.select(self.r, dict(scope="failed"))

    def test_generation_modes(self):
        args=dict(name="Threshold",selector="#quantity",type="Boundary",mode="DOM",seed=42,
                  start=0,count=3,environment="Lab",expected="Rejected")
        self.call("tools/dataset/create",args)
        item=self.c.get("/api/datasets").json["datasets"][0]
        self.assertEqual(item["rows"][1]["value"],"Synthetic--1")
        self.call("tools/dataset/create",dict(args,selector="#invented"),400)
        seeded=dict(args,mode="seeded",type="Negative")
        rows=tdm.generate(self.r,seeded)
        self.assertEqual(rows,tdm.generate(self.r,seeded))
        self.assertTrue(all(int(row["value"])<0 for row in rows))
        with patch.object(intelligence,"ask",return_value=dict(rows=rows)):
            self.call("tools/dataset/create",dict(seeded,mode="AI"))
        self.assertEqual(self.c.get("/api/datasets").json["datasets"][0]["rows"],rows)
        self.call("tools/dataset/create",dict(args,rows=rows+rows),400)

    def test_tracking_and_exports(self):
        db.revise(self.r,"story",f.STORY)
        db.revise(self.r,"documents",dict(cases=f.CASES))
        self.r["attempts"]=[dict(id=k,cases=f.CASES,results=dict(Invalid=dict(status=status)),
                                  started=time.time(),status="completed",hash=self.r["automation"].get("hash"))
                            for k,status in [("a","passed"),("b","failed")]]
        self.r["defects"]=[dict(id="finding",test="Invalid",attempt="b",title="Failure",category="Review",issue="QA-2")]
        db.save(self.r,"fixture")
        query=lambda **args:self.call("/api/records",args)["rows"]
        self.assertEqual(query(kind="Trends",Status="Flaky")[0]["id"],"Invalid")
        self.assertEqual(query(kind="Requirements",search="Reject zero")[0]["detail"]["defects"],["finding"])
        ticket=dict(title="Inspect",owner="QA",note="Follow up",priority="P1",severity="High",
                    status="Open",case="Invalid",defect="finding")
        self.call("tools/ticket",dict(ticket,case="Valid"),400)
        self.call("tools/ticket",ticket)
        filters=dict(kind="Support",Owner="QA",Severity="High",Jira="QA-2",Priority="P1")
        rows=query(**filters)
        self.assertEqual(rows[0]["detail"]["case"],"Invalid")
        self.assertEqual(rows,json.loads(self.c.post("/api/records/export",headers=self.headers,json=filters).data))
        self.assertTrue(query(kind="Activity",run=self.r["run_id"]))
        self.assertFalse(query(kind="Support",Owner="Other"))

    def test_validation_consensus(self):
        import os, sqlite3
        from contextlib import closing
        from backend import validation
        folder = db.FILES
        (folder/"allure-results").mkdir()
        (folder/"allure-results"/"one-result.json").write_text(json.dumps(dict(name="test_requirement[Valid]",status="passed")))
        (folder/"extent.html").write_text('<li class="test-item" status="pass"><p class="name">Valid</p>')
        (folder/"execution.log").write_text(json.dumps(dict(test="Valid",status="passed")))
        (folder/"index.html").write_text("fixture")
        (folder/"a.xml").write_text('<testsuite><testcase name="Valid"/></testsuite>')
        with closing(sqlite3.connect(folder/"checks.db")) as conn:
            conn.execute("CREATE TABLE outcomes(attempt,test,status)")
            conn.execute("INSERT INTO outcomes VALUES('a','Valid','passed')")
            conn.commit()
        a = dict(id="a",engine="python",story_issue="QA-1",results={"Valid":{"status":"passed"}},
                 metrics={"counts":{"passed":1}},reports=dict(log="execution.log",extent="extent.html",allure="index.html"))
        r = dict(defects=[dict(attempt="a",issue="QA-2")])
        def reply(path, **kwargs):
            if path.endswith("QA-1"):
                return dict(key="QA-1")
            return dict(fields=dict(status=dict(statusCategory=dict(key="new")),issuelinks=[dict(outwardIssue=dict(key="QA-1"))]))
        with patch.dict(os.environ,AEROTEST_VALIDATION_DB=str(folder/"checks.db"),AEROTEST_JUNIT_DIR=str(folder),
                        AEROTEST_JIRA_CATEGORY="new"), patch.object(intelligence,"jira",side_effect=reply):
            validation.verify_report(r,a,folder,generated=True)
            checks=a['validation']['checks']
            for source in ('SQLite','JUnit','Jira QA-2','Source story'):
                self.assertEqual(checks[source],'match',source)
            # Stub HTML is not a native rendered report, even with matching raw statuses.
            self.assertEqual(checks['Allure results'],'mismatch')
            self.assertNotEqual(checks['ExtentReports results'],'match')
            os.environ['AEROTEST_JUNIT_DIR']=''
            (folder/'extent.html').write_text('tampered')
            validation.verify_report(r,a,folder)
            self.assertEqual(a['validation']['checks']['JUnit'],'not configured')
            self.assertEqual(a['validation']['checks']['extent integrity'],'mismatch')
            self.assertEqual(a['validation']['status'],'Mismatch')
