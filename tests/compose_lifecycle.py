"""Destructive fixtures on disposable GitHub-hosted Ubuntu only. No VPS access."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
import os
import shutil
import socket
import socketserver
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time

import yaml
from integration import (PROJECT, Processes, binaries, exact, fixture, free_port,
                         json_read, json_write, must_fail, ready, socks_request)

BASE = "f536226ed9264ec9c32eedd220a06a830ee56898"
GOOD = "192.31.196.33"
DENIED = ("10.211.94.5", "169.254.169.254", "127.0.0.1", "::ffff:127.0.0.1")
TOOLS = {}


def run(*args):
    return subprocess.check_output(args, text=True, timeout=120)


class Echo(socketserver.BaseRequestHandler):
    def handle(self):
        while data := self.request.recv(1024):
            self.request.sendall(data)


@contextmanager
def echo():
    with ExitStack() as resources:
        for dest in (GOOD, *DENIED[:2]):
            run("ip", "addr", "add", dest + "/32", "dev", "lo")
            resources.callback(run, "ip", "addr", "del", dest + "/32", "dev", "lo")
        port = free_port()
        for dest in (GOOD, *DENIED[:3]):
            server = resources.enter_context(socketserver.ThreadingTCPServer((dest, port), Echo))
            server.daemon_threads = True
            threading.Thread(target=server.serve_forever, daemon=True).start()
            resources.callback(server.shutdown)
            with socket.create_connection((dest, port), timeout=2) as test:
                roundtrip(test)
        yield port


def roundtrip(sock):
    challenge = os.urandom(32)
    sock.sendall(challenge)
    if exact(sock, len(challenge)) != challenge:
        raise ConnectionError("no echo")


def production_udp(local, container):
    """Authenticate a real downstream flow and read only the container's UDP FDs."""
    pid = int(run("docker","inspect","--format","{{.State.Pid}}",container))
    def sizes():
        data = run("ss","-uanpmH","-O")
        return sorted(int(re.search(r"\brb(\d+)",line)[1]) for line in data.splitlines()
                      if f"pid={pid}," in line)
    before = sizes()
    assert before == [425984], before
    control, relay = socks_request(local, 0, command=3)
    with control, socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as client, \
            socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as target:
        client.settimeout(5)
        target.settimeout(5)
        target.bind((GOOD,0))
        relay = ("127.0.0.1",relay[1])
        token = os.urandom(128)
        header = bytes((0,0,0,1))+socket.inet_aton(GOOD)+struct.pack("!H",target.getsockname()[1])
        client.sendto(header+token,relay)
        request, source = target.recvfrom(2048)
        assert request == token
        target.sendto(request,source)
        assert client.recvfrom(2048)[0] == header+token
        active = sizes()
        assert active == [393216,425984], active
        print("PASS production UDP roundtrip, forwarding 393216 B, listener 425984 B")


def exercise(work, tls, port):
    old, new = work / "legacy", work / "upgrade"
    old.mkdir()
    new.mkdir()
    (old/"vpnctl.py").write_text(run("git", "show", BASE + ":vpnctl.py"))
    def cli(root, *args):
        script = old/"vpnctl.py" if root == old else PROJECT/"vpnctl.py"
        return run(sys.executable, str(script), "--root", str(root), *args)
    cli(old, "init", "--endpoint", "127.0.0.1", "--reality-target", f"127.0.0.1:{tls}",
        "--reality-sni", "localhost", "--bind", "127.0.0.1", "--reality-port", str(free_port()),
        "--hy2-port", str(free_port(socket.SOCK_DGRAM)))
    for device in ("alice", "bob"):
        cli(old, "add-device", device)
    cli(old, "doctor")
    backup = work/"backup"
    shutil.copytree(old, backup)
    original = json_read(backup/".state/server.json")
    clients = Processes(work)
    servers = Processes(work)

    def proxy(user, core, rejected=False):
        config = json_read(backup/"exports"/user/(core+".json"))
        local = free_port()
        if core == "xray":
            config["inbounds"][0]["port"] = local
        else:
            config["socks5"]["listen"] = f"127.0.0.1:{local}"
        path = work/f"{user}-{core}-{local}.json"
        json_write(path, config)
        process = clients.start(path.stem, [TOOLS[core], *(
            ["run","-config"] if core == "xray" else ["client","-c"]), path])
        try:
            ready(process, local)
        except RuntimeError:
            if not (rejected and core == "hysteria" and process.poll() not in (None,0)):
                raise
        return local

    def live(local, host=GOOD):
        sock, _ = socks_request(local, port, host=host)
        try:
            roundtrip(sock)
        except BaseException:
            sock.close()
            raise
        return sock

    def legacy(revoked):
        hx = json_read(old/"runtime/hysteria.json")
        hx["tls"] = {k:str(old/"runtime"/f"tls.{ext}") for k,ext in (("key","key"),("cert","crt"))}
        json_write(work/"legacy-hy.json", hx)
        servers.start("legacy-x", [TOOLS["xray"],"run","-config",old/"runtime/xray.json"])
        servers.start("legacy-h", [TOOLS["hysteria"],"server","-c",work/"legacy-hy.json"])
        time.sleep(0.6)
        for core in TOOLS:
            live(proxy("bob",core)).close()
            if revoked:
                local = proxy("alice",core,True)
                must_fail(lambda: live(local), "legacy rollback restored Alice")
        clients.close()
        servers.close()
        print("PASS legacy data path, rollback =",revoked)

    document = yaml.safe_load((PROJECT/"compose.yaml").read_text())
    document["name"] = "peregrine-lifecycle"
    document.pop("x-runtime")
    for service in document["services"].values():
        for key in ("ports","networks","sysctls","build"):
            service.pop(key,None)
        # Isolated CI host, both listeners on random loopback ports only.
        service.update(network_mode="host",restart="no")
    (new/"compose.yaml").write_text(yaml.safe_dump(document))
    compose = ["docker","compose","-f",str(new/"compose.yaml"),"--profile","hy2"]
    def starts():
        return {k:run("docker","inspect","-f","{{.State.StartedAt}}",run(*compose,"ps","-q",k).strip()).strip() for k in TOOLS}
    try:
        legacy(False)
        shutil.copytree(backup/".state",new/".state")
        for ext in ("crt","key"):
            run("install","-D","-m","640","-g","10002",backup/"runtime"/("tls."+ext),new/"runtime/hysteria"/("tls."+ext))
        cli(new,"render")
        cli(new,"doctor")
        assert (backup/"runtime/tls.crt").read_bytes() == (new/"runtime/hysteria/tls.crt").read_bytes()
        assert json_read(new/".state/server.json")["devices"] == original["devices"]
        cli(new,"start")
        time.sleep(0.6)
        with ExitStack() as sessions:
            paths = {}
            for core in TOOLS:
                for device in ("alice","bob"):
                    local = proxy(device,core)
                    paths[device,core] = sessions.enter_context(live(local))
                for ip in DENIED:
                    must_fail(lambda: live(local,ip),core+" "+ip)
                    live(local).close()
                    print("PASS restrictive ACL with positive control",core,ip)
            production_udp(proxy("bob","hysteria"),run(*compose,"ps","-q","hysteria").strip())
            before = starts()
            for sock in paths.values():
                roundtrip(sock)
            started = time.monotonic()
            print(cli(new,"revoke-device","alice","--apply"))
            after = starts()
            print("StartedAt",before,after)
            for core in TOOLS:
                assert after[core] > before[core]
                live(proxy("bob",core)).close()
                print("Bob reconnected",core,"elapsed ms (upper bound)",round((time.monotonic()-started)*1000))
            for core in TOOLS:
                sock = paths["alice",core]
                must_fail(lambda: roundtrip(sock),core+" retained revoked stream")
                local = proxy("alice",core,True)
                must_fail(lambda: live(local),core+" reauthenticated Alice")
                live(proxy("bob",core)).close()
                print("PASS old stream unusable and re-auth denied",core)
        clients.close()
        run(*compose,"down","-v")
        latest = json_read(new/".state/server.json")
        assert not latest["devices"]["alice"]["active"] and latest["devices"]["bob"] == original["devices"]["bob"]
        cli(old,"revoke-device","alice")
        cli(old,"render")
        cli(old,"doctor")
        assert json_read(old/".state/server.json")["devices"] == latest["devices"]
        legacy(True)
    finally:
        clients.close()
        servers.close()
        run(*compose,"down","-v")


if __name__ == "__main__":
    if os.getenv("GITHUB_ACTIONS") != "true" or os.geteuid() != 0:
        raise SystemExit("Run on isolated CI only")
    TOOLS.update(zip(("xray","hysteria"), binaries(True)))
    with tempfile.TemporaryDirectory() as tmp, fixture(Path(tmp),tls=True) as tls, echo() as port:
        exercise(Path(tmp),tls,port)
