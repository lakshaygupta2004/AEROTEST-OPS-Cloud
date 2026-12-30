import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from backend import automation


def test_unique_class_fallback_excludes_ambiguous_and_malformed(monkeypatch):
    html = b'''<input id="alpha" class="primary"><input name="beta" class="secondary">
        <input class="shared gamma"><input class="shared"><input class="dot.bad">
        <input type="hidden" class="hidden-value"><input type="password" class="private-value">'''

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(('127.0.0.1', 0), Page) as server:
        url = f'http://127.0.0.1:{server.server_port}/'
        monkeypatch.setenv('AEROTEST_TARGETS', url)
        monkeypatch.delenv('AEROTEST_OWNER_SCOPES', raising=False)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            dom = automation.inspect({'inputs': {'confirmed': True, 'url': url}})
            assert [node['selector'] for node in dom] == ['#alpha', '[name="beta"]', '.gamma']
        finally:
            server.shutdown()
            thread.join(3)
