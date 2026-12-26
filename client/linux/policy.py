"""Peregrine routing policy. Only validated primitives cross into sing-box."""
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import re

from profiles import Problem, require, text

ACTIONS = ("Tunnel", "Bypass", "Block")
APP_ACTIONS = ACTIONS + ("TunnelOnly",)
MODES = ("Disabled",) + ACTIONS
PRESETS = ("lan", "mesh", "dns_shield", "kill_switch", "auto_recover", "system_proxy", "light",
           "ipv6_dns", "chain_reality")
PORTS = {"http": 17890, "socks": 17891, "upstream": 7688}
MAX_SITE = 512 * 1024
FORMAT = "personal-vpn.site-tunnel"
DIRECT, TRANSPORT = 17892, 17893
LAN = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"]
MESH = ["100.64.0.0/10", "fd7a:115c:a1e0::/48"]
SHIELD = ["doubleclick.net", "googlesyndication.com", "google-analytics.com", "app-measurement.com"]


def targets(kind, raw):
    require(kind in ("Domain", "IP"), "Choose Domain or IP.")
    values = []
    for item in text(raw, 65535).split(","):
        value = item.strip().lower()
        try:
            if kind == "IP":
                require("%" not in value, "Use an IP address without a scope.")
                if "*" in value:
                    parts = value.split(".")
                    n = parts.index("*")
                    require(len(parts) == 4 and n > 0 and parts[n:] == ["*"] * (4 - n),
                            "Use trailing wildcards, for example 192.168.1.*")
                    value = ".".join(parts[:n] + ["0"] * (4 - n)) + "/" + str(8 * n)
                value = str(ipaddress.ip_network(value, strict=True))
            else:
                value = value.removeprefix("*.").rstrip(".").encode("idna").decode()
                require(0 < len(value) <= 253 and not value.replace(".", "").isdigit()
                        and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s)
                                for s in value.split(".")), "Use domain names without a URL or path.")
        except (ValueError, UnicodeError):
            raise Problem("Invalid address, network or domain.") from None
        values.append(value)
    return values


def validate(raw):
    require(isinstance(raw, dict) and set(raw) <= set(PRESETS) | {"app", "site", "ports"}, "Invalid settings.")
    result = {}
    ports = raw.get("ports", {})
    require(isinstance(ports, dict) and ports.keys() <= PORTS.keys())
    result["ports"] = PORTS | ports
    require(all(type(v) is int and 1024 <= v <= 65535 for v in result["ports"].values())
            and len(set(result["ports"].values())) == 3, "Use three distinct ports from 1024 to 65535.")
    for key in PRESETS:
        value = raw.get(key, key == "auto_recover")
        require(type(value) is bool)
        result[key] = value
    for key in ("app", "site"):
        part = raw.get(key, {})
        require(isinstance(part, dict) and set(part) <= {"mode", "rules"})
        mode, rules = part.get("mode", "Disabled"), part.get("rules", [])
        require(mode in MODES and isinstance(rules, list) and len(rules) <= 500,
                "Invalid default or too many rules.")
        section = result[key] = dict(mode=mode, rules=[])
        seen = set()
        for r in rules:
            require(isinstance(r, dict))
            action = r.get("action")
            require(action in (APP_ACTIONS if key == "app" else ACTIONS), "Invalid action.")
            if key == "app":
                path = text(r.get("target"), 4096)
                helpers = r.get("helpers", False)
                require(path.startswith("/") and not path.startswith("//") and ".." not in path.split("/")
                        and str(PurePosixPath(path)) == path and path != "/" and type(helpers) is bool,
                        "Choose an absolute executable path.")
                if helpers:
                    parent = PurePosixPath(path).parent
                    require(len(parent.parts) >= 3 and str(parent) not in
                            ("/usr/bin", "/usr/sbin", "/usr/local/bin", "/usr/local/sbin", "/usr/lib"),
                            "Include helpers only in a dedicated app directory.")
                item = dict(target=path, action=action, helpers=helpers)
                values = [path]
            else:
                kind = r.get("kind")
                values = targets(kind, r.get("target"))
                item = dict(name=text(r.get("name", ""), 80, True).strip(), kind=kind,
                            target=r["target"].strip(), action=action)
            for value in values:
                require(value not in seen, "An entry already covers this target.")
                seen.add(value)
            require(len(seen) <= 500, "At most 500 targets per list.")
            section["rules"].append(item)
    for rule in result["app"]["rules"]:
        if rule["helpers"]:
            folder = str(PurePosixPath(rule["target"]).parent) + "/"
            require(all(x["action"] == rule["action"] or not x["target"].startswith(folder)
                        for x in result["app"]["rules"]), "Overlapping helper actions conflict.")
    require(len(json.dumps(result["site"], ensure_ascii=False).encode()) <= MAX_SITE - 128,
            "Site list exceeds the export limit.")
    return result


def read_sites(data):
    require(len(data) <= MAX_SITE, "Site file exceeds 512 KiB.")
    try:
        raw = json.loads(data.decode("utf-8-sig"))
        require(isinstance(raw, dict) and raw.get("format") == FORMAT and type(raw.get("version")) is int
                and raw["version"] == 1 and "mode" in raw and "rules" in raw, "Expected Site Tunnel v1.")
        return validate({"site": dict(mode=raw["mode"], rules=raw["rules"])})["site"]
    except (ValueError, RecursionError):
        raise Problem("Invalid site file.") from None


def active(settings, key):
    return settings[key]["rules"] if settings[key]["mode"] != "Disabled" else []


def locks(settings):
    return sum(r["action"] == "TunnelOnly" for r in active(settings, "app"))


def usable(path):
    return Path(path).is_file() and os.access(path, os.X_OK) and os.path.realpath(path) == path


def check_mode(settings, mode, files=False):
    if mode == "proxy":
        require(not locks(settings) and not settings["kill_switch"],
                "Tunnel Only and Kill Switch require TUN for DNS and leak protection.")
    elif settings["chain_reality"]:
        raise Problem("Disable upstream proxy chaining before using TUN.")
    elif files:
        for r in active(settings, "app"):
            if r["action"] == "TunnelOnly" or r["helpers"]:
                require(usable(r["target"]), "Repair the missing executable or helper folder in App Tunnel.")


def decision(action, **match):
    if action == "Block":
        return dict(**match, action="reject")
    return dict(**match, action="route", outbound="direct" if action == "Bypass" else "tunnel")


def compile_policy(config, settings, mode):
    s = validate(settings)
    check_mode(s, mode)
    tun = mode == "tun"
    apps = active(s, "app") if tun else []
    sites = []
    for group in active(s, "site"):
        for target in targets(group["kind"], group["target"]):
            score = len(target) if group["kind"] == "Domain" else ipaddress.ip_network(target).prefixlen
            sites.append(dict(group, target=target, score=score))
    sites.sort(key=lambda r: -r["score"])
    route = config["route"]
    rules = route.setdefault("rules", [])
    if tun:
        config["outbounds"][0]["routing_mark"] = TRANSPORT
        config["dns"]["strategy"] = "prefer_ipv4" if s["ipv6_dns"] else "ipv4_only"
    else:
        for inbound in config["inbounds"]:
            inbound["listen_port"] = s["ports"][inbound["type"]]
        if s["chain_reality"] and config["outbounds"][0]["type"] == "vless":
            config["outbounds"][0]["detour"] = "upstream"
            config["outbounds"].append(dict(type="http", tag="upstream", server="127.0.0.1",
                                            server_port=s["ports"]["upstream"]))
    if apps:
        route["find_process"] = True
    if apps or sites or s["dns_shield"]:
        rules.append(dict(action="sniff", timeout="300ms"))
    if s["dns_shield"]:
        rules.append(decision("Block", domain_suffix=SHIELD))
        if tun:
            config["dns"]["rules"] = [dict(domain_suffix=SHIELD, action="reject")]
    if tun and sites:
        config["dns"]["reverse_mapping"] = True
    # All block exceptions precede protected apps, then ordinary apps, then sites.
    for group, block in ((sites, True), (apps, True), (apps, False), (sites, False)):
        if group is sites and not block and apps:
            # A failed /proc lookup must never convert a lock into site/default direct.
            rules.append(decision("Tunnel", invert=True, process_path_regex=["^/"]))
        for r in group:
            if (r["action"] == "Block") != block:
                continue
            if group is apps:
                if r["helpers"]:
                    root = str(PurePosixPath(r["target"]).parent) + "/"
                    match = dict(process_path_regex=["^" + re.escape(root)])
                else:
                    match = dict(process_path=[r["target"]])
            else:
                field = "ip_cidr" if r["kind"] == "IP" else "domain_suffix"
                match = {field: targets(r["kind"], r["target"])}
                if tun and field == "domain_suffix":
                    dns_rule = (dict(action="predefined", rcode="REFUSED") if block else
                                dict(server="remote", action="route"))
                    config["dns"].setdefault("rules", []).append(dict(**match, **dns_rule))
            rules.append(decision(r["action"], **match))
    default = s["app"]["mode"] if tun else "Disabled"
    if default == "Disabled":
        default = s["site"]["mode"]
    if default == "Block":
        rules.append(decision("Block"))
    elif default == "Bypass":
        route["final"] = "direct"
    if route["final"] == "direct" or any(r.get("outbound") == "direct" for r in rules):
        config["outbounds"].append(dict(type="direct", tag="direct", **({"routing_mark": DIRECT} if tun else {})))
    return config
