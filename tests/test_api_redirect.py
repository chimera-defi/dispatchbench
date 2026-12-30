"""A model API request may follow a redirect inside its own origin, never off it."""
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from bench import run


@pytest.fixture
def servers():
    hits, started = [], []

    def start(target=None):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append((self.server.server_port, self.path))
                if self.path == "/start":
                    self.send_response(302)
                    self.send_header("Location", target or "/end")
                    self.end_headers()
                else:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"ok")
            do_POST = do_GET

            def log_message(self, *args): pass
        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        started.append((server, thread))
        return server.server_port
    yield start, hits
    for server, thread in started:
        server.shutdown(); server.server_close(); thread.join()


def _open(port):
    req = run._json_request(f"http://127.0.0.1:{port}/start", b"{}", "not-a-key")
    with run.urllib.request.urlopen(req, timeout=5) as reply:
        return reply.read()


def test_redirect_off_the_origin_is_refused(servers):
    start, hits = servers
    other = start()
    first = start(f"http://127.0.0.1:{other}/end")
    with pytest.raises(urllib.error.HTTPError, match="refused"):
        _open(first)
    assert hits == [(first, "/start")]


def test_redirect_inside_the_origin_is_followed(servers):
    start, hits = servers
    port = start()
    assert _open(port) == b"ok"
    assert hits == [(port, "/start"), (port, "/end")]


def test_redirect_inside_origin_keeps_post_body_and_authorization():
    seen = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            seen.append((self.path, body, self.headers.get("Authorization"), self.headers.get("Content-Type")))
            if self.path == "/start":
                self.send_response(307); self.send_header("Location", "/end"); self.end_headers()
            else:
                self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
        def log_message(self, *args): pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        req = run._json_request(f"http://127.0.0.1:{server.server_port}/start", b'{"x": 1}', "secret-key")
        with run.urllib.request.urlopen(req, timeout=5) as reply:
            assert reply.read() == b"ok"
    finally:
        server.shutdown(); server.server_close(); thread.join()
    assert seen == [("/start", b'{"x": 1}', "Bearer secret-key", "application/json"),
                    ("/end", b'{"x": 1}', "Bearer secret-key", "application/json")]
