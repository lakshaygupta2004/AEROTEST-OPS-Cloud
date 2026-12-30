"""Synthetic model-boundary checks. No database, network, or provider credentials."""
import json
import os
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import patch

import httpx
from openai import APIConnectionError

from backend import db, intelligence as ai, jira_source as source


class JiraModelRouting(unittest.TestCase):
    routes = {
        'agent06': (ai.Classification, dict(category='Data issue', confidence=1, reason='Fixture')),
        'copilot': (ai.Reply, dict(content='Fixture')),
        'repair': (ai.Repair, dict(selector='old', replacement='new', diagnosis='Fixture')),
    }

    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            **{k: os.environ[k] for k in ('PATH', 'SYSTEMROOT') if k in os.environ},
            'JIRA_BASE_URL': 'https://jira.invalid', 'JIRA_PROJECT': 'TEST',
            'OPENAI_MODEL_PRIMARY': 'fixture-primary', 'OPENAI_MODEL_FAST': 'fixture-fast',
            'OPENAI_BASE_URL': 'https://model.invalid/v1', 'OPENAI_ORG_ID': 'fixture-org',
            'OPENAI_PROJECT_ID': 'fixture-project', 'OPENAI_API_KEY': 'fixture-credential',
        }, clear=True))
        self.enterContext(patch.object(db, 'save'))
        self.enterContext(patch.object(ai, 'save'))
        self.enterContext(patch('backend.agentlog.record'))
        self.r = db.new_run('Synthetic', dict(source_mode='jira', issue='TEST-1'))
        self.fields = dict(project=dict(key='TEST'), issuetype=dict(name='Story'), updated='v1',
                           summary='Synthetic count', description='Accept one item')
        self.jira = self.enterContext(patch.object(ai, 'jira', side_effect=self.read_issue))
        api = ai.client()
        self.addCleanup(api.close)
        self.client = self.enterContext(patch.object(ai, 'client', return_value=api))
        self.create = self.enterContext(patch.object(api.chat.completions, 'create'))

    def read_issue(self, path, *, destination, params):
        self.assertEqual((path, destination), ('issue/TEST-1', dict(host='https://jira.invalid', project='TEST')))
        return dict(key='TEST-1', fields={k: self.fields[k] for k in params['fields'].split(',')})

    def preview(self):
        return source.preview(self.r, ai.jira, ai.model_for('agent01'))['revision']

    def authorize(self, revision, owner=True, sharing=True):
        return source.authorize(self.r, dict(revision=revision, data_owner_confirmed=owner,
                                provider_sharing=sharing), ai.jira, ai.model_for('agent01'), ai.description)

    def process_source(self):
        self.authorize(self.preview())
        body = ai.authorized_issue(self.r)
        self.send('agent01', ai.Reply, dict(content='Fixture story'), body)
        self.create.reset_mock()

    def send(self, agent, schema, answer, data):
        self.create.return_value = Obj(model='fixture-result', choices=[Obj(message=Obj(content=json.dumps(answer)))],
                                       usage=Obj(prompt_tokens=2, completion_tokens=3, total_tokens=5))
        return ai.ask(self.r, agent, 'Review the synthetic example.', data, schema)

    def test_jira_routes_only_to_granted_primary(self):
        self.process_source()
        for agent, (schema, answer) in self.routes.items():
            with self.subTest(agent=agent):
                self.assertEqual(self.send(agent, schema, answer, 'Derived example'), answer)
                self.assertEqual(self.create.call_args.kwargs['model'], 'fixture-primary')
                self.assertEqual(self.r['usage'][-1]['requested_model'], 'fixture-primary')
        self.assertEqual(self.create.call_count, 3)

    def test_non_jira_keeps_fast_routing(self):
        self.r['inputs'] = dict(source_mode='manual')
        for agent, (schema, answer) in self.routes.items():
            with self.subTest(agent=agent):
                self.send(agent, schema, answer, 'Manual example')
                self.assertEqual(self.create.call_args.kwargs['model'], 'fixture-fast')
        self.jira.assert_not_called()

    def rejected(self, status):
        with self.assertRaises(db.Problem) as error:
            self.send('copilot', ai.Reply, dict(content='Fixture'), 'Derived example')
        self.assertEqual(error.exception.status, status)
        self.create.assert_not_called()

    def test_requires_current_preview_owner_sharing_and_import(self):
        revision = self.preview()
        for owner, sharing in ((False, True), (True, False)):
            with self.subTest(owner=owner, sharing=sharing), self.assertRaises(db.Problem) as error:
                self.authorize(revision, owner, sharing)
            self.assertEqual(error.exception.status, 403)
        self.rejected(403)
        self.fields['updated'] = 'v2'
        with self.assertRaises(db.Problem) as error:
            self.authorize(revision)
        self.assertEqual(error.exception.status, 409)
        self.authorize(self.preview())
        self.rejected(403)

    def test_changed_scope_revision_content_and_revocation_block_dispatch(self):
        self.process_source()
        for name, value, status in (
            ('OPENAI_MODEL_PRIMARY', 'fixture-fast', 403), ('OPENAI_PROJECT_ID', 'other', 403),
            ('OPENAI_ORG_ID', 'other', 403), ('OPENAI_BASE_URL', 'https://other.invalid/v1', 403),
            ('JIRA_PROJECT', 'OTHER', 403), ('JIRA_AC_FIELD', 'customfield_42', 403),
        ):
            with self.subTest(setting=name), patch.dict(os.environ, {name: value}):
                self.rejected(status)
        for fields in (dict(updated='v2'), dict(description='Changed fixture')):
            with self.subTest(fields=fields), patch.dict(self.fields, fields):
                self.rejected(409)
        for inputs in (dict(issue='TEST-2'), dict(source_mode='manual')):
            with self.subTest(inputs=inputs), patch.dict(self.r['inputs'], inputs):
                self.rejected(403)
        source.revoke(self.r)
        self.rejected(403)

    def test_client_project_must_match_grant(self):
        self.process_source()
        self.client.return_value.project = 'different-project'
        self.rejected(403)

    def test_primary_change_between_attempts_blocks_retry(self):
        self.process_source()
        self.create.side_effect = APIConnectionError(request=httpx.Request('POST', 'https://model.invalid'))
        with patch.object(ai.time, 'sleep', side_effect=lambda _: os.environ.update(OPENAI_MODEL_PRIMARY='changed')):
            with self.assertRaises(db.Problem) as error:
                self.send('repair', *self.routes['repair'], 'Fixture')
        self.assertEqual(error.exception.status, 403)
        self.assertEqual(self.create.call_count, 1)
