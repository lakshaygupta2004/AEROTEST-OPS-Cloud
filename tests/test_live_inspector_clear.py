"""Chromium regression for native form reset on each Live Run Artifact Inspector host."""
import re
from pathlib import Path
from unittest import TestCase
from urllib.parse import urlsplit

from flask import Flask, render_template
from playwright.sync_api import expect, sync_playwright


class LiveInspectorClear(TestCase):
    def test_clear_restores_records_without_requests(self):
        app = Flask(__name__, root_path=str(Path(__file__).resolve().parents[1]))
        app.add_url_rule('/live', 'live', lambda: render_template('index.html', live=True))
        local = app.test_client()
        origin = 'http://127.0.0.1:54321'
        cases = [dict(id=f'TC-{n}', title=f'Synthetic case {n}', priority=f'P{n}') for n in (1, 2)]
        run = dict(run_id='inspector-fixture', name='Inspector fixture', status='ready', inputs={}, config={},
                   agents={f'agent0{n}': dict(status='idle', durationMs=0) for n in range(1, 7)},
                   story=dict(revision=0), documents=dict(revision=1, body=dict(cases=cases)),
                   automation=dict(revision=0), approvals={k: dict(status='pending') for k in ('documents', 'automation')},
                   waiting=0, attempts=[], defects=[], usage=[], chat=[], repairs=[])
        reads = {'/api/session': {'csrf': 'unused'}, '/api/runs': {'runs': [{'run_id': run['run_id']}]},
                 '/api/runs/inspector-fixture/status': run, '/api/presets': {'presets': []}}
        requests, forbidden, errors = [], [], []

        def respond(route):
            req = route.request
            url = urlsplit(req.url)
            path = url.path
            requests.append((req.method, path))
            if f'{url.scheme}://{url.netloc}' == origin:
                if req.method == 'GET':
                    if path in reads:
                        return route.fulfill(json=reads[path])
                    if path == '/api/runs/inspector-fixture/events':
                        return route.fulfill(status=204)
                    if path == '/live' or path.startswith('/static/'):
                        response = local.get(path)
                        try:
                            return route.fulfill(status=response.status_code, content_type=response.content_type,
                                                 body=response.get_data())
                        finally:
                            response.close()
                if req.method == 'POST' and path == '/api/records':
                    keys = 'run attempt Status Priority Severity Type Suite Outcome Browser Engine Website Jira Owner Agent Level'
                    return route.fulfill(json={'rows': [], 'total': 0, 'facets': {k: {} for k in keys.split()}})
            forbidden.append((req.method, path))
            route.abort()

        with sync_playwright() as pw, pw.chromium.launch(args=['--disable-background-networking', '--no-proxy-server']) as browser:
            page = browser.new_page(service_workers='block')
            page.context.route('**/*', respond)
            page.context.route_web_socket('**/*', lambda ws: (forbidden.append(('WS', 'unexpected')), ws.close()))
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(origin + '/live')
            expect(page.locator('#run-title')).to_contain_text(run['name'])
            for workspace in ('agent02', 'agent05', 'agent06', 'explorer'):
                with self.subTest(workspace=workspace):
                    page.locator(f'[data-side-nav="{workspace}"]').click()
                    if workspace == 'explorer':
                        expect(page.locator('#find-form')).to_be_visible()
                    inspector = page.locator('#explorer')
                    inspector.locator('[data-kind="Cases"]').click()
                    count = inspector.locator('p[aria-live]')
                    entries = inspector.locator('.record-list button')
                    detail = inspector.locator('article')
                    search = inspector.get_by_role('searchbox')
                    priority = inspector.locator('[name="Priority"]')
                    after = inspector.locator('[name="from"]')
                    expect(count).to_have_text('2 / 2 cases')
                    first = len(requests)
                    priority.select_option('P2')
                    expect(entries).to_have_count(1)
                    expect(detail).to_contain_text('Synthetic case 2')
                    search.fill('no such case')
                    after.fill('2099-01-01')
                    expect(count).to_have_text('0 / 2 cases')
                    expect(entries).to_have_count(0)
                    expect(detail).to_contain_text('No matching records')
                    inspector.get_by_role('button', name='Clear', exact=True).click()
                    for field in (search, priority, after):
                        expect(field).to_have_value('')
                    expect(count).to_have_text('2 / 2 cases', timeout=1500)
                    expect(entries).to_have_text([re.compile('TC-1'), re.compile('TC-2')])
                    expect(detail).to_contain_text('Synthetic case 1')
                    self.assertEqual(requests[first:], [])
            self.assertEqual(forbidden, [])
            self.assertEqual(errors, [])
