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
        for file, key in [("contracts","states"),("runtime_registry","mtu"),("runtime_registry","wfp_provider_guid"),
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
    for block in re.findall(r"\x60{3}bash\n(.*?)\x60{3}",text,re.S):
        subprocess.run(["bash","-n"],input=block,text=True,check=True)


if __name__=="__main__":
    {"specs":specs, "contrast":contrast,"docs":docs}[sys.argv[1]]()
