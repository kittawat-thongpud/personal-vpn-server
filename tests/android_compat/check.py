"""Positive controls must work. Separately record conditional 421s, cache and portal results."""
import csv
import ipaddress
import json
from collections import defaultdict
from pathlib import Path
import sys

version, suite, root = sys.argv[1:]
root = Path(root)
legacy = version == "0.9.8"
assert version in ("0.9.8","1.0.3")
cases = {
    "regional": ["v6-off","default-parent","default-mini","siteonly","siteonlyguarded","fallback",
                 "fallbackguarded","site-start","site-ordinary","site-guard","site-restored","v6-policy",
                 "v6-guard","v6-exclude","exclude-guard","shared-parent","shared-mini","conflict-mini","released"]
                + ([] if legacy else ["site-locked"]),
    "mobility": ["wifi","both","cell-event","cell","bothback","wifi-event","back","back-guard"],
    "portal": ["portal-off","portal-bypass","portal-guard","portal-event","granted","granted-guard"]
}[suite]
events = defaultdict(list)
for line in (root/"receipts.jsonl").read_text().splitlines():
    r = json.loads(line)
    events[r["kind"],r["key"]].append(r)
rows = [json.loads(line) for line in (root/"device.jsonl").read_text().splitlines() if line.startswith("{")]
errors, report = [], []


def sides(kind,key):
    return {item["side"] for item in events[kind,key]}


def require(condition,note):
    if not condition:
        errors.append(key+" "+note)


for side in ("physical","tunnel"):
    for kind in ("https","udp"):
        assert sides(kind,"check-"+side)=={side}, "Uncalibrated runner"

for proto in ("hy","re"):
    subset={r["id"]:r for r in rows if r["protocol"]==proto}
    for case in cases:
        key = proto+"-"+case
        if key not in subset:
            errors.append("missing "+key)
            continue
        item = subset[key]
        require(item["version"]==version,"version")
        net=item["snapshot"]
        record=dict(id=key,state=item["status"],mode=item["mode"],wifi=net["wlan"],cell=net["mobile"],
                    validated=net["validated"],portal=net["portal"],network=item["reported"])
        report.append(record)
        if case.endswith("-event"):
            record.update(elapsed=item["elapsed"],resumed=item.get("resumed",""))
            continue
        require(item["stable"],"changed network during probe")
        require(item["process"]==item["package"]+(":mini" if case.endswith("mini") else ""),"process mismatch")
        record.update(captured=item["captured"],uid=item["uid"],packages=item["members"],process=item["process"])
        if case.startswith("portal-"):
            require(net["portal"] and not net["validated"],"no real portal")
            record.update(login=item["login"])
            if case=="portal-off":
                require("200" in item["login"] and not item["captured"],"portal precondition")
            else:
                require(item["captured"],"portal capture")
                if case=="portal-guard":
                    require("200" not in item["login"],"portal guard escaped")
            continue
        off=case in ("v6-off","released")
        guard=case.endswith("-guard") or case=="conflict-mini"
        direct="tunnel" if guard else "physical"
        excluded=not legacy and case=="v6-exclude"
        require(item["captured"] == (not off and not excluded),"capture mismatch")
        require(item["status"]==("Disconnected" if off else "Connected"),"session state")
        if case.startswith("shared-") or case=="conflict-mini":
            require(item["members"]==2,"shared UID setup")
        if suite=="mobility":
            if case in ("both","bothback"):
                require(net["wlan"]!="null" and net["mobile"]!="null","two radios required")
            if case=="wifi":
                require(not net["validated"] and not net["portal"] and net["mobile"]=="null","unvalidated Wi-Fi")
            if case in ("cell","back"):
                require(("transport=cellular;" if case=="cell" else "transport=wifi;") in item["reported"],"handover path")
        if suite=="portal":
            require(not net["portal"],"sign-in not cleared")
        dns="physical" if off or excluded or (not legacy and case in ("siteonly","fallback","site-start","site-restored")) else "tunnel"
        address={"physical":"198.18.0.2","tunnel":"198.18.0.1"}[dns]
        if case=="cell":address="198.18.0.4"
        require(item["a"]==address and sides("A",key)=={dns},"A "+item["a"])
        dual=case.startswith("v6-") or case.startswith("shared-") or case in ("released","conflict-mini","exclude-guard")
        if dual:
            try:
                good=ipaddress.ip_address(item["aaaa"])==ipaddress.ip_address("2001:db8:ab::"+("1" if dns=="tunnel" else "2"))
            except ValueError:
                good=False
            require(good and sides("AAAA",key)=={dns},"AAAA "+item["aaaa"])
        else:
            require(item["aaaa"].startswith("empty-") and not sides("AAAA",key),"unexpected AAAA")
        require(sides("udp",key)=={direct} and item["udp"]==direct+"-"+key,"UDP "+item["udp"])
        record.update(dns="+".join(sides("A",key)),a=item["a"],aaaa=item["aaaa"],udp=item["udp"],
                      ip=item["ip"],named=item["named"],regional=item["regional"])
        for suffix,field,edge in [("ip","ip","tunnel"),("n","named",dns),("s","regional",dns)]:
            nonce=key+"-"+suffix
            denied=field=="regional" and direct!=edge
            kind="restricted" if field=="regional" else "edge"
            expected=f"{421 if denied else 200},{direct},{edge},{nonce}"
            require(item[field]==expected and sides(kind,nonce)=={direct},field+" "+item[field])
            if field!="ip":
                require(sides("A",nonce)=={dns} and not sides("AAAA",nonce)-{dns},"system resolver "+nonce)
        if case.startswith("v6-"):
            nonce=key+"-six"
            record.update(https6=item["v6"],udp6=item["udp6"])
            require(item["v6"]==f"200,{direct},tunnel,{nonce}" and sides("edge",nonce)=={direct},"HTTPS6 "+item["v6"])
            require(item["udp6"]==direct+"-"+nonce and sides("udp",nonce)=={direct},"UDP6 "+item["udp6"])
        if "warm" in item:
            nonce=key+"-w"
            require(item["warm"] in {"198.18.0."+str(i) for i in range(1,5)},"bad warm answer")
            require(sides("edge",nonce)=={direct} and item["cached"].startswith("200,"+direct+","),"warm transport")
            record.update(warm=item["warm"],stale=item["warm"]!=item["a"],cached=item["cached"],handle=item["handle"])
    if suite=="regional":
        for prefix in ["default","shared"]:
            key=proto+"-"+prefix
            if key+"-parent" in subset and key+"-mini" in subset:
                require(subset[key+"-parent"]["uid"]==subset[key+"-mini"]["uid"],"child UID")
if len(rows)!=len(cases)*2: errors.append("wrong sample count")
if report:
    with (root/"compat.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in report for k in r)))
        writer.writeheader()
        writer.writerows(report)
(root/"errors.json").write_text(json.dumps(errors,indent=2))
print(version,suite,len(report),"observations",len(errors),"errors")
if errors:
    print(*errors[:28],sep="\n")
    raise SystemExit(1)
