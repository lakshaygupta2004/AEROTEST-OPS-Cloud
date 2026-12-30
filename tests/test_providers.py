"""Isolated provider protocol fixtures. No external calls."""
import os
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import MagicMock, patch
import test_live as fixtures
from backend import db, intelligence as ai


class Providers(unittest.TestCase):
    setUp=fixtures.Live.setUp
    call=fixtures.Live.call

    def test_pages_permissions_throttling(self):
        with patch.dict(os.environ,JIRA_BASE_URL="https://jira.invalid",JIRA_PROJECT="A"), patch.object(ai,"jira",side_effect=[
            dict(issues=[],nextPageToken="next"),
            dict(issues=[dict(key="A-1",fields=dict(summary="Verify quantities"))])
        ]) as jira:
            self.assertEqual(self.c.get("/api/integrations/jira/projects").json["projects"],[dict(key="A",name="A")])
            self.assertEqual(self.c.get("/api/integrations/jira/stories?project=B").status_code,403)
            jira.assert_not_called()
            with patch.object(ai,"jira",side_effect=[dict(values=[1],total=2),dict(values=[2],total=2)]) as pages:
                self.assertEqual(ai.jira_pages("project/search","values"),[1,2])
                self.assertEqual(pages.call_args.kwargs["params"]["startAt"],1)
            self.assertEqual(self.c.get("/api/integrations/jira/stories?project=A").json["stories"][0]["key"],"A-1")
            self.assertEqual(jira.call_args.kwargs["params"]["nextPageToken"],"next")
        with patch.dict(os.environ,JIRA_EMAIL="fixture",JIRA_API_TOKEN="fixture",JIRA_BASE_URL="https://example.invalid"), \
             patch.object(ai.requests,"request",side_effect=[Obj(status_code=429,headers={"Retry-After":"0"}),Obj(status_code=403)]) as request:
            self.call("/api/integrations/jira/test",{},403)
            self.assertEqual(request.call_count,2)

    def test_streaming_usage_persistence_and_budget(self):
        stream=MagicMock()
        def part(content):
            return Obj(usage=None,choices=[Obj(delta=Obj(content=content))])
        stream.__enter__.return_value=iter([
            part('{"content":"This is the first complete line of the fixture.\\n'),
            part('Second line."}'),Obj(choices=[],usage=Obj(prompt_tokens=45,completion_tokens=15,total_tokens=60))])
        with patch.object(ai,"client") as client, patch.dict(os.environ,OPENAI_MODEL_PRIMARY="fixture",AEROTEST_PRICES='{"fixture":[1,2]}'):
            create=client.return_value.chat.completions.create
            create.return_value=stream
            answer=self.call("chat",dict(message="Explain my last run",stream=True))
            self.assertTrue(create.call_args.kwargs["stream_options"]["include_usage"])
            self.assertIn("Second line.",answer["content"])
            persisted=db.read(self.r["run_id"])
            self.assertEqual(persisted["chat"][0]["tokens_used"],60)
            self.assertAlmostEqual(persisted["usage"][0]["estimated_usd"],.000075)
            with db.connection() as conn:
                self.assertIn("first complete",conn.execute("SELECT payload FROM events WHERE kind='copilot.preview'").fetchone()[0])
            with patch.dict(os.environ,AEROTEST_DEFAULT_TOKEN_BUDGET="60"):
                self.call("chat",dict(message="Explain again"),409)
            create.assert_called_once()

    def test_false_positive_review_and_issue_link(self):
        from jira_fixtures import seed
        seed(self, linked=True)
        self.call("defects/f",dict(category="False positive",severity="S5",priority="P4",notes="Review"),method="PATCH")
        self.call("defects/f",dict(priority="P10"),400,method="PATCH")
        data=dict(defect_ids=["f"],human_confirmed=True)
        with patch.object(ai,"jira",side_effect=[dict(issues=[]),dict(key="QA-11")]) as jira:
            self.call("defects/jira-submit",data,409)
            jira.assert_not_called()
            self.call("defects/f",dict(category="Product defect"),method="PATCH")
            data['revision']=self.call('defects/jira-preview', dict(defect_ids=['f']))['revision']
            self.call("defects/jira-submit",data)
            self.assertIn("QA-10",str(jira.call_args.args[1]["update"]["issuelinks"]))
            self.call("defects/jira-submit",data,409)
            self.assertEqual(jira.call_count,2)
