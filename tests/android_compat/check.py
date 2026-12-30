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
candidate = version in ("phase3","1.0.4","1.0.5-rc.1","1.0.5","1.0.6","1.0.7","1.0.7-rc.1","1.0.7-rc.2")
assert version in ("0.9.8","1.0.3","phase3","1.0.4","1.0.5-rc.1","1.0.5","1.0.6","1.0.7","1.0.7-rc.1","1.0.7-rc.2")
cases = {
    "handover": ["start","pending","pending-guard","returned","returned-guard"]
                + (["rejected","rejected-guard","returned-retry","returned-retry-guard"] if version=="1.0.7-rc.2" else []),
    "regional": ["v6-off","default-parent","default-mini","siteonly","siteonlyguarded","fallback",
                 "fallbackguarded","site-start","site-ordinary","site-guard","site-restored","v6-policy",
                 "v6-guard","v6-exclude","exclude-guard","shared-parent","shared-mini","conflict-mini","released"]
                + ([] if legacy else ["site-locked"]),
    "mobility": ["wifi","both","cell-event","cell","bothback","settled","wifi-event","back","back-guard"],
    "iplogin": [state+"-"+label for state in ("unvalidated","portal")
                for label in ("off","normal","site","lockedsite","guard","block","unmatched","app","released")],
    "dual": [mode+"-"+condition for mode in ("numeric","default")
             for condition in ("cell","both","guard","wifi")],
    "renewal": ["pair-cell","pair-both"] + [signal+"-"+case for signal in ("portal","offline") for case in ("login","guard","event")] + ["retry-login"]
               + (["late-login","late-guard"] if version in ("1.0.6","1.0.7","1.0.7-rc.1","1.0.7-rc.2") else []),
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
            if candidate and (case=="portal-event" or suite=="renewal"):
                require(item["resumed"] and item["sameLink"],"no automatic recovery on original link")
            continue
        if candidate and item["status"]=="Connected":
            require(bool(item["routes"]) and item["underlay"] not in ("","—"),"Inspector missing active routes")
            record.update(link=item["underlay"],lastBinding=item["bound"],modes="|".join(item["routes"]))
            if case in ("v6-exclude","v6-policy","site-locked"):
                expected="os_excluded" if case=="v6-exclude" else "policy_direct"
                require(any(r.startswith(expected+" ") for r in item["routes"]),"Inspector wrong bypass mode")
            if case=="conflict-mini":
                require(item["routes"][0].startswith("TunnelOnly (shared UID) "),"shared UID winner not reported")
        if candidate and item["status"]=="Disconnected":
            require(not item["routes"] and item["bound"]=="—","stale Inspector after release")
        require(item["stable"],"changed network during probe")
        mini=case.endswith("mini") or case=="v6-exclude"
        require(item["process"]==item["package"]+(":mini" if mini else ""),"process mismatch")
        record.update(captured=item["captured"],uid=item["uid"],packages=item["members"],process=item["process"])
        if suite=="handover":
            initial=subset[proto+"-start"]
            returning=case.startswith("returned")
            guard=case.endswith("-guard")
            require(item["captured"] and item["status"]=="Connected" and item["handle"]==initial["handle"],
                    "lost TUN or changed its network handle")
            require(net["mobile"]==initial["snapshot"]["mobile"]!="null","mobile changed or went away")
            require(item["linkDns"]==item["underlay"],"link DNS metadata")
            if case!="start":
                validated=returning or case.startswith("rejected")
                stage="validated" if validated else "portal"
                require(net["wlan"]==subset[proto+"-pending"]["snapshot"]["wlan"]!="null","Wi-Fi changed")
                require(net["validated"]==validated and net["portal"]!=validated,"OS Wi-Fi state")
                require(item["wifiState"]==stage and "wifi_state="+stage in item["safeRadio"],"safe radio evidence")
                require(item["bound"]==item["privateLink"]=="wlan0","Wi-Fi login binding")
                if returning:
                    require(item["wifiReady"] and item["underlay"]=="wlan0","no automatic return")
                else:
                    require(item["underlay"]==initial["underlay"]!="wlan0","early migration")
            for kind in ("private","public"):
                actual=sides("login",key+"-"+kind)
                status=item[kind+"Ip"]
                if guard:
                    require(actual=={"tunnel"} and "403" in status,"TunnelOnly leak "+kind)
                elif case=="start":
                    require(not actual and "200" not in status,"mobile negative control")
                else:
                    require(actual=={"physical"} and "200" in status,"missing Bypass "+kind)
            require(sides("A",key)=={"tunnel"} and item["a"]=="198.18.0.1","DNS crossed routes")
            require(sides("edge",key+"-outside")=={"tunnel"} and
                    item["outside"]==f"200,tunnel,tunnel,{key}-outside","HTTPS crossed routes")
            require(sides("udp",key)=={"tunnel"} and item["udp"]=="tunnel-"+key,"UDP crossed routes")
            continue
        if suite=="renewal":
            require(item["captured"] and (net["wlan"]=="null")==(case=="pair-cell") and
                    (net["mobile"]!="null")==case.startswith("pair-"),"capture or radio count")
            if case=="pair-both":
                require(net["portal"] and item["bound"]=="wlan0","missing Wi-Fi portal binding")
                require(item["status"]=="Connected" and item["underlay"]==subset[proto+"-pair-cell"]["underlay"],
                        "replaced working mobile VPN before Wi-Fi sign-in")
            if case.startswith("late-"):
                require(item["status"]=="Reconnecting" and item["handle"]==subset[proto+"-retry-login"]["handle"],
                        "lost recovery or TUN after fifth slot")
            if case.startswith(("portal-","offline-")):
                require(item["status"]==("CaptivePortal" if case.startswith("portal") else "WaitingForInternet"),"wrong wait state")
            for kind in ("private","public"):
                actual=sides("login",key+"-"+kind)
                record[kind]=item[kind+"Ip"]
                if case=="pair-cell":
                    require(not actual and "200" not in record[kind],"failed mobile negative control")
                elif case.endswith("-guard"):
                    require("physical" not in actual and "200" not in record[kind],"guard escaped")
                else:
                    require(actual=={"physical"} and "200" in record[kind],"lost direct "+kind)
            continue
        if suite=="dual":
            scenario,label=case.split("-")
            require(sides("login",proto+"-cal-wifi")=={"physical"} and not sides("login",proto+"-cal-mobile"),
                    "Wi-Fi-only calibration")
            require(item["captured"] and item["status"]=="Connected","capture or state")
            if version in ("1.0.6","1.0.7","1.0.7-rc.1","1.0.7-rc.2") and label in ("both","guard") and not net["validated"]:
                previous=subset[proto+"-"+scenario+"-cell"]
                require(item["underlay"]==previous["underlay"] and item["handle"]==previous["handle"],
                        "unvalidated Wi-Fi replaced the verified mobile transport or TUN")
            require((net["wlan"]!="null")==(label!="cell") and
                    (net["mobile"]!="null")==(label!="wifi"),"radio count")
            require(not net["portal"],"unexpected portal")
            ordinary="tunnel" if label=="guard" or scenario=="numeric" else "physical"
            record["outside"]=item["outside"]
            require(sides("edge",key+"-outside")=={ordinary} and
                    item["outside"]==f"200,{ordinary},tunnel,{key}-outside","ordinary HTTPS "+item["outside"])
            for kind in ("private","public"):
                nonce=key+"-"+kind
                status=item[kind+"Ip"]
                actual=sides("login",nonce)
                record[kind]=status
                record[kind+"Path"]="+".join(actual) or "no receipt"
                if label=="guard":
                    require(actual=={"tunnel"} and "403" in status,"guard "+status)
                elif kind=="public" or label=="wifi" or (candidate and label=="both"):
                    require(actual=={"physical"} and "200" in status,"direct "+status)
                    if candidate and kind=="private":
                        require(item["bound"]==item["privateLink"]=="wlan0","missing Wi-Fi socket binding")
                elif label=="cell":
                    require(not actual and "200" not in status,"negative control "+status)
                else:
                    require((not actual and "200" not in status) or
                            (actual=={"physical"} and "200" in status),"ambiguous transport "+status)
            continue
        if suite=="iplogin":
            state,label=case.split("-")
            off=label in ("off","released")
            blocked=not legacy and state=="portal" and not off
            require(not net["validated"] and net["portal"]==(state=="portal") and
                    net["wlan"]!="null" and net["mobile"]=="null","wrong network")
            require(item["captured"]!=off,"capture")
            require(item["status"]==("Disconnected" if off else "CaptivePortal" if blocked else "Connected"),"state")
            for kind,addr in [("private","10.203.40.5"),("public","198.51.100.6")]:
                nonce=key+"-"+kind
                status=item[kind+"Ip"]
                actual=sides("login",nonce)
                record[kind]=status
                record[kind+"Path"]="+".join(actual) or "no receipt"
                if label=="block" or (blocked and not (candidate and label in ("site","lockedsite","app"))):
                    require(not actual and "200" not in status and "403" not in status,"paused path "+status)
                else:
                    path="tunnel" if label in ("normal","guard","unmatched") else "physical"
                    require(actual=={path} and all(v["ip"]==addr for v in events["login",nonce]) and
                            ("403" if path=="tunnel" else "200") in status,kind+" "+status)
            continue
        if case.startswith("portal-"):
            require(net["portal"] and not net["validated"],"no real portal")
            record.update(login=item["login"])
            if case=="portal-off":
                require("200" in item["login"] and not item["captured"],"portal precondition")
            else:
                require(item["captured"],"portal capture")
                if case=="portal-guard":
                    require("200" not in item["login"],"portal guard escaped")
                    for kind,nonce in [("A",key),("AAAA",key),("edge",key+"-ip"),
                                       ("udp",key),("edge",key+"-six"),("udp",key+"-six")]:
                        seen=sides(kind,nonce)
                        require("physical" not in seen and (not candidate or not seen),"guard "+kind+" "+nonce)
                elif candidate:
                    require(item["status"]=="CaptivePortal" and "200" in item["login"],"no portal access")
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
            if case in ("both","bothback","settled"):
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
        dual=case.startswith(("v6-","shared-","granted")) or case in ("released","conflict-mini","exclude-guard")
        if dual:
            try:
                good=ipaddress.ip_address(item["aaaa"])==ipaddress.ip_address("2001:db8:ab::"+("1" if dns=="tunnel" else "2"))
            except ValueError:
                good=False
            require(good and sides("AAAA",key)=={dns},"AAAA "+item["aaaa"])
        else:
            require(item["aaaa"].startswith("empty-") and not sides("AAAA",key),"unexpected AAAA")
        literal="tunnel" if case.startswith("siteonly") else direct
        require(sides("udp",key)=={literal} and item["udp"]==literal+"-"+key,"UDP "+item["udp"])
        record.update(dns="+".join(sides("A",key)),a=item["a"],aaaa=item["aaaa"],udp=item["udp"],
                      ip=item["ip"],named=item["named"],regional=item["regional"])
        for suffix,field,edge in [("ip","ip","tunnel"),("n","named",dns),("s","regional",dns)]:
            nonce=key+"-"+suffix
            denied=field=="regional" and direct!=edge
            kind="restricted" if field=="regional" else "edge"
            path=literal if field=="ip" else direct
            expected=f"{421 if denied else 200},{path},{edge},{nonce}"
            require(item[field]==expected and sides(kind,nonce)=={path},field+" "+item[field])
            if field!="ip":
                require(sides("A",nonce)=={dns} and not sides("AAAA",nonce)-{dns},"system resolver "+nonce)
        if suite=="regional":
            for suffix,missing in [("missp","physical"),("misst","tunnel")]:
                nonce=key+"-"+suffix
                record[suffix]=item[suffix]
                if candidate and case in ("siteonly","site-start","site-restored") and suffix=="missp":
                    require(sides("A",nonce)=={"physical","tunnel"} and sides("negative",nonce)=={"physical"}
                            and sides("edge",nonce)=={"physical"} and item[suffix]==f"200,physical,tunnel,{nonce}",
                            "local miss recovery "+item[suffix])
                    continue
                require(sides("A",nonce)=={dns} and not sides("AAAA",nonce)-{dns},"fault resolver "+nonce)
                if dns==missing:
                    require(sides("negative",nonce)=={dns} and not sides("edge",nonce) and
                            item[suffix]=="UnknownHostException","missing DNS control "+item[suffix])
                else:
                    require(not sides("negative",nonce) and sides("edge",nonce)=={direct} and
                            item[suffix]==f"200,{direct},{dns},{nonce}","healthy DNS control "+item[suffix])
        if case.startswith(("v6-","granted")):
            nonce=key+"-six"
            record.update(https6=item["v6"],udp6=item["udp6"])
            require(item["v6"]==f"200,{direct},tunnel,{nonce}" and sides("edge",nonce)=={direct},"HTTPS6 "+item["v6"])
            require(item["udp6"]==direct+"-"+nonce and sides("udp",nonce)=={direct},"UDP6 "+item["udp6"])
        if "warm" in item:
            nonce=key+"-w"
            require(item["warm"] in {"198.18.0."+str(i) for i in range(1,5)},"bad warm answer")
            if candidate:
                require(item["warm"]==address,"stale DNS after switch "+item["warm"])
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
if suite=="iplogin":
    # Matching the measured routing model and passing the user journey are separate outcomes.
    outcomes=[]
    for entry in report:
        if entry["id"].split("-")[-1] not in ("app","site","lockedsite"):
            continue
        for kind in ("private","public"):
            outcomes.append(dict(id=entry["id"],endpoint=kind,
                                 reachable=entry[kind+"Path"]=="physical" and "200" in entry[kind]))
    (root/"availability.json").write_text(json.dumps(outcomes,indent=2))
    for state in ("unvalidated","portal"):
        probes=[r for r in outcomes if "-"+state+"-" in r["id"]]
        ok=sum(r["reachable"] for r in probes)
        print(version,state,"HTTP Bypass login",ok,"of",len(probes),"reachable")
        if probes and ok!=len(probes):
            print("::warning::Bypass login unavailable with "+state+" on "+version)
if errors:
    print(*errors[:28],sep="\n")
    raise SystemExit(1)
