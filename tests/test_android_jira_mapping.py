"""Synthetic scheduled Android evidence; no browser, device, model or Jira transport."""
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import isolated_host  # Establish scratch paths before the first backend import during discovery.
from backend import db, execution, integrations, jira_findings as jira


class AndroidMapping(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.enterContext(patch.object(db, 'DB', folder / 'synthetic.db'))
        self.enterContext(patch.object(db, 'FILES', folder / 'artifacts'))
        self.enterContext(patch.dict(os.environ, dict(JIRA_BASE_URL='https://jira.invalid', JIRA_PROJECT='QA',
            AEROTEST_ANDROID_PACKAGE='fixture.app', AEROTEST_APPIUM_SESSION='synthetic-session'), clear=True))
        self.enterContext(patch.object(integrations.agentlog, 'record'))
        self.adapter = self.enterContext(patch.object(integrations, 'mobile', return_value=False))
        db.initialize()
        self.r = r = db.new_run('Fixture', dict(source_mode='prompt', url='https://site.invalid', confirmed=True, prompt='Fixture'))
        case = dict(id='web', title='Browser assertion', steps=[], expected='Accepted', severity='Low', priority='P2')
        for name, body in [('story', {}), ('documents', dict(cases=[case])), ('automation', {})]:
            db.revise(r, name, body)
        for name in ('documents', 'automation'):
            r['approvals'][name] = dict(status='approved', revision=r[name]['revision'], hash=r[name]['hash'])
        self.a = dict(id=db.uid(), cases=[case], results={'web': dict(status='failed', step=1, error='Android')},
            revision=r['automation']['revision'], hash=r['automation']['hash'], config=dict(url=r['inputs']['url'], selected=['web']),
            jira_provenance=jira.provenance(r), status='completed')
        r['attempts'].append(self.a)
        self.schedule()
        integrations.check_after_run(r, self.a)
        execution.triage(r)
        self.d, self.web = r['defects']
        self.ids = dict(defect_ids=[self.d['id']])

    def review(self, **changes):
        spec = dict(operation='present', title='Synthetic label', review=True)
        integrations.connect(self.r, 'schedule', spec | changes)
        return self.r['notification_review']['id']

    def confirm(self, identifier):
        integrations.connect(self.r, 'schedule', dict(operation='confirm', id=identifier, confirmed=True))

    def schedule(self):
        self.confirm(self.review())

    def test_distinct_browser_and_android_membership(self):
        view = jira.preview(self.r, dict(defect_ids=[self.d['id'], self.web['id']]))
        android, browser = view['findings']
        self.assertEqual(android['destination'], {'host': 'https://jira.invalid', 'project': 'QA'})
        self.assertNotIn(self.d['test'], self.a['config']['selected'])
        for item, expected in [(android, 'Assertion failed'), (browser, self.a['results']['web'])]:
            text = item['payload']['fields']['description']['content'][0]['content'][0]['text']
            self.assertEqual(json.loads(text)['observed'], expected)
        for private in ('synthetic-session', 'fixture.app', 'Synthetic label'):
            self.assertNotIn(private, json.dumps([view, self.r]))
        self.a['config']['selected'] = []
        with self.assertRaises(db.Problem):
            jira.preview(self.r, dict(defect_ids=[self.web['id']]))
        execution.triage(self.r)
        self.assertEqual(len(self.r['defects']), 2)

    def test_only_exact_captured_failure_maps(self):
        for field, value in [('operation', 'absent'), ('operation', 'unknown'), ('attempt', 'other'),
                             ('test', 'unknown'), ('passed', True), ('passed', 0), ('error', 'Incomplete'),
                             ('scope', {}), ('binding', None)]:
            r = copy.deepcopy(self.r)
            r['attempts'][0]['notification'][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(db.Problem):
                jira.preview(r, self.ids)
        for field in ('device', 'app', 'test'):
            r = copy.deepcopy(self.r)
            r['attempts'][0]['notification']['scope'][field] = db.digest('different')
            with self.subTest(scope=field), self.assertRaises(db.Problem):
                jira.preview(r, self.ids)
        for field, value in [('attempt', 'other'), ('test', 'web'), ('expected', 'unique'), ('notification_binding', None)]:
            r = copy.deepcopy(self.r)
            r['defects'][0][field] = value
            with self.subTest(finding=field), self.assertRaises(db.Problem):
                jira.preview(r, self.ids)
        for field, value in [('jira_provenance', {}), ('status', 'blocked')]:
            r = copy.deepcopy(self.r)
            r['attempts'][0][field] = value
            with self.subTest(attempt=field), self.assertRaises(db.Problem):
                jira.preview(r, self.ids)
        self.r['attempts'].append(copy.deepcopy(self.a))
        with self.assertRaises(db.Problem):
            jira.preview(self.r, self.ids)

    def test_invalid_targets_deny_review_confirmation_and_execution(self):
        for field, value in [('AEROTEST_APPIUM_SESSION', ''), ('AEROTEST_APPIUM_SESSION', 'bad/session'),
                             ('AEROTEST_ANDROID_PACKAGE', ''), ('AEROTEST_ANDROID_PACKAGE', 'not..valid'),
                             ('AEROTEST_APPIUM', ''), ('AEROTEST_APPIUM', 'http://example.invalid:4723'),
                             ('AEROTEST_APPIUM', 'http://fixture:private@localhost:4723'),
                             ('AEROTEST_APPIUM', 'http://localhost:0'), ('AEROTEST_APPIUM', 'http://localhost:65536')]:
            self.schedule()
            identifier = self.review()
            self.adapter.reset_mock()
            with self.subTest(field=field, value=value), patch.dict(os.environ, {field: value}):
                for action in (self.review, lambda: self.confirm(identifier)):
                    with self.assertRaises(db.Problem) as rejected:
                        action()
                    self.assertEqual(rejected.exception.status, 503)
                self.assert_denied_execution()

    def assert_denied_execution(self):
        integrations.check_after_run(self.r, self.a)
        self.adapter.assert_not_called()
        self.assertIn('error', self.a['notification'])
        self.assertTrue({'passed', 'scope', 'binding'}.isdisjoint(self.a['notification']))
        self.assertNotIn('next_notification', self.r)
        with self.assertRaises(db.Problem):
            jira.preview(self.r, self.ids)

    def test_missing_legacy_and_malformed_scope_never_call_adapter(self):
        self.schedule()
        spec = self.r.pop('next_notification')
        old_scope = dict(spec['scope'], test=db.digest(['present', 'Synthetic label', '']))
        self.adapter.reset_mock()
        for scope in (None, {}, 'invalid', old_scope, dict(spec['scope'], app=None)):
            self.r['next_notification'] = dict(spec, scope=scope)
            self.assert_denied_execution()
        self.r['next_notification'] = {k: v for k, v in spec.items() if k != 'scope'}
        self.assert_denied_execution()

    def test_target_changes_require_fresh_review_and_confirmation(self):
        for field, value in [('AEROTEST_ANDROID_PACKAGE', 'other.app'), ('AEROTEST_APPIUM_SESSION', 'other-session'),
                             ('AEROTEST_APPIUM', 'http://localhost:4724')]:
            self.schedule()
            identifier = self.review()
            self.adapter.reset_mock()
            with self.subTest(field=field), patch.dict(os.environ, {field: value}):
                with self.assertRaises(db.Problem) as rejected:
                    self.confirm(identifier)
                self.assertEqual(rejected.exception.status, 409)
                self.assert_denied_execution()
                self.schedule()
                self.assertNotIn(value, json.dumps(self.r['next_notification']))
                integrations.check_after_run(self.r, self.a)
                self.adapter.assert_called_once_with(unittest.mock.ANY, target=integrations._android_target())
                self.assertIn('binding', self.a['notification'])

    def test_confirmation_is_specific_one_time_and_non_disclosing(self):
        self.adapter.reset_mock()
        identifier = self.review()
        for raw in ('fixture.app', 'synthetic-session', '127.0.0.1'):
            self.assertNotIn(raw, json.dumps(self.r['notification_review']))
        self.assertNotIn('next_notification', self.r)
        current = self.review(content='Expected body')
        for request in (dict(operation='present', title='Synthetic label', confirmed=True),
                        dict(operation='confirm', id=identifier, confirmed=True),
                        dict(operation='confirm', id=current, confirmed=False),
                        dict(operation='confirm', id=current, confirmed=True, capture=True)):
            with self.assertRaises(db.Problem):
                integrations.connect(self.r, 'schedule', request)
            self.assertNotIn('next_notification', self.r)
        self.confirm(current)
        with self.assertRaises(db.Problem):
            self.confirm(current)
        self.assertEqual(self.r['next_notification']['content'], 'Expected body')
        self.adapter.assert_not_called()

    def test_http_review_confirm_capture_uses_reviewed_target(self):
        client = isolated_host.app.test_client()
        url = '/api/runs/' + self.r['run_id'] + '/tools/schedule'
        headers = {'X-CSRF-Token': client.get('/api/session').json['csrf']}
        self.adapter.reset_mock()
        with patch.dict(os.environ, AEROTEST_ANDROID_EVIDENCE_ID='fixture_view'):
            review = client.post(url, json=dict(operation='unique', title='Fixture', capture=True, review=True), headers=headers)
            self.assertEqual(review.status_code, 200)
            self.assertNotIn('next_notification', review.json)
            response = client.post(url, json=dict(operation='confirm', id=review.json['notification_review']['id'], confirmed=True), headers=headers)
            self.assertEqual(response.status_code, 200)
            scheduled = db.read(self.r['run_id'])['next_notification']
            self.assertEqual(review.json['notification_review']['scope'], scheduled['scope'])
            self.adapter.assert_not_called()
            self.r['next_notification'] = scheduled
            with patch.dict(os.environ, AEROTEST_ANDROID_EVIDENCE_ID='different_view'):
                self.assert_denied_execution()
            self.r['next_notification'] = scheduled
            folder = db.FILES / self.r['run_id'] / self.a['id']
            folder.mkdir(parents=True, exist_ok=True)
            self.a['frames'] = []
            self.adapter.side_effect = [True, b'synthetic view bytes']
            integrations.check_after_run(self.r, self.a)
            self.assertEqual([c.kwargs['target'] for c in self.adapter.call_args_list], [integrations._android_target()] * 2)
            self.assertEqual(self.adapter.call_args.args[0]['view'], 'fixture_view')
            self.assertIs(self.a['notification']['passed'], True)
            self.assertEqual((folder / self.a['notification']['frame']).read_bytes(), b'synthetic view bytes')

    def test_cancel_legacy_without_target(self):
        self.review()
        self.r['next_notification'] = dict(operation='present', confirmed=True, scope=None)
        self.adapter.reset_mock()
        with patch.dict(os.environ, clear=True):
            integrations.connect(self.r, 'schedule', dict(operation='cancel'))
            integrations.check_after_run(self.r, self.a)
        self.assertTrue({'notification_review', 'next_notification'}.isdisjoint(self.r))
        self.adapter.assert_not_called()

    def test_duplicate_failure_selection(self):
        self.r['defects'].append(dict(self.d, id='duplicate'))
        with self.assertRaisesRegex(db.Problem, 'Duplicate findings selected'):
            jira.preview(self.r, dict(defect_ids=[self.d['id'], 'duplicate']))

    def test_capture_pass_incomplete_or_changed_target(self):
        self.r['defects'].clear()
        self.a['results']['web']['status'] = 'passed'
        for outcome in ('pass', 'incomplete', 'changed'):
            self.schedule()
            self.adapter.reset_mock(side_effect=True, return_value=True)
            self.adapter.return_value = True
            if outcome == 'incomplete':
                self.adapter.side_effect = RuntimeError('unavailable')
            with patch.dict(os.environ, AEROTEST_APPIUM_SESSION=('changed' if outcome == 'changed' else 'synthetic-session')):
                integrations.check_after_run(self.r, self.a)
            execution.triage(self.r)
            self.assertEqual(self.r['defects'], [])
            if outcome == 'changed':
                self.adapter.assert_not_called()
            if outcome != 'pass':
                self.assertNotIn('passed', self.a['notification'])

    def test_confirmed_reservation_and_read_only_reconcile(self):
        preview = jira.preview(self.r, self.ids)
        item = preview['findings'][0]
        request = dict(**self.ids, revision=preview['revision'], human_confirmed=True)
        transport = Mock(side_effect=[{'issues': []}, db.Problem('Unconfirmed', 503)])
        with self.assertRaises(db.Problem):
            jira.submit(self.r, request, transport)
        self.assertEqual(transport.call_count, 2)
        with self.assertRaises(db.Problem):
            jira.submit(self.r, request, transport)
        self.assertEqual(transport.call_count, 2)
        remote = Mock(return_value=dict(issues=[dict(key='QA-1', fields=dict(**item['payload']['fields'], issuelinks=[]))]))
        identifier = dict(id=self.d['id'])
        for change in ('approval', 'revision', 'destination', 'assertion'):
            r = copy.deepcopy(self.r)
            env = {}
            if change == 'approval':
                r['approvals']['automation']['status'] = 'outdated'
            elif change == 'revision':
                r['documents']['revision'] += 1
            elif change == 'assertion':
                r['attempts'][0]['notification']['passed'] = True
            else:
                env['JIRA_PROJECT'] = 'OTHER'
            with self.subTest(change=change), patch.dict(os.environ, env), self.assertRaises(db.Problem):
                jira.reconcile(r, identifier, remote)
            remote.assert_not_called()
        jira.reconcile(self.r, identifier, remote)
        self.assertEqual(remote.call_args.args, ('search/jql',))
        self.assertEqual(remote.call_args.kwargs['destination'], item['destination'])
        self.assertEqual(db.read(self.r['run_id'])['defects'][0]['issue'], 'QA-1')
        with self.assertRaises(db.Problem):
            jira.preview(self.r, self.ids)
