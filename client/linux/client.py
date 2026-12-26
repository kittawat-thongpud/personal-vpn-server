"""Shared user-side operations for GTK and the CLI."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import policy
from runtime import prepare, GUARD

from profiles import MAX_PROFILE, PROTOCOLS, HTTP, SOCKS, Problem, parse, render, require, validate

LIB = Path("/usr/lib/personal-vpn")
UNITS = {"proxy": "personal-vpn-proxy.service", "tun": "personal-vpn-tun.service"}
LIVE = ("activating", "active", "deactivating", "reloading")
def proxy_info(info):
    ports = info.get("ports") or policy.PORTS
    return f"HTTP 127.0.0.1:{ports['http']}   ·   SOCKS5 127.0.0.1:{ports['socks']}"


def private(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not folder.is_symlink() and folder.stat().st_uid == os.getuid(), "Invalid profile directory.")
    if folder.stat().st_mode & 0o777 != 0o700:
        folder.chmod(0o700)
    return folder


def profile_path(name):
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,47}", name),
            "Use up to 48 letters, digits, dots, underscores or dashes. Start with a letter or digit.")
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return private(base / "personal-vpn" / "profiles") / (name + ".json")


def save(path, obj):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(obj, stream)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def names():
    return sorted(p.stem for p in profile_path("default").parent.glob("*.json") if p.is_file())


def read(name):
    path = profile_path(name)
    require(path.is_file() and not path.is_symlink(), "Profile not found.")
    require(path.stat().st_size <= MAX_PROFILE and not path.stat().st_mode & 0o077,
            "Profile must be private (chmod 600).")
    data = json.loads(path.read_bytes())
    require(isinstance(data, dict) and data and set(data) <= set(PROTOCOLS))
    entries = {key: validate(p) for key, p in data.items()}
    require(all(k == p["protocol"] for k, p in entries.items()))
    return entries


def add(name, files, replace=False):
    path = profile_path(name)
    require(not path.exists() or replace, "Name already exists. Choose another name or use --replace.")
    entries = {}
    for filename in files:
        with Path(filename).open("rb") as f:
            incoming = parse(f.read(MAX_PROFILE + 1))
        require(not entries.keys() & incoming.keys(), "Duplicate protocol. Select one export per protocol.")
        entries.update(incoming)
    require(entries and len({p["server"] for p in entries.values()}) == 1, "Use one server per profile.")
    save(path, entries)
    return entries


def ctl(mode, *args, timeout=6):
    user = ["--user"] if mode == "proxy" else []
    return subprocess.run(["/usr/bin/systemctl", *user, *args, UNITS[mode]], timeout=timeout,
                          capture_output=True, text=True)


def session_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return Path(runtime) / "personal-vpn" / "session.json"


def settings_path():
    return private(profile_path("default").parent.parent) / "settings.json"


def settings():
    path = settings_path()
    return policy.validate(json.loads(path.read_bytes()) if path.exists() else {})


def status():
    from operations import digest
    result, records = {}, {}
    for user, units in ((["--user"], [UNITS["proxy"]]), ([], [UNITS["tun"], GUARD])):
        r = subprocess.run(["/usr/bin/systemctl", *user, "show",
                            "--property=Id,ActiveState,StatusText,IPIngressBytes,IPEgressBytes", *units],
                           timeout=6, capture_output=True, text=True)
        for block in r.stdout.strip().split("\n\n"):
            fields = dict(x.split("=", 1) for x in block.splitlines() if "=" in x)
            if "Id" in fields:
                records[fields["Id"]] = fields
    for mode, unit in dict(UNITS, guard=GUARD).items():
        fields = records.get(unit, {})
        result[mode] = fields.get("ActiveState", "unavailable")
        if result[mode] in LIVE and fields.get("StatusText") and mode != "guard":
            try:
                data = json.loads(fields["StatusText"])
                result.update(data)
            except ValueError:
                pass
    if result["guard"] in LIVE and result["tun"] not in LIVE:
        result.update(phase="Paused", protected=True, cause="Guard retained · disconnect to release")
    if "active" in result.values():
        try:
            info = json.loads(session_path().read_bytes())
            mode = info["mode"]
            if (mode in UNITS and result[mode] == "active" and info["id"]
                    and info["id"] == result.get("session_id") and info["protocol"] in PROTOCOLS
                    and isinstance(info["profile"], str)):
                result.update(profile=info["profile"], protocol=info["protocol"], mode=mode)
                result["pending"] = digest(settings()) != info.get("policy")
        except (OSError, KeyError, ValueError, TypeError, Problem):
            pass  # A system tunnel can be owned by a different login.
    if result["tun"] in LIVE:
        try:
            stats = Path("/sys/class/net/pvntun0/statistics")
            result.update(sent=int((stats / "tx_bytes").read_text()), received=int((stats / "rx_bytes").read_text()))
        except (OSError, ValueError):
            pass
    elif result["proxy"] in LIVE:
        fields = records[UNITS["proxy"]]
        if all(fields.get(k, "").isdigit() and int(fields[k]) < 2**63 for k in ("IPIngressBytes", "IPEgressBytes")):
            result.update(sent=int(fields["IPEgressBytes"]), received=int(fields["IPIngressBytes"]))
    return result


def tunnel(command, profile=None):
    request = json.dumps(profile).encode() if profile else b""
    p = subprocess.run(["/usr/bin/pkexec", str(LIB / "pvn-tun"), command], input=request)
    require(p.returncode not in (126, 127), "Administrator authorization was denied or cancelled.")
    require(p.returncode == 0, "TUN failed. Check the profile, network and system service.")


def connect(name, mode, protocol=None):
    from operations import digest, proxy_lease
    require(mode in UNITS)
    options = read(name)
    if protocol is None:
        protocol = next(iter(options))
    require(protocol in options, "This profile does not have that protocol.")
    profile = options[protocol]
    prefs = settings()
    policy.check_mode(prefs, mode, files=True)
    profile = dict(profile, settings=prefs)
    folder = session_path().parent
    require(folder.parent.is_dir(), "Start a normal Ubuntu login session first.")
    private(folder)
    with (folder / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Problem("A connection is already starting.") from None
        current = status()
        require(not any(current[m] in LIVE for m in (*UNITS, "guard")), "Disconnect the active session first.")
        if mode == "tun":
            tunnel("start", profile)
        else:
            require(current["proxy"] != "unavailable", "Your systemd user session is unavailable.")
            path = folder / "proxy.json"
            save(path, prepare(profile, mode))
            try:
                require(ctl("proxy", "start", timeout=48).returncode == 0,
                        "Proxy failed. Check the profile, network and local ports.")
            finally:
                # The core has read its configuration. It does not hot-reload.
                path.unlink(missing_ok=True)
        now = status()
        require(now[mode] == "active", "Connection stopped before verification.")
        try:
            save(session_path(), dict(mode=mode, profile=name, protocol=protocol, id=now.get("session_id"),
                                      policy=digest(prefs)))
        except (OSError, subprocess.SubprocessError):
            pass  # The live unit remains authoritative.
        if mode == "proxy" and prefs["system_proxy"]:
            try:
                proxy_lease(ports=prefs["ports"])
            except Exception:
                disconnect("proxy")
                raise Problem("Desktop proxy conflict. Check GNOME proxy settings and permissions.") from None
        return f"{name} · {PROTOCOLS[protocol]} · {now.get('cause', 'Check status')}"


def disconnect(mode=None):
    current = status()
    for key in ([mode] if mode else UNITS):
        if current[key] not in LIVE and not (key == "tun" and current["guard"] in LIVE):
            continue
        if key == "proxy":
            require(ctl(key, "stop", timeout=20).returncode == 0, "Could not stop the proxy.")
            from operations import proxy_lease
            proxy_lease(restore=True)
        else:
            tunnel("stop")
        require(status()[key] not in LIVE, "The service is still active.")


def cli():
    import operations
    parser = argparse.ArgumentParser(prog="personal-vpn", description="Personal VPN · Peregrine")
    parser.add_argument("--version", action="version", version=(LIB / "VERSION").read_text().strip())
    commands = parser.add_subparsers(required=True, dest="action")
    imp = commands.add_parser("import", help="Save links.txt or one or both device JSON files")
    imp.add_argument("name")
    imp.add_argument("files", nargs="+")
    imp.add_argument("--replace", action="store_true")
    commands.add_parser("list")
    commands.add_parser("remove").add_argument("name")
    start = commands.add_parser("connect")
    start.add_argument("name")
    start.add_argument("--protocol", choices=PROTOCOLS)
    start.add_argument("--mode", choices=UNITS, default="proxy",
                       help="proxy exposes local ports only. tun changes routing on this machine.")
    commands.add_parser("disconnect").add_argument("--mode", choices=UNITS)
    commands.add_parser("status").add_argument("--json", action="store_true")
    commands.add_parser("gui")
    operations.commands(commands)
    args = parser.parse_args()
    require(os.geteuid() != 0, "Run as your normal user. TUN requests its own authorization.")
    os.umask(0o077)
    if args.action == "gui":
        try:
            import desktop
        except (ImportError, ValueError):
            raise Problem("Install python3-gi and gir1.2-gtk-3.0 for the desktop app.") from None
        desktop.run()
    elif args.action == "import":
        print("Imported", args.name, ", ".join(add(args.name, args.files, args.replace)))
    elif args.action == "remove":
        read(args.name)
        profile_path(args.name).unlink()
        print("Removed saved profile. Active sessions are unaffected.")
    elif args.action == "list":
        for name in names():
            print(name, ", ".join(read(name)))
    elif args.action == "connect":
        print(connect(args.name, args.mode, args.protocol))
        if args.mode == "proxy":
            print(proxy_info(status()))
    elif args.action == "status":
        info = status()
        print(json.dumps(info) if args.json else "\n".join(f"{k}  {v}" for k, v in info.items()))
        if not args.json and info["proxy"] == "active":
            print(proxy_info(info))
    elif args.action == "disconnect":
        disconnect(args.mode)
        print("Disconnect complete.")
    else:
        operations.execute(args)


if __name__ == "__main__":
    try:
        cli()
    except KeyboardInterrupt:
        sys.exit("Interrupted. Use personal-vpn status to check the service and personal-vpn disconnect to stop it.")
    except Problem as exc:
        sys.exit(str(exc))
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit("Operation failed. Check profile files, permissions and the systemd session.")
