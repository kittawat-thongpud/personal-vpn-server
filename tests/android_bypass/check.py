"""Independent oracle for isolated Android experiments. Keep failed samples."""
import collections
import csv
import ipaddress
import json
import sys
from pathlib import Path


def matrix(version):
    legacy = version == "0.9.8"
    for case in ("before", "after"):
        yield case, "app", "off", "physical", "physical", True
    for protocol in ("hy", "re"):
        for scenario in ("default", "site", "exclude"):
            actions = ["none", "ordinary"]
            if not legacy:
                actions.append("locked")
            if scenario == "site":
                actions.append("restored")
            for action in actions:
                case = "-".join((protocol, scenario, action))
                mode = "legacy_tun" if legacy else "os_excluded" if scenario == "exclude" else "policy_direct"
                local = not legacy and (scenario == "exclude" or
                                        scenario == "site" and action in ("none", "restored"))
                yield case, "app", mode, "physical", "physical" if local else "tunnel", scenario == "exclude"
                if action in ("locked", "ordinary"):
                    yield case, "guard", action, "tunnel", "tunnel", scenario == "exclude"


def validate(version, folder):
    assert version in ("0.9.8", "1.0.3","phase3")
    errors, table = [], []
    raw = [json.loads(x) for x in (folder/"device.jsonl").read_text().splitlines()]
    by_key = {r["key"]: r for r in raw}
    if len(raw) != len(by_key):
        errors.append("duplicate device nonce")
    seen = collections.defaultdict(list)
    for line in (folder/"receipts.jsonl").read_text().splitlines():
        item = json.loads(line)
        seen[item["key"], item["kind"]].append(item["side"])
    for side in ("physical", "tunnel"):
        for kind in ("https", "udp"):
            if seen["check-"+side, kind] != [side]:
                errors.append("calibration failed " + kind + " " + side)
    identities = collections.defaultdict(set)
    for case, role, mode, path, dns, v6 in matrix(version):
        for index in range(3):
            key = f"{case}-{role}-{index}"
            item = by_key.pop(key, None)
            if item is None:
                errors.append("missing " + key)
                continue
            identities[role].add(item["uid"])
            before = len(errors)
            if (item["case"], item["role"], item["mode"], item["version"]) != (case, role, mode, version):
                errors.append(key + " identity/policy mismatch")
            if item["captured"] != (mode not in ("off", "os_excluded")) or not item["stable"]:
                errors.append(key + " Android capture or network changed")
            if mode in ("off", "os_excluded") and not item["wifi"]:
                errors.append(key + " no physical Wi-Fi")
            if mode != "off" and item["status"] != "Connected":
                errors.append(key + " unverified session")
            row = {"case": case, "role": role, "index": index, "mode": item["mode"],
                   "captured": item["captured"], "answer4": item["a"], "answer6": item["aaaa"]}
            for kind in ("https", "udp", "A", "AAAA"):
                receipts = set(seen[key, kind])
                expected = path if kind in ("https", "udp") else dns
                row[kind] = "+".join(sorted(receipts)) or "none"
                if not receipts and kind == "AAAA" and not v6:
                    if not item["aaaa"].startswith("empty-"):
                        errors.append(key+" missing AAAA evidence "+item["aaaa"])
                    continue
                if receipts != {expected}:
                    errors.append(f"{key} {kind} expected {expected}, got {row[kind]}")
                if kind in ("https","udp") and item[kind] != path+"-"+key:
                    errors.append(f"{key} {kind} missing or wrong acknowledgment {item[kind]}")
            if item["a"] != "198.18.0.1":
                errors.append(key+" A failed "+item["a"])
            named = key+"-n"
            named4 = set(seen[named,"A"])
            named6 = set(seen[named,"AAAA"])
            received = set(seen[named,"https"])
            row["systemDNS"] = "+".join(sorted(named4 | named6)) or "none"
            row["namedHTTPS"] = "+".join(sorted(received)) or "none"
            if named4 != {dns} or named6 - {dns}:
                errors.append(key+" system DNS mismatch "+row["systemDNS"])
            if received != {path} or item["named"] != path+"-"+named:
                errors.append(key+" named HTTPS failed "+item["named"])
            if v6:
                try:
                    if ipaddress.ip_address(item["aaaa"]) != ipaddress.ip_address("2001:db8::1"):
                        errors.append(key+" wrong AAAA")
                except ValueError:
                    errors.append(key+" AAAA failed "+item["aaaa"])
            row["ok"] = len(errors)==before
            table.append(row)
    if by_key or len(identities["app"])!=1 or len(identities["guard"])!=1 or identities["app"] & identities["guard"]:
        errors.append("unexpected nonce or invalid UID isolation")
    if table:
        with (folder/"matrix.csv").open("w", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=table[0])
            writer.writeheader()
            writer.writerows(table)
        counts = collections.Counter(tuple(str(row[k]) for k in ("case","role","mode","captured","https","udp","A","AAAA","ok")) for row in table)
        for factors, n in counts.items():
            print(*factors, n)
    (folder/"errors.json").write_text(json.dumps(errors, indent=2))
    if errors:
        print(*errors[:35], sep="\n")
        raise SystemExit(f"FAILED {len(errors)} checks")
    print("VERIFIED", version, len(table), "distinct nonce groups")


if __name__ == "__main__":
    validate(sys.argv[1], Path(sys.argv[2]))
