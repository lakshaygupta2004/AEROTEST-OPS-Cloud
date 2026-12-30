"""Independent audit: design completeness, diagnostic boundaries and local deployment."""
import unittest
from unittest.mock import patch

import test_live as fixtures
from backend import agentlog, db, pipeline


class AuditBoundaries(unittest.TestCase):
    setUp = fixtures.Live.setUp
    call = fixtures.Live.call

    def test_partial_design_cannot_be_saved_or_approved(self):
        run = self.r
        db.revise(run, 'story', fixtures.STORY)
        partial = {'cases': [fixtures.CASES[0]]}
        with self.assertRaisesRegex(db.Problem, 'criterion 1'):
            pipeline.validate_design(run, partial)
        # Simulate an existing document imported by an older version, not a new write.
        db.revise(run, 'documents', partial)
        self.call('approvals/documents', dict(action='approved', revision=1,
                  hash=run['documents']['hash']), 409)
        self.assertNotEqual(db.read(run['run_id'])['approvals']['documents']['status'], 'approved')
        self.assertEqual(pipeline.validate_design(run, {'cases': fixtures.CASES})['cases'], fixtures.CASES)

    def test_gate_panel_names_uncovered_criterion(self):
        import threading
        from playwright.sync_api import expect, sync_playwright
        from werkzeug.serving import make_server
        db.revise(self.r, 'story', fixtures.STORY)
        db.revise(self.r, 'documents', {'cases':[fixtures.CASES[0]]})
        server=make_server('127.0.0.1',0,fixtures.app,threaded=True,request_handler=fixtures.Quiet)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(env=fixtures.automation.safe_env())
            try:
                page=browser.new_page()
                page.goto(f'http://127.0.0.1:{server.server_port}/live')
                page.locator('#pipeline').wait_for()
                page.click('[data-side-nav="approvals"]')
                expect(page.get_by_text('Uncovered acceptance criteria:', exact=True)).to_be_visible()
                expect(page.locator('main li').filter(has_text='Reject zero')).to_be_visible()
                expect(page.locator('#approve-documents')).to_have_count(0)
            finally:
                browser.close()

    def test_internal_builtin_errors_are_correlated_service_failures(self):
        with patch.object(agentlog, 'emit', return_value=True):
            for error in (KeyError, TypeError, ValueError):
                with self.subTest(error=error.__name__), patch('backend.api.read', side_effect=error('private-detail')):
                    response = self.c.get(self.base+'status')
                    self.assertEqual(response.status_code, 500)
                    self.assertEqual(response.json['diagnostic']['exception_class'], error.__name__)
                    self.assertIn(response.json['diagnostic']['correlation'], response.json['message'])
                    self.assertNotIn('private-detail', response.get_data(as_text=True))

    def test_bad_request_fields_are_not_service_incidents(self):
        with patch.object(agentlog, 'emit') as emit:
            for body in ({}, {'prompt': 42}, []):
                with self.subTest(body=body):
                    response = self.c.post('/api/prompt/validate', json=body, headers=self.headers)
                    self.assertEqual(response.status_code, 400)
                    self.assertNotIn('diagnostic', response.json)
            self.assertEqual(self.c.get(self.base+'events?since=invalid').status_code, 400)
            self.assertEqual(self.c.post('/api/runs',json={'url':42},headers=self.headers).status_code,400)
            self.assertEqual(self.c.post('/api/runs',json={'name':[]},headers=self.headers).status_code,400)
            for query in ({'page':'invalid'}, {'limit':[]}, {'from':'invalid'}, {'search':{}}):
                with self.subTest(query=query):
                    self.assertEqual(self.c.post('/api/records',json=query,headers=self.headers).status_code,400)
            emit.assert_not_called()

    def test_explicit_single_operator_trust_contract(self):
        response = self.c.get('/api/health')
        self.assertEqual(response.json['deployment'], {'mode':'single_operator_loopback',
            'account_authentication':False, 'multi_user':False})
        self.assertEqual(self.c.get('/api/session', environ_base={'REMOTE_ADDR':'192.0.2.1'}).status_code,403)
        self.assertEqual(self.c.get('/api/session', base_url='http://example.invalid').status_code,403)
        self.assertEqual(self.c.get('/api/health').status_code,200)
        from backend.api import validate_deployment
        import os
        for setting in ({'AEROTEST_DEPLOYMENT_MODE':'shared'}, {'AEROTEST_HOST':'0.0.0.0'}):
            with patch.dict(os.environ, setting), self.assertRaisesRegex(db.Problem,'single-operator'):
                validate_deployment()
