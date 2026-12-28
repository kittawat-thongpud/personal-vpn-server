"""Pure checks for Phase 1 contracts and admission of future-phase baselines."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"client/release"))
from publish import version_code


def versions(server,client,previous):
    if server != client or version_code(server) <= version_code(previous):
        raise ValueError("Mismatched or non-increasing version")


def specs():
    versions(Path("VERSION").read_text().strip(),Path("client/VERSION").read_text().strip(),"0.9.8")
    for a,b in [("1.0.0","1.0.0-dev.99"), ("0.9.8","0.9.8")]:
        try:
            versions(a,b,"0.9.8")
        except ValueError:
            continue
        raise AssertionError("Version guard failed")
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        (work/"scripts").mkdir()
        shutil.copy("scripts/gen_spec.py",work/"scripts")
        for name in ("runtime_registry","contracts","design_tokens"):
            (work/"spec").mkdir(exist_ok=True)
            shutil.copy("spec/"+name+".json",work/"spec")
        def generate(*args, valid=True):
            r = subprocess.run([sys.executable,"scripts/gen_spec.py",*args],cwd=work,capture_output=True)
            assert (r.returncode == 0) == valid, r.stderr
        def hashes():
            return {p.relative_to(work).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in work.rglob("*") if p.is_file() and p.suffix in (".go",".cs",".kt",".svg",".py")}
        generate()
        first = hashes()
        generate()
        assert first == hashes() and len(first)==6
        print(first)
        (work/"scripts/peregrine_spec.py").write_text("# drift")
        generate("--check",valid=False)
        for file, key in [("contracts","states"),("runtime_registry","mtu"),
                          ("runtime_registry","recovery_interval_ms"),("runtime_registry","recovery_window_ms"),("runtime_registry","wfp_provider_guid"),
                          ("runtime_registry","wfp_sublayer_guid"),("runtime_registry","wfp_filter_namespace_guid"),
                          ("runtime_registry","service_restart_ms"),("design_tokens","layout")]:
            p=work/"spec"/(file+".json")
            old=p.read_text()
            obj=json.loads(old)
            if key=="states":
                obj[key].append(obj[key][0])
            else:
                del obj[key]
            p.write_text(json.dumps(obj))
            generate(valid=False)
            p.write_text(old)
        generate()
        rogue=work/"client/windows/app/PolicyIR.cs"
        rogue.write_text("const int RETRY_CAP" + " = 7;")
        generate("--check",valid=False)


def contrast():
    tokens=json.loads(Path("spec/design_tokens.json").read_text())
    def y(color):
        values=[c/255 for c in bytes.fromhex(color[1:])]
        return sum(w*(c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4)
                   for w,c in zip((.2126,.7152,.0722),values))
    for theme in ("night_plumage","alabaster_breast"):
        t=tokens[theme]
        for fg in ("primary","secondary"):
            for bg in ("canvas","card"):
                low,high=sorted([y(t[fg]),y(t[bg])])
                ratio=(high+.05)/(low+.05)
                print(theme,fg,bg,ratio)
                assert ratio >= tokens["type"]["minimum_contrast_x10"]/10
    assert ElementTree.parse("spec/generated/peregrine.svg").getroot()[0].get("d")==tokens["emblem"]["path"]


def docs():
    text = Path("docs/reforge/SERVER_UPGRADE_v1.md").read_text(encoding="utf8")
    assert all(k in text for k in ["doctor","revoke-device","--apply","install -m 640","hy2-acme",
                                    "check-deployment","Roll back","docker load","digest","0.1.1"])
    assert "Gate 1" in Path("docs/reforge/PHASE_LEDGER.md").read_text(encoding="utf8")
    registry = json.loads(Path("spec/runtime_registry.json").read_text())
    release = Path("VERSION").read_text().strip().split("-")[0]
    checks = {
        "README.md": ["TCP {server_port}", "UDP {server_port}", "DDNS", "Inspector"],
        "DEPLOY.md": ["TCP {acme_port}", "GID {xray_id}", "GID {hysteria_id}", "check-deployment",
                      "--registry", "--apply", "links.txt", "xray.json", "hysteria.json"],
        "client/windows/README.md": ["PersonalVpnService", "asInvoker", "19041", "MTU {mtu}",
            "HTTP {proxy_http_port}", "SOCKS {proxy_socks_port}", "TunnelOnly", "WinINet", "x86", "x64", "Disconnect & exit"],
        "client/android/README.md": ["arm64-v8a", "x86_64", "API 29", "0.9.8", "MTU {android_mtu}", "Import files"],
        "ROUTING.md": ["Block", "TunnelOnly", "policy_direct", "os_excluded", "bypass_mode"],
        "client/android/ROUTING.md": ["UID", "addDisallowedApplication", "DNS Shield", "bypass_mode"],
        "RECOVERY.md": [str(registry["recovery_interval_ms"]//1000)+" seconds",
                        str(registry["recovery_window_ms"]//60000)+" minutes", "{log_max_entries}", "{log_max_bytes}",
                        str(registry["policy_direct_recovery_ms"]//1000)+" s", "Diagnose"],
        "client/android/RECOVERY.md": ["Paused", "Cancel", "Diagnose", "Disconnect", "Force-stop"],
    }
    cli = Path("vpnctl.py").read_text(encoding="utf8")
    for name, fields in checks.items():
        path = Path(name)
        body = path.read_text(encoding="utf8")
        expected = [s.format_map(registry) for s in fields]
        for value in [*expected, "Peregrine "+release]:
            assert value in body, (name, value)
        links = re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", body)
        for link in links:
            target = (path.parent / link).resolve()
            assert target.is_relative_to(ROOT) and target.is_file(), (name, link)
        if name == "DEPLOY.md":
            commands = "\n".join(line for line in body.replace("\\\n", " ").splitlines() if "vpnctl.py " in line)
            for token in re.findall(r"vpnctl\.py ([a-z-]+)", body)+re.findall(r"(?<!\w)--[a-z0-9-]+", commands):
                assert f'"{token}"' in cli, (name, token)
        print("P4-13", name, "links", len(links), "checked", ", ".join(expected))
        text += "\n"+body
    for block in re.findall(r"\x60{3}bash\n(.*?)\x60{3}",text,re.S):
        subprocess.run(["bash","-n"],input=block,text=True,check=True)


if __name__=="__main__":
    {"specs":specs, "contrast":contrast,"docs":docs}[sys.argv[1]]()
