"""Fixed service operations. No user-provided path, command or nft expression."""
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import random
import secrets
import signal
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

import policy
from profiles import HTTP, INTERFACE, Problem, render, require

TABLE = "17890"
STATE = Path("/run/personal-vpn-link")
ROOT = Path("/run/personal-vpn-launch")
UNIT = "personal-vpn-tun.service"
GUARD = "personal-vpn-guard.service"
BINARY = "/usr/lib/personal-vpn/sing-box"


def prepare(request, mode):
    s = policy.validate(request.get("settings", {}))
    policy.check_mode(s, mode, files=True)
    n = policy.locks(s)
    return dict(config=render(request, mode, s), session_id=secrets.token_hex(16),
                locks=n, guarded=bool(n or s["kill_switch"]),
                auto=s["auto_recover"], lan=s["lan"], mesh=s["mesh"],
                split=not (s["dns_shield"] or s["kill_switch"] or
                           any(r["action"] != "Bypass" for r in policy.active(s, "app"))),
                split_domains=[t for r in policy.active(s, "site") if r["kind"] == "Domain"
                               and r["action"] == "Bypass" for t in policy.targets("Domain", r["target"])],
                exclude=not (n or s["kill_switch"] or s["dns_shield"] or
                             s["app"]["mode"] != "Disabled" or s["site"]["mode"] != "Disabled"))


def admin(action):
    require(os.geteuid() == 0, "Administrator permission is required for TUN.")
    os.umask(0o077)
    ctl = ["/usr/bin/systemctl"]
    if action in ("pause", "retry"):
        subprocess.run(ctl + ["kill", "--kill-who=main", "-s",
                               "SIGUSR1" if action == "pause" else "SIGUSR2", UNIT], check=True)
        return
    require(action in ("start", "stop"))
    if action == "start":
        raw = sys.stdin.buffer.read(4194305)
        require(len(raw) <= 4194304)
        session = prepare(json.loads(raw), "tun")
    ROOT.mkdir(mode=0o700, exist_ok=True)
    with (ROOT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action == "stop":
            subprocess.run(ctl + ["stop", UNIT], check=True)
            subprocess.run(ctl + ["stop", GUARD], check=True)
            return
        for unit in (UNIT, GUARD):
            state = subprocess.check_output(ctl + ["show", "-p", "ActiveState", "--value", unit], text=True)
            require(state.strip() in ("inactive", "failed"), "Disconnect the existing TUN session first.")
        path = ROOT / "config.json"
        try:
            path.write_text(json.dumps(session), encoding="ascii")
            if session["guarded"]:
                subprocess.run(ctl + ["start", GUARD], check=True)
            subprocess.run(ctl + ["start", UNIT], check=True)
        finally:
            path.write_bytes(b"")


def nft(script):
    subprocess.run(["/usr/sbin/nft", "-f", "-"], input=script + "\n", text=True, check=True)


def lock():
    # This unit outlives the supervisor, including when the latter is SIGKILLed.
    # "create" fails if a table already exists. Never flush global rules.
    nft(f"""create table inet pvn_guard
add chain inet pvn_guard output {{ type filter hook output priority -10; policy drop; }}
add rule inet pvn_guard output oifname {{ "lo", "{INTERFACE}" }} accept
add rule inet pvn_guard output meta skuid {os.getuid()} meta mark {{ {policy.DIRECT}, {policy.TRANSPORT} }} accept
add rule inet pvn_guard output udp sport 68 udp dport 67 accept
add rule inet pvn_guard output udp sport 546 udp dport 547 accept
add rule inet pvn_guard output icmpv6 type {{ nd-neighbor-solicit, nd-neighbor-advert, nd-router-solicit }} accept
add rule inet pvn_guard output counter drop""")


def pause_network(enable):
    marker = STATE / "pause"
    if enable and not marker.exists():
        nft(f"""create table inet pvn_pause
add chain inet pvn_pause output {{ type filter hook output priority -11; policy accept; }}
add rule inet pvn_pause output meta skuid {os.getuid()} meta mark {policy.TRANSPORT} drop""")
        marker.touch()
    if not enable and marker.exists():
        nft("delete table inet pvn_pause")
        marker.unlink()


def ip(*args, check=True):
    return subprocess.run(["/usr/sbin/ip", *args], check=check, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


def rule(family, action, marked=False):
    # Local, unmarked application traffic cannot borrow the server exception.
    return [family, "rule", action, "pref", "17888" if marked else TABLE, "iif", "lo",
            *(["fwmark", f"{policy.DIRECT}/0xfffffffe", "lookup", "main"] if marked else ["lookup", TABLE])]


def free_table():
    for family in ("-4", "-6"):
        rules = json.loads(ip("-j", family, "rule", "show").stdout)
        routes = json.loads(ip("-j", family, "route", "show", "table", "all").stdout)
        require(not any(str(r.get("priority")) in ("17888", "17889", TABLE) or str(r.get("table")) == TABLE
                        for r in rules + routes), "Reserved VPN routing table is in use.")
    require(ip("link", "show", "dev", INTERFACE, check=False).returncode != 0,
            "VPN interface is already in use.")


def local_routes(session, family):
    if not (session["lan"] or session["mesh"]):
        return
    for route in json.loads(ip("-j", family, "route", "show", "table", "main").stdout):
        dev, dst = route.get("dev", ""), route.get("dst", "default")
        if not dev or dev in ("lo", INTERFACE) or dst == "default" or "linkdown" in route.get("flags", []):
            continue
        mesh = dev.startswith(("zt", "tailscale"))
        if mesh and not session["mesh"] or not mesh and (not session["lan"] or route.get("gateway")):
            continue
        net = ipaddress.ip_network(dst)
        allowed = policy.LAN + (policy.MESH if mesh else [])
        if any(net.version == x.version and net.subnet_of(x) for x in map(ipaddress.ip_network, allowed)):
            yield str(net), mesh


def configure_local(session):
    config = session["config"]
    local = dict(pair for family in ("-4", "-6") for pair in local_routes(session, family))
    session["prefixes"] = sorted(local)
    if local and not session["exclude"]:
        rules = config["route"]["rules"]
        if "action" not in rules[-1] or len(rules[-1]) != 1:
            rules.append(policy.decision("Bypass", ip_cidr=sorted(local)))
            if not any(x["tag"] == "direct" for x in config["outbounds"]):
                config["outbounds"].append(dict(type="direct", tag="direct", routing_mark=policy.DIRECT))
    if not session["split"]:
        return
    # Trust only numeric resolvers from this host's active network. No public
    # fallback or forwarding the local stub back into our own DNS capture.
    dns = config["dns"]
    for source in (Path("/run/systemd/resolve/resolv.conf"), Path("/etc/resolv.conf")):
        try:
            lines = source.read_text().splitlines()
        except OSError:
            continue
        for line in lines:
            parts = line.split()
            if len(parts) < 2 or parts[0] != "nameserver":
                continue
            try:
                host = ipaddress.ip_address(parts[1])
            except ValueError:
                continue
            if host.is_loopback or host.is_multicast or host.is_unspecified or "%" in parts[1]:
                continue
            match = next((mesh for prefix, mesh in local.items() if host in ipaddress.ip_network(prefix)), None)
            if match is None and not session["split_domains"]:
                continue
            tag = "uplink-" + str(len(dns["servers"]))
            dns["servers"].append(dict(type="udp", tag=tag, server=str(host), routing_mark=policy.DIRECT))
            for rule in dns.setdefault("rules", []):
                if rule["domain_suffix"][0] in session["split_domains"] and rule.get("server") == "remote":
                    rule["server"] = tag
            if match is not None:
                dns["rules"].append(dict(domain_suffix=["ts.net"] if match else ["lan", "local"],
                                         server=tag, action="route"))
        if len(dns["servers"]) > 1:
            return


def setup_routes(session):
    for _ in range(80):
        if ip("link", "show", "dev", INTERFACE, check=False).returncode == 0:
            break
        time.sleep(.1)
    else:
        raise Problem("VPN interface did not appear.")
    thrown = []
    for family in ("-4", "-6"):
        ip(family, "route", "add", "default", "dev", INTERFACE, "table", TABLE)
        for dest in session["prefixes"] if session["exclude"] else ():
            if ipaddress.ip_network(dest).version != int(family[1]):
                continue
            ip(family, "route", "add", "throw", dest, "table", TABLE)
            thrown.append((family, dest))
            (STATE / "excluded").write_text(json.dumps(thrown))
        ip(*rule(family, "add"))
        (STATE / family).touch()
    require("dev " + INTERFACE in ip("-4", "route", "get", "1.1.1.1").stdout,
            "A different network rule is taking precedence.")
    return len(thrown)


def cleanup():
    # Remove only entries recorded by this invocation. The TUN defaults are
    # tied to the core's fd and go away when it is closed.
    for family in ("-6", "-4"):
        for marked in (False, True):
            marker = STATE / (family + ("-mark" if marked else ""))
            if marker.exists():
                ip(*rule(family, "del", marked), check=False)
                marker.unlink()
        marker = STATE / (family + "-stop")
        if marker.exists():
            ip(family, "rule", "del", "pref", "17889", "iif", "lo", "fwmark",
               f"{policy.DIRECT}/0xfffffffe", "prohibit", check=False)
            marker.unlink()
    path = STATE / "excluded"
    if path.exists():
        for family, dest in json.loads(path.read_text()):
            ip(family, "route", "del", "throw", dest, "table", TABLE, check=False)
        path.unlink()
    pause_network(False)


def notify(payload, ready=False):
    addr = os.environ["NOTIFY_SOCKET"]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.connect("\0" + addr[1:] if addr.startswith("@") else addr)
        sock.send((("READY=1\n" if ready else "") + "STATUS=" + json.dumps(payload)).encode())


def retry_delay(attempt):
    return min(30, min(30, 2 ** attempt) * random.uniform(.8, 1.2))


def probe(mode, url, extra, pending, attempts=1, port=HTTP):
    path = (["--proxy", f"http://127.0.0.1:{port}", "--noproxy", ""]
            if mode == "proxy" else ["--interface", "if!" + INTERFACE, "--noproxy", "*"])
    cmd = ["/usr/bin/curl", "-q", "--silent", "--fail", "--max-time", "7",
           "--connect-timeout", "5", "--max-filesize", "16384", *path, *extra, url]
    for _ in range(attempts):
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as test:
            while True:
                if pending():
                    test.kill()
                    return "", "Cancelled"
                try:
                    output, _ = test.communicate(timeout=.1)
                    break
                except subprocess.TimeoutExpired:
                    continue
        error = {7: "Dial failed", 28: "HTTPS timed out", 35: "TLS handshake failed",
                 60: "Certificate rejected", 22: "HTTP error"}.get(test.returncode, "Invalid HTTPS reply")
        if test.returncode == 0:
            lines = output.decode("ascii", "replace").strip().splitlines()
            for value in lines:
                if value.startswith("ip=") or len(lines) == 1:
                    try:
                        return str(ipaddress.ip_address(value.removeprefix("ip="))), ""
                    except ValueError:
                        pass
        time.sleep(.3)
    return "", error


def supervise(mode, url="https://1.1.1.1/cdn-cgi/trace", extra=()):
    tun = mode == "tun"
    saved = STATE / "protected"
    data = sys.stdin.buffer.read() if tun else (Path(os.environ["XDG_RUNTIME_DIR"]) / "personal-vpn/proxy.json").read_bytes()
    restarting = not data
    if restarting:
        require(tun and saved.exists(), "No protected session to restore.")
        data = saved.read_bytes()
    session = json.loads(data)
    if tun:
        configure_local(session)
    config = session["config"]
    if tun and session["guarded"] and not restarting:
        saved.write_bytes(data)
    # A verification request must never be routed to a direct default.
    check = urlsplit(url)
    rules = config["route"].setdefault("rules", [])
    index = next((n for n, r in enumerate(rules) if r["action"] == "route" or len(r) == 1), len(rules))
    rules.insert(index, policy.decision("Tunnel", ip_cidr=[str(ipaddress.ip_network(check.hostname))],
                                        port=check.port or 443, network="tcp"))
    command = None
    def control(sig, _):
        nonlocal command
        command = "pause" if sig == signal.SIGUSR1 else "retry"
    signal.signal(signal.SIGUSR1, control)
    signal.signal(signal.SIGUSR2, control)
    paused_file = STATE / "hold"
    paused = tun and restarting and paused_file.exists()
    ready = False
    core = None
    fails = excluded = 0
    due = 0
    last_check = 0
    last_path = None
    pause_reason = "Connection paused"
    events = []
    def report(phase, cause, verified="", delay=0):
        nonlocal ready
        event = dict(time=int(time.time()), phase=phase, cause=cause, attempt=fails)
        events.append(event)
        del events[:-32]
        payload = dict(**event, session_id=session["session_id"], exit_ip=verified,
                       retry_at=int(time.time()+delay) if delay else 0,
                       ports={} if tun else {x["type"]: x["listen_port"] for x in config["inbounds"]},
                       locks=session["locks"], protected=session["guarded"], exclusions=excluded,
                       bypass_mode="os_excluded" if excluded else "policy_direct", events=events)
        start = not ready and phase in ("Connected", "Paused")
        notify(payload, start)
        ready |= start
    def close():
        nonlocal core
        if core is not None:
            if core.poll() is None:
                core.terminate()
                try:
                    core.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    core.kill()
                    core.wait()
            core = None
        if tun:
            cleanup()
    try:
        while True:
            if command == "pause":
                command = None
                paused = True
                if tun:
                    paused_file.touch()
                    pause_network(True)
                else:
                    close()
                report("Paused", pause_reason)
                pause_reason = "Connection paused"
            if command == "retry":
                command = None
                paused, fails, due = False, 0, 0
                if tun:
                    paused_file.unlink(missing_ok=True)
                    pause_network(False)
                report("Reconnecting", "User requested retry")
            if core is not None and core.poll() is not None:
                close()
                fails += 1
                if not session["auto"] or fails > 5:
                    paused = True
                    report("Paused", "Core stopped · retry when ready")
                    if not session["guarded"]:
                        raise Problem("Core stopped.")
                else:
                    due = time.monotonic() + retry_delay(fails)
                    report("Reconnecting", "Core stopped", delay=due-time.monotonic())
            if not paused and core is not None and time.monotonic() - last_check >= 3:
                last_check = time.monotonic()
                server = config["outbounds"][0]["server"]
                path = ip("-j", "route", "get", server, *(["mark", str(policy.TRANSPORT)] if tun else []),
                          check=False)
                route = json.loads(path.stdout)[0] if path.returncode == 0 and path.stdout.strip() else {}
                new_path = (route.get("dev"), route.get("gateway"), route.get("prefsrc"))
                if last_path is not None and new_path != last_path:
                    # A changed OS route schedules an in-tunnel check. Only a
                    # failed VPN request can demote an otherwise healthy link.
                    due = 0
                    events.append(dict(time=int(time.time()), phase="Network", cause="Uplink changed"))
                last_path = new_path
            if (paused and (core is not None or not tun or fails > 5 or (fails and not session["auto"]))) or time.monotonic() < due:
                time.sleep(.15)
                continue
            if core is None:
                if tun:
                    free_table()
                    for family in ("-4", "-6"):
                        ip(*rule(family, "add", True))
                        (STATE / (family + "-mark")).touch()
                        ip(family, "rule", "add", "pref", "17889", "iif", "lo", "fwmark",
                           f"{policy.DIRECT}/0xfffffffe", "prohibit")
                        (STATE / (family + "-stop")).touch()
                    if paused:
                        pause_network(True)
                report("Connecting", "Starting core")
                core = subprocess.Popen([BINARY, "run", "-c", "stdin"], stdin=subprocess.PIPE,
                                        env={"PATH": "/usr/bin:/usr/sbin"}, stderr=subprocess.DEVNULL)
                try:
                    core.stdin.write(json.dumps(config).encode())
                    core.stdin.close()
                except BrokenPipeError:
                    raise Problem("Core rejected configuration.") from None
                if tun:
                    excluded = setup_routes(session)
                else:
                    time.sleep(.3)
                if paused:
                    report("Paused", "Connection paused")
                    continue
            if command:
                continue
            if not ready or fails:
                report("Verifying", "Checking the VPN exit")
            address, error = probe(mode, url, extra, lambda: command is not None, 3 if not ready else 1,
                                   HTTP if tun else config["inbounds"][0]["listen_port"])
            if command:
                continue
            if address:
                fails = 0
                report("Connected", "VPN exit verified", address)
                due = time.monotonic() + 30
            elif not ready and not session["guarded"]:
                raise Problem(error)
            else:
                fails += 1
                if not session["auto"] or fails > 5 or not ready:
                    pause_reason = error
                    command = "pause"
                    report("Action required", error)
                else:
                    delay = retry_delay(fails)
                    report("Degraded" if fails == 1 else "Reconnecting", error, delay=delay)
                    due = time.monotonic() + delay
                    if fails == 3 and not tun:
                        close()
    finally:
        close()


def main(action):
    if action == "prepare":
        free_table()
    elif action in ("run", "proxy"):
        supervise("tun" if action == "run" else "proxy")
    elif action == "cleanup":
        cleanup()
    elif action == "restore-proxy":
        from operations import proxy_lease
        proxy_lease(restore=True)
    elif action == "lock":
        lock()
    elif action == "unlock":
        nft("delete table inet pvn_guard")
    else:
        raise Problem("Invalid service operation.")
