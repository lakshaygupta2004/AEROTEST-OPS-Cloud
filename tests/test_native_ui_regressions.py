"""Native UI regressions against a GET-only loopback fixture (no pipeline/backend)."""
from pathlib import Path
from threading import Thread
from unittest import TestCase
from urllib.parse import urlsplit

from flask import Flask, Response, render_template
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server


# Bounded identity/result projection from r4-2117; no logs, model outputs or credentials.
RUN = '8a37d1d854e746e487bc076106c2e27f'
ATTEMPT = 'fa0d8443d6224b449ca3a6c2fb67b8aa'
HASH = 'c75de8f69671b43e33be0b7dc1ae811e7802429425b16765544db4e1244371a7'


def run_fixture():
    return dict(run_id=RUN, name='Read-only UI fixture', status='ready', inputs={}, config={},
                agents={f'agent0{i}': dict(status='completed', durationMs=0, tokens=0) for i in range(1, 7)},
                waiting=0, story=dict(revision=1), documents=dict(revision=1, hash='a'*64),
                automation=dict(revision=4, hash=HASH), approvals={
                    'documents': dict(status='approved', revision=1, hash='a'*64),
                    'automation': dict(status='approved', revision=4, hash=HASH)},
                attempts=[dict(id=ATTEMPT, revision=4, hash=HASH, status='completed',
                               results={'TC001': dict(status='failed', step=3, error='AssertionError')})],
                usage=[], defects=[], chat=[], repairs=[])


class NativeUIRegressions(TestCase):
    @classmethod
    def setUpClass(cls):
        app = Flask(__name__, root_path=str(Path(__file__).resolve().parents[1]))
        app.add_url_rule('/', 'demo', lambda: render_template('index.html', live=False))
        app.add_url_rule('/live', 'live', lambda: render_template('index.html', live=True))
        app.add_url_rule('/api/session', 'session', lambda: {'csrf': 'unused'})
        app.add_url_rule('/api/runs', 'runs', lambda: {'runs': [{'run_id': RUN}]})
        app.add_url_rule(f'/api/runs/{RUN}/status', 'status', lambda: cls.state)
        app.add_url_rule(f'/api/runs/{RUN}/events', 'events', lambda: Response(status=204))
        app.add_url_rule('/api/websites', 'sites', lambda: {'websites': []})
        cls.server = make_server('127.0.0.1', 0, app, threaded=True)
        thread = Thread(target=cls.server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.server.shutdown)
        cls.origin = f'http://127.0.0.1:{cls.server.server_port}'
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(args=['--disable-background-networking', '--no-proxy-server'])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        type(self).state = run_fixture()
        context = self.browser.new_context(service_workers='block')
        self.addCleanup(context.close)
        forbidden = []

        def guard(route):
            url = urlsplit(route.request.url)
            if f'{url.scheme}://{url.netloc}' != self.origin or route.request.method != 'GET':
                forbidden.append(route.request.method)
                route.abort()
            else:
                route.continue_()

        context.route('**/*', guard)
        context.route_web_socket('**/*', lambda ws: ws.close())
        self.page = context.new_page()
        self.page.set_default_timeout(5000)
        self.addCleanup(self.assertEqual, forbidden, [])

    def test_palette_keyboard_focus_escape_and_background_controls(self):
        p = self.page
        p.goto(self.origin + '/live')
        opener, theme = p.locator('#cmd-open'), p.locator('#theme')
        palette, search = p.locator('#live-palette'), p.locator('#live-palette-input')
        p.locator('#assistant').wait_for(state='attached')
        for origin, key in [(opener, 'Enter'), (theme, 'Control+k')]:
            origin.focus()
            p.keyboard.press(key)
            expect(search).to_be_focused()
            search.fill('nonexistent-workspace-487')
            expect(palette).to_contain_text('No matching workspaces or commands')
            for tab in ('Tab', 'Shift+Tab'):
                p.keyboard.press(tab)
                expect(search).to_be_focused(timeout=1000)
            p.keyboard.press('Escape')
            expect(palette).to_be_hidden()
            expect(origin).to_be_focused()

        opener.focus()
        p.keyboard.press('Space')
        options = palette.get_by_role('option')
        p.keyboard.press('Shift+Tab')
        expect(options.last).to_be_focused()
        p.keyboard.press('Tab')
        expect(search).to_be_focused()
        p.keyboard.press('Tab')
        expect(options.first).to_be_focused()
        p.keyboard.press('Escape')
        expect(opener).to_be_focused()
        p.keyboard.press('Tab')
        expect(theme).to_be_focused()
        p.keyboard.press('Escape')
        expect(theme).to_be_focused()
        expect(palette).to_be_hidden()

        p.keyboard.press('Control+k')
        search.fill('Create New Live Run')
        p.keyboard.press('Enter')
        expect(palette).to_be_hidden()
        expect(p.locator('#new-run-name')).to_be_focused()
        p.keyboard.press('Escape')
        expect(p.locator('#new-run-dialog')).to_be_hidden()

    def test_graph_keyboard_navigation_before_and_after_redraw(self):
        p = self.page
        p.goto(self.origin + '/live')
        for zoom, key, node, destination in [(None, 'Enter', 'gate1', 'agent02'), ('in', 'Space', 'gate2', 'agent03'),
                                             ('out', 'Enter', 'agent01', 'agent01'), ('fit', 'Space', 'gate1', 'agent02')]:
            if zoom:
                p.locator(f'#ov-zoom-{zoom}').click()
            control = p.locator(f'[data-graph-node="{node}"]')
            control.focus()
            expect(control).to_be_focused()
            p.keyboard.press(key)
            expect(p.locator(f'#sidebar [data-side-nav="{destination}"].active')).to_be_visible()
            p.locator('[data-side-nav="overview"]').click()

    def test_demo_history_never_substitutes_active_run_for_archive(self):
        p = self.page
        p.goto(self.origin)
        p.locator('#launch-enter-advanced').click()
        p.locator('[data-side-nav="history"]').click()
        snapshot = '''async () => {const {store} = await import('/static/js/core/store.js');
            const s = store.getState(); return [s.currentRun.id, s.currentRun.websiteId, s.currentRun.status,
                s.execution.running, s.execution.attempts.map(a => a.id), s.approvals, s.ui.route];}'''
        before = p.evaluate(snapshot)
        self.assertEqual(before[:2], ['RUN-DEMO-041', 'site-shopstream'])
        self.assertFalse(before[3])
        for action, row in [('rerun', '040'), ('resume', '039'), ('rerun', '039'), ('resume', '038'), ('rerun', '038')]:
            rid = f'RUN-DEMO-{row}'
            p.locator(f'[data-rh-{action}="{rid}"]').click()
            self.assertEqual(p.evaluate(snapshot), before)
            expect(p.locator('#rh-action-status')).to_contain_text(f'{rid}: {action} unavailable')

    def test_demo_skip_link_stays_on_visible_launch_or_current_route(self):
        p = self.page
        p.goto(self.origin)
        link = p.get_by_role('link', name='Skip to main workspace')
        launch = p.locator('#launch-enter-advanced')
        expect(launch).to_be_visible()
        start = p.url
        link.focus()
        p.keyboard.press('Enter')
        expect(launch).to_be_focused(timeout=1000)
        self.assertEqual(p.url, start)
        p.keyboard.press('Enter')
        for route in ('agent01', 'agent02', 'agent03', 'agent04', 'agent05', 'agent06', 'approvals',
                      'traceability', 'tokens', 'history', 'websites', 'doctor', 'settings', 'overview'):
            p.locator(f'[data-side-nav="{route}"]').click()
            start = p.url
            self.assertTrue(start.endswith('#/' + route))
            link.focus()
            p.keyboard.press('Enter')
            expect(p.locator('#workspace-main')).to_be_focused()
            expect(p.locator('#workspace-main')).to_be_visible()
            self.assertEqual(p.url, start)
            self.assertEqual(p.evaluate("async () => (await import('/static/js/core/store.js')).store.getState().ui.route"), route)

    def test_demo_overview_zoom_applies_one_step_per_click(self):
        p = self.page
        p.goto(self.origin)
        p.locator('#launch-enter-advanced').click()
        group = p.locator('#orchestrator-stage svg > g[transform]').first
        for _ in range(3):
            expect(group).to_have_attribute('transform', 'translate(0, 0) scale(1)')
            p.locator('[data-graph-zoom="in"]').click()
            expect(group).to_have_attribute('transform', 'translate(0, 0) scale(1.12)')
            p.locator('[data-graph-zoom="out"]').click()
            expect(group).to_have_attribute('transform', 'translate(0, 0) scale(1)', timeout=1000)
        p.locator('[data-graph-zoom="in"]').click()
        p.locator('[data-graph-zoom="fit"]').click()
        expect(group).to_have_attribute('transform', 'translate(0, 0) scale(1)')
        node = p.locator('[data-graph-node="agent02"]')
        node.focus()
        p.keyboard.press('Space')
        self.assertEqual(p.evaluate("async () => (await import('/static/js/core/store.js')).store.getState().ui.selectedGraphNode"), 'agent02')

    def test_demo_credential_new_seeded_and_legacy_records(self):
        p = self.page
        p.goto(self.origin)
        p.locator('#launch-enter-advanced').click()
        p.locator('[data-side-nav="websites"]').click()
        p.locator('[data-wc-tab="credentials"]').click()
        mask = '•'*8
        cells = p.locator('#workspace-main tbody tr td:nth-child(5)')
        expect(cells).to_have_text([mask, mask])
        p.locator('#wc-add-btn').click()
        p.locator('#nc-name').fill('Mask regression')
        p.locator('#nc-ref').fill('ENV::SYNTHETIC')
        p.locator('#nc-secret').fill('test-only-7QZ')
        p.get_by_role('button', name='Save Reference').click()
        expect(cells).to_have_text([mask]*3)
        self.assertTrue(p.evaluate('''async mask => {
          const {store} = await import('/static/js/core/store.js');
          const allMasked = store.getState().credentials.every(c => c.secretMasked === mask);
          store.setState(s => ({...s, credentials: s.credentials.map((c,i) => i ? c : {...c, secretMasked:'•••7QZ'})}));
          return allMasked;
        }''', mask))
        expect(cells).to_have_text([mask]*3)
        self.assertFalse(p.evaluate("() => [document.body.innerHTML, JSON.stringify(sessionStorage), JSON.stringify(localStorage)].some(v => v.includes('7QZ'))"))

    def test_repair_exact_current_stale_empty_and_untrusted_fields(self):
        p = self.page
        p.goto(self.origin + '/live')
        p.locator('#assistant summary').click()
        panel = p.locator('#repair-provenance')
        expect(panel).to_be_visible()
        for text in ['Current failure', f'Run: {RUN}', f'Attempt: {ATTEMPT}', 'Revision: 4', f'Hash: {HASH}',
                     'Case: TC001 · Step: 3 · Error: AssertionError']:
            expect(panel).to_contain_text(text)

        def reload_panel():
            p.reload()
            p.locator('#assistant summary').click()

        s = self.state
        for key, value in [('revision', 5), ('hash', 'b'*64)]:
            s['automation'][key] = value
            reload_panel()
            expect(panel).to_contain_text('Not current')
            s['automation'][key] = 4 if key == 'revision' else HASH
        s['approvals']['automation']['status'] = 'outdated'
        reload_panel()
        expect(panel).to_contain_text('Not current')
        s['approvals']['automation']['status'] = 'approved'
        s['attempts'].append(dict(id='c'*32, hash=HASH, revision=4, status='completed', results={'TC001': {'status':'passed'}}))
        reload_panel()
        expect(panel).to_contain_text('Not current')
        expect(panel).to_contain_text(ATTEMPT)
        a = s['attempts'][0]
        a['results'] = {'<img onerror=alert(1)>': dict(status='failed', step=None, error='AssertionError: private-message')}
        a['logs'] = ['raw-log-sentinel']
        reload_panel()
        expect(panel).to_contain_text('Case: Unavailable · Step: Unavailable · Error: Unavailable')
        self.assertNotRegex(panel.inner_html(), 'private-message|raw-log-sentinel|<img')
        s['attempts'].pop(0)
        reload_panel()
        expect(panel).to_have_text('No failed cases recorded.')
        s['attempts'].clear()
        reload_panel()
        expect(panel).to_have_text('No execution attempt recorded.')
