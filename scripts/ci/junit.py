"""Require every matching JVM case from this exact run to have executed."""
import os
from pathlib import Path
import sys
from xml.etree import ElementTree

root = Path(sys.argv[1])
if (root/"source.sha").read_text().strip() != os.environ["GITHUB_SHA"]:
    raise SystemExit("Wrong build")
for name in sys.argv[2:]:
    suite, _, method = name.partition("#")
    path, = root.rglob(f"TEST-dev.personalvpn.client.{suite}.xml")
    xml = ElementTree.parse(path)
    cases = [case for case in xml.iter("testcase") if not method or case.get("name")==method]
    if not cases or any(any(case.find(tag) is not None for tag in ("skipped","error","failure")) for case in cases):
        raise SystemExit("Missing or unsuccessful JVM result " + name)
    print(name, "passed", len(cases))
