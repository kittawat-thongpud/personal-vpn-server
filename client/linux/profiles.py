"""Import only Peregrine credentials. Never run an imported core configuration."""
import base64
import ipaddress
import json
import re
import uuid
from urllib.parse import parse_qsl, unquote, urlsplit

REALITY = "reality"
HY2 = "hysteria2"
PROTOCOLS = {REALITY: "REALITY", HY2: "Hysteria 2"}
MAX_PROFILE = 65536
INTERFACE = "pvntun0"
HTTP, SOCKS = 17890, 17891


class Problem(Exception):
    pass


def require(ok, message="Invalid profile. Import a Peregrine device export."):
    if not ok:
        raise Problem(message)


def text(value, limit=1024, optional=False):
    require(isinstance(value, str) and len(value) <= limit and (optional or value.strip()))
    require(not any(ord(ch) < 32 or ord(ch) == 127 for ch in value))
    return value


def validate(p):
    """Construct a fresh, flat schema at both sides of the privilege boundary."""
    require(isinstance(p, dict))
    protocol = p.get("protocol")
    require(protocol in (REALITY, HY2))
    ip = text(p.get("server"), 45)
    try:
        host = ipaddress.ip_address(ip)
        require(not (host.is_unspecified or host.is_multicast or "%" in ip))
    except ValueError:
        raise Problem("A numeric server IP is required.") from None
    port = p.get("port")
    require(type(port) is int and 1 <= port <= 65535, "Invalid server port.")
    sni = text(p.get("sni"), 253)
    require(re.fullmatch(r"[A-Za-z0-9.:-]+", sni), "Invalid TLS server name.")
    result = dict(protocol=protocol, server=str(host), port=port, sni=sni)
    if protocol == REALITY:
        key = text(p.get("key"), 44)
        require(re.fullmatch(r"[A-Za-z0-9_-]{43}=?", key), "Invalid REALITY public key.")
        sid = text(p.get("sid", ""), 16, True)
        require(re.fullmatch(r"(?:[a-fA-F0-9]{2}){0,8}", sid), "Invalid short ID.")
        try:
            user = str(uuid.UUID(text(p.get("uuid"), 36)))
        except ValueError:
            raise Problem("Invalid REALITY user ID.") from None
        fingerprint = p.get("fingerprint", "chrome")
        require(fingerprint in ("chrome", "firefox", "safari", "edge"), "Unsupported TLS fingerprint.")
        result.update(key=key.rstrip("="), sid=sid, uuid=user, fingerprint=fingerprint)
    else:
        pin = text(p.get("pin", ""), 95, True)
        require(not pin or re.fullmatch(r"(?i)(?:[a-f0-9]{64}|(?:[a-f0-9]{2}:){31}[a-f0-9]{2})", pin),
                "Invalid SHA-256 certificate pin.")
        require(p.get("insecure", False) is False or (p.get("insecure") is True and pin),
                "Unverified TLS is not allowed. A certificate pin is required.")
        result.update(auth=text(p.get("auth")), pin=pin.replace(":", "").lower(),
                      obfs=text(p.get("obfs", ""), 1024, True))
    return result


def _link(link):
    uri = urlsplit(link)
    fields = parse_qsl(uri.query, keep_blank_values=True, strict_parsing=True, max_num_fields=32)
    q = dict(fields)
    require(len(fields) == len(q) and "@" in uri.netloc)
    user = unquote(uri.netloc.rsplit("@", 1)[0], errors="strict")
    common = dict(server=uri.hostname, port=uri.port if uri.port is not None else 443,
                  sni=q.get("sni", uri.hostname))
    if uri.scheme == "vless":
        require(q.get("security") == "reality" and q.get("flow", "xtls-rprx-vision") == "xtls-rprx-vision")
        require(q.get("type", "tcp") in ("tcp", "raw"))
        return validate(dict(**common, protocol=REALITY, uuid=user, key=q["pbk"], sid=q.get("sid", ""),
                             fingerprint=q.get("fp", "chrome")))
    require(uri.scheme in ("hysteria2", "hy2") and q.get("insecure", "0") in ("0", "1"))
    require(q.get("obfs", "") in ("", "salamander"))
    if q.get("obfs"):
        text(q.get("obfs-password"))
    return validate(dict(**common, protocol=HY2, auth=user, insecure=q.get("insecure") == "1",
                         pin=q.get("pinSHA256", ""), obfs=q.get("obfs-password", "")))


def _export(obj):
    if "outbounds" in obj:
        v = obj["outbounds"][0]
        stream = v["streamSettings"]
        require(v["protocol"] == "vless" and stream["security"] == "reality")
        require(stream["network"] in ("raw", "tcp"))
        remote = v["settings"]["vnext"][0]
        user, tls = remote["users"][0], stream["realitySettings"]
        require(user["flow"] == "xtls-rprx-vision")
        return validate(dict(protocol=REALITY, server=remote["address"], port=remote["port"],
                             sni=tls["serverName"], key=tls.get("password") or tls.get("publicKey"),
                             sid=tls.get("shortId", ""), uuid=user["id"], fingerprint=tls.get("fingerprint", "chrome")))
    authority = urlsplit("//" + obj["server"])
    require(not (authority.username or authority.path or authority.query or authority.fragment))
    tls, obfs = obj["tls"], obj.get("obfs", {})
    require(not obfs or obfs["type"] == "salamander")
    return validate(dict(protocol=HY2, server=authority.hostname, port=authority.port,
                         auth=obj["auth"], sni=tls["sni"], insecure=tls.get("insecure", False),
                         pin=tls.get("pinSHA256", ""),
                         obfs=text(obfs["salamander"]["password"]) if obfs else ""))


def parse(data):
    require(0 < len(data) <= MAX_PROFILE, "Profile file is empty or too large.")
    try:
        raw = data.decode("utf-8-sig").strip()
        profiles = ([_export(json.loads(raw))] if raw.startswith("{") else
                    [_link(line.strip()) for line in raw.splitlines() if line.strip()])
        require(profiles and len(profiles) == len({x["protocol"] for x in profiles})
                and len({x["server"] for x in profiles}) == 1,
                "Import one server at a time with one link per protocol.")
        return {p["protocol"]: p for p in profiles}
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, RecursionError):
        raise Problem("Invalid export. Use links.txt, xray.json or hysteria.json.") from None


def render(profile, mode, settings=None):
    from policy import compile_policy
    p = validate(profile)
    require(mode in ("proxy", "tun"))
    tls = {"enabled": True, "server_name": p["sni"]}
    out = dict(tag="tunnel", server=p["server"], server_port=p["port"], tls=tls)
    if p["protocol"] == REALITY:
        out.update(type="vless", uuid=p["uuid"], flow="xtls-rprx-vision")
        tls.update(utls=dict(enabled=True, fingerprint=p["fingerprint"]),
                   reality=dict(enabled=True, public_key=p["key"], short_id=p["sid"]))
    else:
        out.update(type="hysteria2", password=p["auth"])
        if p["pin"]:
            tls["certificate_sha256"] = [base64.b64encode(bytes.fromhex(p["pin"])).decode()]
        if p["obfs"]:
            out["obfs"] = dict(type="salamander", password=p["obfs"])
    config = dict(log={"disabled": True}, outbounds=[out], route={"final": "tunnel"})
    if mode == "proxy":
        config["inbounds"] = [dict(type=kind, listen="127.0.0.1", listen_port=port, tag=kind)
                              for kind, port in (("http", HTTP), ("socks", SOCKS))]
    else:
        # The unit owns its routing table and DNS capture. No global resolver edits.
        config["inbounds"] = [dict(type="tun", interface_name=INTERFACE, mtu=1400,
                                   address=["172.29.255.1/30", "fd6a:706e:1::1/126"],
                                   stack="gvisor", auto_route=False, dns_mode="disabled")]
        config["dns"] = dict(servers=[dict(type="https", tag="remote", server="1.1.1.1",
                                            path="/dns-query", detour="tunnel",
                                            tls=dict(enabled=True, server_name="cloudflare-dns.com"))],
                             final="remote")
        config["route"]["rules"] = [dict(port=53, action="hijack-dns")]
    return compile_policy(config, settings if settings is not None else {}, mode)
