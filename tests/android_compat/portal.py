"""Loopback-only test access point, controlled by the disposable runner."""
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

state = Path(sys.argv[1])


class AccessPoint(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        mode = state.read_text().strip()
        if self.path in ("/set/portal", "/set/open", "/set/unvalidated"):
            state.write_text(self.path.split("/")[-1])
            status = 204
        elif self.path in ("/epoch/home", "/epoch/away"):
            state.with_name("epoch").write_text(self.path.split("/")[-1])
            status = 204
        elif self.path.startswith("/login"):
            status = 200
        elif self.path.startswith("/grant"):
            state.write_text("open")
            status = 204
        else:
            status = {"open": 204, "portal": 302, "unvalidated": 503}[mode]
        print(mode,self.path[:40],status,flush=True)
        self.send_response(status)
        if status == 302:
            self.send_header("Location", "http://10.0.2.2:18181/login")
        body = b"login" if status == 200 else b""
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


ThreadingHTTPServer(("127.0.0.1", 18181), AccessPoint).serve_forever()
