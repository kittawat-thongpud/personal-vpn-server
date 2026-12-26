"""Fixed service entry points. No untrusted command, executable or config paths."""
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from profiles import HTTP, INTERFACE, MAX_PROFILE, Problem, render, require

TABLE = "17890"
PREF = "17890"
STATE = Path("/run/personal-vpn-link")
ROOT = Path("/run/personal-vpn-launch")
UNIT = "personal-vpn-tun.service"


def admin(action):
    require(os.geteuid() == 0, "Administrator permission is required for TUN.")
    os.umask(0o077)
    ctl = ["/usr/bin/systemctl"]
    if action == "stop":
        subprocess.run(ctl + ["stop", UNIT], check=True)
        return
    require(action == "start")
    # Only the credential fields are accepted. The system unit and all file
    # names are fixed. PID 1 opens the private file before dropping privileges.
    raw = sys.stdin.buffer.read(MAX_PROFILE + 1)
    require(len(raw) <= MAX_PROFILE)
    config = render(json.loads(raw), "tun")
    ROOT.mkdir(mode=0o700, exist_ok=True)
    with (ROOT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = subprocess.check_output(ctl + ["show", "-p", "ActiveState", "--value", UNIT], text=True)
        require(state.strip() in ("inactive", "failed"), "TUN is already running.")
        path = ROOT / "config.json"
        try:
            path.write_text(json.dumps(config), encoding="ascii")
            subprocess.run(ctl + ["start", UNIT], check=True)
        finally:
            # PID 1 may reopen stdin for ExecStopPost. Keep an empty, root-only
            # file for the remainder of this boot, never the launch credentials.
            path.write_bytes(b"")


def ip(*args, check=True):
    return subprocess.run(["/usr/sbin/ip", *args], check=check, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


def rule(family, action):
    # iif lo limits policy routing to local traffic, leaving forwarded packets alone.
    return [family, "rule", action, "pref", PREF, "iif", "lo", "lookup", TABLE]


def free_table():
    for family in ("-4", "-6"):
        rules = json.loads(ip("-j", family, "rule", "show").stdout)
        routes = json.loads(ip("-j", family, "route", "show", "table", "all").stdout)
        require(not any(str(r.get("priority")) == PREF or str(r.get("table")) == TABLE
                        for r in rules + routes), "Reserved VPN routing table is in use.")
    require(ip("link", "show", "dev", INTERFACE, check=False).returncode != 0,
            "VPN interface is already in use.")


def run_core():
    # StandardInput=file: is a seekable descriptor. Avoid sharing credentials
    # through environment variables, command arguments or a group-readable path.
    config = json.load(sys.stdin.buffer)
    endpoint = ipaddress.ip_address(config["outbounds"][0]["server"])
    (STATE / "target").write_text(str(endpoint), encoding="ascii")
    os.lseek(0, 0, os.SEEK_SET)
    binary = "/usr/lib/personal-vpn/sing-box"
    os.execv(binary, [binary, "run", "-c", "stdin"])


def setup_routes():
    for _ in range(80):
        if ip("link", "show", "dev", INTERFACE, check=False).returncode == 0:
            break
        time.sleep(.1)
    else:
        raise Problem("VPN interface did not appear.")
    endpoint = ipaddress.ip_address((STATE / "target").read_text(encoding="ascii"))
    # The exception allows only the server address to use the normal uplink.
    family = "-4" if endpoint.version == 4 else "-6"
    ip(family, "route", "add", "throw", str(endpoint), "table", TABLE)
    (STATE / "endpoint").write_text(str(endpoint), encoding="ascii")
    for family in ("-4", "-6"):
        ip(family, "route", "add", "default", "dev", INTERFACE, "table", TABLE)
        ip(*rule(family, "add"))
        (STATE / family).touch()
    require("dev " + INTERFACE in ip("-4", "route", "get", "1.1.1.1").stdout,
            "A different network rule is taking precedence.")


def cleanup():
    # ExecStopPost runs after normal stop, a failed verification or a core crash.
    # An interrupted operation must not flush an unrelated route table.
    for family in ("-6", "-4"):
        marker = STATE / family
        if marker.exists():
            ip(*rule(family, "del"), check=False)
            marker.unlink()
    path = STATE / "endpoint"
    if path.exists():
        endpoint = ipaddress.ip_address(path.read_text(encoding="ascii"))
        ip("-4" if endpoint.version == 4 else "-6", "route", "del", "throw",
           str(endpoint), "table", TABLE, check=False)
        path.unlink()


def probe(mode, url="https://1.1.1.1/cdn-cgi/trace", extra=()):
    # Never fall back to a physical HTTP client. -q disables user curlrc.
    path = (["--proxy", f"http://127.0.0.1:{HTTP}", "--noproxy", ""]
            if mode == "proxy" else ["--interface", "if!" + INTERFACE, "--noproxy", "*"])
    cmd = ["/usr/bin/curl", "-q", "--silent", "--fail", "--max-time", "7",
           "--connect-timeout", "5", "--max-filesize", "16384", *path, *extra, url]
    for _ in range(3):
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if result.returncode:
            print(f"HTTPS check via {mode} failed (curl {result.returncode}).", file=sys.stderr)
        if result.returncode == 0:
            lines = result.stdout.decode("ascii", "replace").strip().splitlines()
            for value in lines:
                if value.startswith("ip=") or len(lines) == 1:
                    try:
                        ipaddress.ip_address(value.removeprefix("ip="))
                        return
                    except ValueError:
                        pass
        time.sleep(.5)
    raise Problem("VPN HTTPS verification failed.")


def main(action):
    if action == "prepare":
        free_table()
    elif action == "run":
        run_core()
    elif action == "activate":
        setup_routes()
        probe("tun")
    elif action == "cleanup":
        cleanup()
    elif action == "verify-proxy":
        probe("proxy")
    else:
        raise Problem("Invalid service operation.")
