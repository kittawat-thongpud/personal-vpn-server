"""Shared CLI / desktop settings, process discovery, inspection and recovery."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import time

import client
import policy
from profiles import HTTP, SOCKS, Problem, require, validate


def digest(s):
    live = {k: v for k, v in s.items() if k != "light"}
    return hashlib.sha256(json.dumps(live, sort_keys=True).encode()).hexdigest()


def change(key, *, mode=None, rule=None, index=None, value=None, site_file=None):
    s = client.settings()
    if key in policy.PRESETS:
        s[key] = value
    elif key == "ports":
        s[key] = value
    elif site_file:
        with Path(site_file).open("rb") as stream:
            s["site"] = policy.read_sites(stream.read(policy.MAX_SITE + 1))
    elif mode is not None:
        s[key]["mode"] = mode
    else:
        rules = s[key]["rules"]
        if rule and key == "app":
            path = os.path.realpath(rule["target"])
            require(os.path.isabs(rule["target"]) and policy.usable(path), "Choose an installed executable.")
            rule = dict(rule, target=path)
        if index is None:
            rules.append(rule)
            if s[key]["mode"] == "Disabled":
                s[key]["mode"] = "Tunnel"
        else:
            require(0 < index <= len(rules), "Rule number does not exist.")
            if rule:
                rules[index - 1] = rule
            else:
                rules.pop(index - 1)
    s = policy.validate(s)
    if client.status()["proxy"] in client.LIVE:
        policy.check_mode(s, "proxy")
    client.save(client.settings_path(), s)
    return s


def save_export(filename, data):
    # Exports never overwrite an existing profile or follow a symlink.
    with Path(filename).open("x", encoding="utf-8") as stream:
        os.fchmod(stream.fileno(), 0o600)
        json.dump(data, stream, ensure_ascii=False)


def export_sites(filename):
    save_export(filename, dict(format=policy.FORMAT, version=1, **client.settings()["site"]))


def edit_profile(name, protocol, server, port, sni, fingerprint=None):
    entries = client.read(name)
    require(protocol in entries, "Select an available protocol.")
    entries[protocol].update(port=int(port), sni=sni)
    if fingerprint and protocol == "reality":
        entries[protocol]["fingerprint"] = fingerprint
    client.save(client.profile_path(name), {k: validate(dict(p, server=server)) for k, p in entries.items()})


def processes():
    paths = set()
    for entry in Path("/proc").glob("[0-9]*/exe"):
        try:
            if entry.parent.stat().st_uid == os.getuid():
                path = os.readlink(entry)
                if policy.usable(path):
                    paths.add(path)
        except OSError:
            continue
    return sorted(paths, key=lambda s: (Path(s).name.casefold(), s))


def control(action):
    info = client.status()
    mode = next((k for k in client.UNITS if info[k] in client.LIVE), None)
    require(mode, "No running session. Check Inspector before releasing any remaining guard.")
    if mode == "tun":
        client.tunnel(action)
    else:
        sig = "SIGUSR1" if action == "pause" else "SIGUSR2"
        require(client.ctl(mode, "kill", "--kill-who=main", "-s", sig).returncode == 0,
                "Could not signal the proxy.")


def apply():
    s = client.status()
    require(s.get("profile"), "The current login does not own this session.")
    mode, name, protocol = s["mode"], s["profile"], s["protocol"]
    prefs = client.settings()
    policy.check_mode(prefs, mode, files=True)
    require(protocol in client.read(name), "The selected protocol is missing.")
    client.disconnect(mode)
    return client.connect(name, mode, protocol)


def latency(name, protocol=None):
    entries = client.read(name)
    p = entries[protocol or next(iter(entries))]
    # Hysteria 2 is UDP. Measure its companion TCP endpoint when available.
    tcp = p if p["protocol"] == "reality" else entries.get("reality", p)
    started = time.monotonic()
    try:
        with socket.create_connection((tcp["server"], tcp["port"]), timeout=2):
            return max(1, round((time.monotonic() - started) * 1000))
    except OSError:
        return None


def log_path():
    return client.private(client.session_path().parent) / "inspector.json"


def logs(clear=False, event=None, info=None):
    path = log_path()
    history = json.loads(path.read_bytes()) if path.exists() else {"after": 0, "extra": []}
    if clear:
        client.save(path, {"after": int(time.time()), "extra": []})
        return []
    if event:
        history["extra"] = (history["extra"] + [dict(time=int(time.time()), cause=event,
                                                   phase="Diagnose")])[-100:]
        client.save(path, history)
    events = (info if info is not None else client.status()).get("events", []) + history["extra"]
    return sorted((x for x in events if x["time"] > history["after"]), key=lambda y: y["time"])


def diagnose():
    # Consent is attached to this command alone. Never disable the TUN guard.
    logs(event="Explicit user request for physical path and captive portal check")
    route = subprocess.check_output(["/usr/sbin/ip", "-j", "route", "show", "default",
                                     "table", "main"], text=True)
    devices = [r["dev"] for r in json.loads(route) if r.get("dev") and r["dev"] != "pvntun0"
               and "linkdown" not in r.get("flags", [])]
    info = client.status()
    if not devices:
        result = "No default IPv4 uplink"
    elif info["guard"] in client.LIVE:
        result = "Physical HTTP test blocked by active protection. Uplink present."
    else:
        r = subprocess.run(["/usr/bin/curl", "-q", "--interface", "if!" + devices[0], "--noproxy", "*",
                            "--silent", "--max-time", "5", "--output", "/dev/null", "-w", "%{http_code}",
                            "http://1.1.1.1/cdn-cgi/trace"], capture_output=True, text=True)
        result = ("Physical HTTP unavailable or interface binding denied" if r.returncode else
                  "Physical HTTP returned " + r.stdout + (" · check captive portal" if r.stdout != "200" else ""))
    logs(event=result)
    return result


def proxy_lease(restore=False, ports=None):
    """Own only keys we changed. Respect changes made by the user or another proxy."""
    path = client.session_path().parent / "gnome.json"
    if restore and not path.exists():
        return
    from gi.repository import Gio
    if restore:
        saved = json.loads(path.read_bytes())
        ports = saved["ports"]
    HTTP, SOCKS = ports["http"], ports["socks"]
    values = {"": {"mode": "manual", "use-same-proxy": False},
              ".http": {"host": "127.0.0.1", "port": HTTP},
              ".https": {"host": "127.0.0.1", "port": HTTP},
              ".socks": {"host": "127.0.0.1", "port": SOCKS}}
    source = Gio.SettingsSchemaSource.get_default()
    require(source and all(source.lookup("org.gnome.system.proxy"+suffix, True) for suffix in values),
            "GNOME proxy settings are unavailable.")
    groups = {suffix: Gio.Settings.new("org.gnome.system.proxy" + suffix) for suffix in values}
    if restore:
        prior = saved["prior"]
    else:
        require(not path.exists() and groups[""]["mode"] == "none",
                "An existing desktop proxy is already configured.")
        prior = {k: {v: groups[k][v] for v in fields} for k, fields in values.items()}
        client.save(path, dict(prior=prior, ports=ports))
    for suffix in (list(values) if restore else reversed(values)):
        for key, target in values[suffix].items():
            group = groups[suffix]
            if not restore or group[key] == target:
                group[key] = prior[suffix][key] if restore else target
                require(group[key] == (prior[suffix][key] if restore else target), "GNOME proxy is locked.")
    Gio.Settings.sync()
    if restore:
        path.unlink()


def commands(c):
    for cmd in ("pause", "retry", "cancel", "apps", "inspector"):
        c.add_parser(cmd)
    c.add_parser("apply", help="Disconnect and apply pending changes").add_argument(
        "--release-locks", action="store_true", required=True)
    c.add_parser("latency").add_argument("name")
    c.add_parser("diagnose", help="Direct HTTP request to 1.1.1.1").add_argument(
        "--allow-direct", action="store_true", required=True)
    log = c.add_parser("logs")
    choice = log.add_mutually_exclusive_group()
    choice.add_argument("--export")
    choice.add_argument("--clear", action="store_true")
    edit = c.add_parser("edit")
    edit.add_argument("name")
    edit.add_argument("protocol", choices=("hysteria2", "reality"))
    edit.add_argument("server")
    edit.add_argument("port", type=int)
    edit.add_argument("sni")
    edit.add_argument("--fingerprint", choices=("chrome", "firefox", "safari", "edge"))
    ports = c.add_parser("ports")
    for key in policy.PORTS:
        ports.add_argument(key, type=int)
    preset = c.add_parser("preset")
    preset.add_argument("name", choices=policy.PRESETS)
    preset.add_argument("value", choices=("on", "off"))
    for key in ("app", "site"):
        sub = c.add_parser(key).add_subparsers(dest="op", required=True)
        sub.add_parser("list")
        sub.add_parser("default").add_argument("value", choices=policy.MODES)
        sub.add_parser("remove").add_argument("index", type=int)
        for verb in ("add", "edit"):
            p = sub.add_parser(verb)
            if verb == "edit":
                p.add_argument("index", type=int)
            if key == "site":
                p.add_argument("kind", choices=("IP", "Domain"))
                p.add_argument("--name", default="")
            else:
                p.add_argument("--helpers", action="store_true")
            p.add_argument("target")
            p.add_argument("route", choices=policy.APP_ACTIONS if key == "app" else policy.ACTIONS)
        if key == "site":
            for verb in ("import", "export"):
                sub.add_parser(verb).add_argument("file")


def execute(a):
    k = a.action
    if k in ("pause", "retry", "cancel"):
        control("retry" if k == "retry" else "pause")
    elif k == "apply":
        print(apply())
    elif k == "apps":
        print("\n".join(processes()))
    elif k == "latency":
        print(latency(a.name) or "unavailable", "ms TCP")
    elif k == "diagnose":
        print(diagnose())
    elif k == "inspector":
        print(json.dumps(client.status(), indent=2))
    elif k == "logs":
        data = logs(clear=a.clear)
        if a.export:
            save_export(a.export, data)
        else:
            print(json.dumps(data, indent=2))
    elif k == "edit":
        edit_profile(a.name, a.protocol, a.server, a.port, a.sni, a.fingerprint)
    elif k == "ports":
        change(k, value={key: getattr(a, key) for key in policy.PORTS})
    elif k == "preset":
        change(a.name, value=a.value == "on")
    elif a.op == "list":
        section = client.settings()[k]
        print(section["mode"])
        for i, rule in enumerate(section["rules"], 1):
            issue = k == "app" and not policy.usable(rule["target"])
            print(i, "!" if issue else " ", json.dumps(rule, ensure_ascii=False))
    elif a.op == "export":
        export_sites(a.file)
    elif a.op == "import":
        change(k, site_file=a.file)
    elif a.op == "default":
        change(k, mode=a.value)
    elif a.op == "remove":
        change(k, index=a.index)
    else:
        item = (dict(helpers=a.helpers) if k == "app" else dict(kind=a.kind, name=a.name))
        change(k, index=getattr(a, "index", None), rule=dict(item, target=a.target, action=a.route))
