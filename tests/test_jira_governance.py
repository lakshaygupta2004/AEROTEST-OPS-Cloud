"""Synthetic governance contracts. The isolated host disables dotenv before app imports."""
import copy
import os
import unittest
from threading import Event
from unittest.mock import patch

import test_live as live
from jira_fixtures import seed, synthetic_row, matched
from backend import db, intelligence as ai, pipeline


class Governance(unittest.TestCase):
    setUp = live.Live.setUp
    call = live.Live.call

    def source(self):
        self.enterContext(patch.dict(os.environ, JIRA_BASE_URL='https://jira.invalid', OPENAI_MODEL_PRIMARY='fixture'))
        return self.call('inputs', dict(source_mode='jira', issue='QA-10'), method='PATCH')

    def test_missing_denied_outside_project(self):
        r = self.source()
        with patch.object(ai, 'jira') as jira, patch.object(ai, 'ask') as ask:
            with self.assertRaises(db.Problem):
                pipeline.perform(r, 1, {}, Event())
            self.call('jira/authorize', dict(data_owner_confirmed=True,provider_sharing=False),403)
            self.call('inputs', dict(issue='OTHER-1'),403,method='PATCH')
            with patch.dict(os.environ,JIRA_PROJECT='OTHER'):
                self.call('jira/source-preview', {},403)
            jira.assert_not_called()
            ask.assert_not_called()
            self.assertNotIn('original', r)

    def test_sanitized_content_and_exact_model_field_version(self):
        self.source()
        row = synthetic_row()
        row['fields']['description'] = 'Synthetic contact: fake@example.invalid'
        with patch.object(ai, 'jira', return_value=row) as jira:
            preview = self.call('jira/source-preview')
            self.assertEqual(jira.call_args.kwargs['params']['fields'], 'updated,project,issuetype')
            self.assertNotIn('summary', preview['scope'].keys())
            consent = dict(revision=preview['revision'],data_owner_confirmed=True,provider_sharing=True)
            self.call('jira/authorize',dict(consent, provider_sharing=False),403)
            self.assertEqual(jira.call_count,1)
            for env in (dict(OPENAI_MODEL_PRIMARY='changed'),dict(JIRA_AC_FIELD='customfield_123'),dict(OPENAI_PROJECT_ID='other')):
                with patch.dict(os.environ,env):
                    self.call('jira/authorize',consent,409)
            self.assertEqual(jira.call_count,1)
            approved = self.call('jira/authorize',consent)
            self.assertEqual(approved['preview'], dict(summary='Synthetic quantity',description='Synthetic contact: [redacted]'))
            self.assertEqual(jira.call_args.kwargs['params']['fields'],'updated,project,issuetype,summary,description')
            r = db.read(self.r['run_id'])
            with patch.object(ai,'ask',return_value=live.STORY) as ask:
                pipeline.perform(r,1,{},Event())
                self.assertEqual(ask.call_args.args[3],approved['preview'])
            with patch.object(ai,'client') as client:
                with patch.dict(os.environ,OPENAI_MODEL_PRIMARY='changed'), self.assertRaises(db.Problem):
                    ai.ask(r,'agent01','Synthetic',approved['preview'],ai.Story)
                client.return_value.chat.completions.create.assert_not_called()
            for field, value in (('summary','Changed at same revision'),('updated','revision-two')):
                changed = copy.deepcopy(row)
                changed['fields'][field] = value
                with patch.object(ai,'jira',return_value=changed) as changed_jira, patch.object(ai,'ask') as ask:
                    with self.assertRaises(db.Problem):
                        pipeline.perform(r,1,{},Event())
                    ask.assert_not_called()
                    if field == 'updated':
                        self.assertEqual(changed_jira.call_count,1)
                        self.assertNotIn('summary',changed_jira.call_args.kwargs['params']['fields'])

    def test_withdrawal_invalidates_source_and_blocks_mixed_history(self):
        seed(self,linked=True)
        r=self.call('jira/revoke')
        self.assertNotIn('original',r)
        self.assertNotIn('jira_consent',r)
        self.assertEqual(r['approvals']['documents']['status'],'outdated')
        r=self.call('inputs',dict(source_mode='prompt',issue=None),method='PATCH')
        with patch.object(ai,'client') as client, patch.object(ai,'jira') as jira, self.assertRaises(db.Problem):
            ai.ask(r,'copilot','Synthetic historical context',{'story':r['story']},ai.Reply)
        jira.assert_not_called()
        client.return_value.chat.completions.create.assert_not_called()

    def test_browser_reviews_and_withdraws(self):
        from threading import Thread
        from playwright.sync_api import sync_playwright
        from werkzeug.serving import make_server
        seed(self)
        server=make_server('127.0.0.1',0,live.app,threaded=True,request_handler=live.Quiet)
        Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw, patch.object(ai,'jira') as jira, patch.object(ai,'client') as provider:
            browser=pw.chromium.launch()
            p=browser.new_page()
            p.set_default_timeout(10000)
            p.goto(f'http://127.0.0.1:{server.server_port}/live')
            p.click('[data-side-nav="agent06"]')
            p.click('#submit-f')
            review=p.locator('dialog[open]')
            self.assertIn('https://jira.invalid',review.inner_text())
            review.locator('[value="cancel"]').click()
            jira.assert_not_called()
            p.click('#submit-f')
            jira.side_effect=[dict(issues=[]),dict(key='QA-55')]
            with p.expect_response('**/defects/jira-submit') as posted:
                p.click('#confirm-jira-write')
            self.assertTrue(posted.value.ok)
            self.source()
            p.reload()
            p.click('[data-side-nav="agent01"]')
            jira.side_effect=None
            jira.return_value=synthetic_row()
            p.on('dialog',lambda dialog:dialog.accept())
            p.click('#jira-consent')
            p.click('#jira-revoke')
            p.wait_for_selector('#jira-revoke',state='detached')
            self.assertNotIn('jira_consent',db.read(self.r['run_id']))
            provider.assert_not_called()
            browser.close()

    def test_picker_returns_only_scoped_keys(self):
        self.source()
        with patch.object(ai,'jira',return_value=dict(issues=[synthetic_row(),synthetic_row('OTHER-2')])) as jira:
            resp=self.c.get('/api/integrations/jira/stories?project=QA')
            self.assertEqual(resp.json['stories'],[dict(key='QA-10',project_key='QA')])
            self.assertEqual(jira.call_args.kwargs['params']['fields'],'updated')

    def test_history_cannot_be_rerouted(self):
        seed(self,linked=True)
        ids=dict(defect_ids=['f'])
        preview=self.call('defects/jira-preview',ids)
        self.assertEqual(preview['findings'][0]['link'],'QA-10')
        request=dict(ids,revision=preview['revision'],human_confirmed=True)
        original=copy.deepcopy(self.r['attempts'][0]['jira_provenance'])
        with patch.object(ai,'jira') as jira:
            with patch.dict(os.environ,JIRA_PROJECT='NEW'):
                self.call('defects/jira-submit',request,409)
            with patch.dict(os.environ,JIRA_BASE_URL='https://other.invalid'):
                self.call('defects/jira-submit',request,409)
            self.call('defects/f',dict(notes='Changed'),method='PATCH')
            self.call('defects/jira-submit',request,409)
            request['revision']=self.call('defects/jira-preview',ids)['revision']
            with patch.dict(os.environ,AEROTEST_TARGETS=self.url+'other',JIRA_PROJECT='NEW'):
                r=self.call('inputs',dict(issue='NEW-2',url=self.url+'other'),method='PATCH')
            self.assertEqual(r['attempts'][0]['jira_provenance'],original)
            self.call('defects/jira-submit',request,409)
            self.call('defects/jira-preview',ids,409)
            jira.assert_not_called()

    def test_no_legacy_or_unrelated_mapping(self):
        seed(self)
        with patch.object(ai,'jira') as jira:
            for change in ('legacy','unrelated','unapproved','missing'):
                r=copy.deepcopy(self.r)
                if change=='legacy':
                    del r['attempts'][0]['jira_provenance']
                elif change=='unrelated':
                    r['defects'][0]['test']='Valid'
                elif change=='unapproved':
                    r['approvals']['documents']['status']='outdated'
                else:
                    r['attempts']=[]
                db.save(r,'fixture.changed')
                self.call('defects/jira-preview',dict(defect_ids=['f']),409)
            jira.assert_not_called()

    def test_batch_partial_write_and_reconciliation_use_original_route(self):
        seed(self,linked=True)
        a=self.r['attempts'][0]
        a['results']['Valid']=dict(status='failed')
        self.r['defects'].append(dict(id='other',attempt=a['id'],test='Valid',title='Valid',expected='Accepted',
                                     observed=str(a['results']['Valid']),failure_signature=['Valid',None,None]))
        db.save(self.r,'fixture.second')
        ids=dict(defect_ids=['f','other'])
        preview=self.call('defects/jira-preview',ids)
        request=dict(ids,revision=preview['revision'],human_confirmed=True)
        with patch.object(ai,'jira',side_effect=[dict(issues=[]),dict(key='QA-101'),dict(issues=[]),db.Problem('Lost response',503)]) as jira:
            self.call('defects/jira-submit',request,503)
            self.assertEqual(jira.call_args_list[1].args[1],preview['findings'][0]['payload'])
            self.assertEqual(jira.call_args_list[3].args[1],preview['findings'][1]['payload'])
            self.call('defects/jira-submit',request,409)
            self.assertEqual(jira.call_count,4)
        r=self.call('inputs',dict(issue='QA-99'),method='PATCH')
        self.assertEqual(r['defects'][0]['issue'],'QA-101')
        self.assertIn('pending',r['defects'][1])
        self.call('defects/other',dict(notes='Changed'),409,method='PATCH')
        r['defects']=[r['defects'][1]]
        remote=matched(r,'QA-102')
        with patch.object(ai,'jira',return_value=dict(issues=[remote])) as jira:
            with patch.dict(os.environ,JIRA_BASE_URL='https://other.invalid'):
                self.call('defects/reconcile',dict(id='other'),409)
            jira.assert_not_called()
            reconciled=self.call('defects/reconcile',dict(id='other'))
            self.assertEqual([d['issue'] for d in reconciled['defects']],['QA-101','QA-102'])
            self.assertEqual(jira.call_args.args,('search/jql',))
