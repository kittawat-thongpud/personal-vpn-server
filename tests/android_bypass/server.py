"""Two endpoint views, one address as seen by the guest. Record only synthetic IDs."""
import ipaddress
import os
import json
import re
import signal
import socketserver
import ssl
import struct
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ip = "198.18.0.1"
token = re.compile(r"[a-z0-9-]{1,60}")
lock = threading.Lock()


def event(kind, side, key):
    if token.fullmatch(key):
        with lock:
            print(json.dumps(dict(kind=kind, side=side, key=key)), flush=True)


def reply(data, side):
    # Only a single uncompressed question. No recursion or upstream at all.
    if len(data) < 17 or data[4:6] != b"\0\1" or data[2] & 128:
        return b""
    i, labels = 12, []
    while i < len(data) and data[i]:
        size = data[i]
        if size > 63 or i + size >= len(data):
            return b""
        labels.append(data[i+1:i+1+size].decode("ascii", "replace").lower())
        i += size + 1
    end = i + 5
    if end > len(data):
        return b""
    typ, cls = struct.unpack("!HH", data[i+1:end])
    valid = cls == 1 and (labels == ["fixture", "local"] or
                          len(labels) == 4 and labels[1:] == ["shop", "ab", "test"])
    if valid and len(labels) == 4 and typ in (1, 28):
        event("A" if typ == 1 else "AAAA", side, labels[0])
    # Identical answer on both sides, so DNS does not determine which path wins.
    address = {1: ip, 28: "2001:db8::1"}.get(typ) if valid else None
    rr = b""
    if address:
        packed = ipaddress.ip_address(address).packed
        rr = struct.pack("!HHHIH", 0xc00c, typ, 1, 0, len(packed)) + packed
    return (data[:2] + struct.pack("!HHHHH", 0x8180 if valid else 0x8183,
                                    1, int(bool(rr)), 0, 0) + data[12:end] + rr)


class Dns(socketserver.BaseRequestHandler):
    def handle(self):
        data, sock = self.request
        answer = reply(data, "physical")
        if answer:
            sock.sendto(answer, self.client_address)


class Payload(socketserver.BaseRequestHandler):
    def handle(self):
        data, sock = self.request
        key = data.decode("ascii", "replace")
        if token.fullmatch(key):
            event("udp", self.server.side, key)
            sock.sendto((self.server.side + "-" + key).encode(), self.client_address)


class Http(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def respond(self, data, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != "/dns-query":
            return self.send_error(404)
        size = int(self.headers.get("Content-Length", 0))
        if not 0 < size < 8192:
            return self.send_error(400)
        self.respond(reply(self.rfile.read(size), self.server.side), "application/dns-message")

    def do_GET(self):
        path = urlsplit(self.path)
        if path.path == "/dns-query":
            from base64 import urlsafe_b64decode
            from urllib.parse import parse_qs
            data = urlsafe_b64decode(parse_qs(path.query)["dns"][0] + "===")
            self.respond(reply(data, self.server.side), "application/dns-message")
        elif path.path == "/ip":
            self.respond(ip.encode(), "text/plain")
        elif path.path.startswith("/r/") and token.fullmatch(path.path[3:]):
            key = path.path[3:]
            event("https", self.server.side, key)
            self.respond((self.server.side + "-" + key).encode(), "text/plain")
        else:
            self.send_error(404)


def serve(server, side):
    server.side = side
    threading.Thread(target=server.serve_forever, daemon=True).start()


if __name__ == "__main__":
    lab = Path(sys.argv[1])
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(lab / "ca.pem", lab / "key.pem")
    serve(socketserver.UDPServer(("127.0.0.1", 53), Dns), "physical")
    for j, side in enumerate(("physical", "tunnel")):
        serve(socketserver.UDPServer((ip, 20000 + j), Payload), side)
        web = ThreadingHTTPServer((ip, 20445 + j), Http)
        web.socket = ctx.wrap_socket(web.socket, server_side=True)
        serve(web, side)
    (lab / "pid").write_text(str(os.getpid()))
    (lab / "up").touch()
    signal.pause()
