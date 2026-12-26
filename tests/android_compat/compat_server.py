"""Extend the calibrated Phase 1 listeners with distinct DNS answers and edges."""
import ipaddress
import json
import os
from pathlib import Path
import signal
import socket
import socketserver
import ssl
import struct
import sys
import time
from http.server import ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "android_bypass"))
import server as base


def log(kind, side, key, **fields):
    if base.token.fullmatch(key):
        with base.lock:
            print(json.dumps(dict(kind=kind, side=side, key=key, t=time.time_ns(), **fields)), flush=True)


original_reply = base.reply


def reply(data, side):
    result = original_reply(data, side)
    if not result or result[6:8] != b"\0\1":
        return result
    name = data[13:13+data[12]].decode("ascii", "ignore").lower()
    if name == "fixture":
        return result
    size = 4 if result.endswith(ipaddress.ip_address(base.ip).packed) else 16
    # Fault controls are distinct, never applied to the normal hostname.
    # Simulate a missing answer on just one regional resolver.
    if name.endswith("-missp" if side=="physical" else "-misst"):
        log("negative",side,name)
        return result[:2] + struct.pack("!HHHHH",0x8183,1,0,0,0) + result[12:-size-12]
    if size == 4:
        address = "198.18.0.2" if side == "physical" else base.ip
        if (lab / "epoch").read_text().strip()=="away":
            address = "198.18.0.3" if side == "physical" else "198.18.0.4"
    else:
        address = "2001:db8:ab::2" if side == "physical" else "2001:db8:ab::1"
    ttl = 90 if name.startswith("warm-") else 0
    log("reply4" if size == 4 else "reply6", side, name, ttl=ttl, address=address)
    return result[:-size-6] + struct.pack("!IH", ttl, size) + ipaddress.ip_address(address).packed


base.event = log
base.reply = reply


class Edge(base.Http):
    def do_GET(self):
        if not self.path.startswith("/edge/"):
            return super().do_GET()
        nonce = self.path.split("/")[-1]
        # Independent normal and intentionally region-sensitive API controls.
        restricted = self.path.startswith("/edge/restricted/")
        status = 421 if restricted and self.server.region != self.server.side else 200
        log("restricted" if restricted else "edge", self.server.side, nonce,
            region=self.server.region, status=status)
        data = f"{status},{self.server.side},{self.server.region},{nonce}".encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)


class Login(base.Http):
    def do_GET(self):
        key = self.path.removeprefix("/")
        status = 200 if self.server.side == "physical" else 403
        log("login",self.server.side,key,status=status,ip=self.server.server_address[0])
        self.send_response(status)
        self.send_header("Content-Length","0")
        self.end_headers()


class Web6(ThreadingHTTPServer):
    address_family = socket.AF_INET6


class Udp6(socketserver.UDPServer):
    address_family = socket.AF_INET6


if __name__ == "__main__":
    lab = Path(sys.argv[1])
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(lab / "ca.pem", lab / "key.pem")
    base.serve(socketserver.UDPServer(("127.0.0.1", 53), base.Dns), "physical")
    for j, side in enumerate(("physical", "tunnel")):
        for addr in ("10.203.40.5","198.51.100.6"):
            base.serve(ThreadingHTTPServer((addr, 20180 + j),Login),side)
        for host, region in (("198.18.0.1", "tunnel"), ("198.18.0.2", "physical"),
                             ("198.18.0.5", "tunnel"),
                             ("198.18.0.3", "physical"), ("198.18.0.4", "tunnel"),
                             ("2001:db8:ab::1", "tunnel"), ("2001:db8:ab::2", "physical")):
            v6 = ":" in host
            web = (Web6 if v6 else ThreadingHTTPServer)((host, 20445 + j), Edge)
            web.region = region
            web.socket = ctx.wrap_socket(web.socket, server_side=True)
            base.serve(web, side)
            base.serve((Udp6 if v6 else socketserver.UDPServer)((host, 20000 + j), base.Payload), side)
    (lab / "pid").write_text(str(os.getpid()))
    (lab / "up").touch()
    signal.pause()
