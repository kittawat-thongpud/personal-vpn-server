#!/usr/bin/env python3
"""Add only the runner-local mock listeners to Xray's CI gateway fixture."""
import json
import os
from pathlib import Path
import sys

path = Path(sys.argv[3])
assert sys.argv[1:3] == ["run","-c"] and path.parent == Path(__file__).parent
data = json.loads(path.read_text())
rules = data["outbounds"][0]["settings"]["finalRules"]
assert {r["port"] for r in rules} == {18445,18448,15353,19000}
for r in rules:
    assert r["action"]=="allow" and r["ip"]==["198.18.0.1/32"]
    if r["port"] in (18445,19000):
        r["ip"].extend(["198.18.0.5/32","2001:db8:ab::1/128"])
rules.append(dict(action="allow",network="tcp",ip=["10.203.40.5/32","198.51.100.6/32"],port=80))
path.write_text(json.dumps(data))
binary = str(path.with_name("xray-real"))
os.execv(binary,[binary]+sys.argv[1:])
