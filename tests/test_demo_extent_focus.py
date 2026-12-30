"""Keyboard regression against the actual Demo frontend, without loading the live backend."""
import json
import os
import threading
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, render_template
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server


class ExtentPreviewFocusTest(unittest.TestCase):
    def test_keyboard_round_trip(self):
        root = Path(__file__).resolve().parents[1]
        app = Flask(__name__, root_path=str(root))

        @app.get('/')
        def demo():
            return render_template('index.html', live=False)

        server = make_server('127.0.0.1', 0, app)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server_thread.join)
        self.addCleanup(server.shutdown)
        netloc = f'127.0.0.1:{server.server_port}'
        evidence = os.environ.get('EXTENT_FOCUS_EVIDENCE')
        checks = []
        blocked = []
        errors = []
        headed = os.environ.get('EXTENT_FOCUS_HEADED') == '1'
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=not headed, args=['--disable-background-networking', '--no-proxy-server'])
            context = browser.new_context(service_workers='block')

            def static_demo_only(route):
                url = urlsplit(route.request.url)
                if (url.scheme == 'http' and url.netloc == netloc and route.request.method == 'GET'
                        and (url.path == '/' or url.path.startswith('/static/'))):
                    route.continue_()
                else:
                    blocked.append('/api/health' if url.netloc == netloc and url.path == '/api/health' else 'other')
                    route.abort()

            context.route('**/*', static_demo_only)
            context.route_web_socket('**/*', lambda ws: ws.close())
            page = context.new_page()
            page.on('pageerror', lambda exc: errors.append(exc.name))
            page.set_default_timeout(5000)
            try:
                page.goto(f'http://{netloc}/')
                page.locator('#launch-enter-advanced').click()
                page.locator('[data-side-nav="agent05"]').click()
                opener = page.locator('[data-open-rep="extent"]')
                dialog = page.get_by_role('dialog', name='Extent', exact=False)
                first = dialog.get_by_role('button', name='Close modal', exact=True)
                last = dialog.get_by_role('button', name='Close Preview', exact=True)
                for close_with in ('Escape', 'Enter'):
                    opener.focus()
                    page.keyboard.press('Enter')
                    expect(dialog).to_be_visible()
                    for action, target, name in [('open', first, 'Close modal'), ('Tab', last, 'Close Preview'),
                                                  ('Tab', first, 'Close modal'), ('Shift+Tab', last, 'Close Preview'),
                                                  ('Shift+Tab', first, 'Close modal')]:
                        if action != 'open':
                            page.keyboard.press(action)
                        actual = page.evaluate('''() => {const el = document.activeElement; return {
                            inside: !!el.closest('#modal-root'), label: (el.getAttribute('aria-label') || el.textContent).trim().slice(0,40)}}''')
                        checks.append({'action': action, 'expectedFocus': name, 'observed': actual})
                        expect(target).to_be_focused(timeout=1000)
                    if evidence and close_with == 'Escape':
                        page.screenshot(path=str(Path(evidence).with_suffix('.png')))
                    if close_with == 'Enter':
                        page.keyboard.press('Tab')  # Activate the footer Close Preview action.
                    page.keyboard.press(close_with)
                    expect(dialog).to_be_hidden()
                    expect(opener).to_be_focused()
                    checks.append({'action': close_with, 'dialogHidden': True, 'focusReturnedTo': 'Extent Open'})
                self.assertEqual(errors, [])
                self.assertFalse(set(blocked) - {'/api/health'})
            finally:
                context.close()
                browser.close()
                if evidence:
                    Path(evidence).write_text(json.dumps({'headed': headed, 'checks': checks, 'pageErrors': errors,
                                                          'blockedRequests': blocked}, indent=2), encoding='utf-8')


if __name__ == '__main__':
    unittest.main()
