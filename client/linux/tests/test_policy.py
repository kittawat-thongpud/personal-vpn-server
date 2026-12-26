import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import policy
from profiles import Problem, render

PROFILE = dict(protocol="hysteria2", server="192.0.2.1", port=443, sni="test.example", auth="fixture")


class PolicyTests(unittest.TestCase):
    def test_shared_site_file(self):
        path = Path(__file__).resolve().parents[2] / "android/app/src/test/resources/site-tunnel-v1.json"
        d = policy.read_sites(path.read_bytes())
        self.assertEqual(d["mode"], "Bypass")
        self.assertEqual(len(d["rules"]), 3)
        c = render(PROFILE, "proxy", {"site": d})
        self.assertEqual(c["route"]["final"], "direct")
        self.assertTrue(any("192.0.2.0/24" in r.get("ip_cidr", []) and r.get("action") == "reject"
                            for r in c["route"]["rules"]))
        self.assertEqual(c["route"]["rules"][1]["action"], "reject")

    def test_invalid_file(self):
        for s in (b"[]", b"{}", b"x"*524289, b'{"format":"personal-vpn.site-tunnel","version":1}'):
            with self.assertRaises(Problem):
                policy.read_sites(s)
        for kind, target in (("IP", "1.*.2.*"), ("IP", "192.0.2.1/24"), ("Domain", "a,b,"),
                             ("Domain", "a/b"), ("Domain", "https://a"), ("IP", "::1%a"),
                             ("IP", "10.0.0.1,10.0.0.1/32")):
            with self.assertRaises(Problem):
                policy.validate(dict(site=dict(rules=[dict(kind=kind, target=target, action="Tunnel")])))

    def test_actions_and_precedence(self):
        rules = [dict(target="/opt/safe/main", helpers=True, action="TunnelOnly"),
                 dict(target="/usr/bin/curl", action="Bypass")]
        prefs = dict(app=dict(mode="Tunnel", rules=rules), site=dict(mode="Bypass", rules=[
            dict(kind="IP", target="10.0.0.1", action="Block"),
            dict(kind="Domain", target="example.com", action="Bypass")]))
        with self.assertRaises(Problem):
            render(PROFILE, "proxy", prefs)
        with self.assertRaises(Problem):
            render(PROFILE, "proxy", {"kill_switch": True})
        c = render(PROFILE, "tun", prefs)
        r = c["route"]["rules"]
        self.assertEqual(r[0]["action"], "hijack-dns")
        self.assertEqual(r[2]["action"], "reject")
        self.assertEqual(r[3]["outbound"], "tunnel")
        self.assertEqual(r[4]["outbound"], "direct")
        self.assertTrue(r[5]["invert"])
        self.assertEqual(r[6]["domain_suffix"], ["example.com"])
        self.assertEqual(c["route"]["final"], "tunnel")
        self.assertEqual(c["outbounds"][1]["routing_mark"], policy.DIRECT)
        prefs["app"]["mode"] = "Disabled"
        self.assertNotIn("find_process", render(PROFILE, "proxy", prefs)["route"])

    def test_boundaries(self):
        for p in ({"kill_switch": 1}, {"route": {"final": "direct"}},
                  {"app": {"rules": [{"target": "/usr/bin/test", "helpers": True, "action": "Block"}]}},
                  {"site": {"rules": [{"kind": "Domain", "target": "x", "action": "TunnelOnly"}]}}):
            with self.assertRaises(Problem):
                policy.validate(p)
        with self.assertRaises(Problem):
            policy.validate(dict(app=dict(rules=[dict(target="/opt/test/run", helpers=True, action="TunnelOnly"),
                                                   dict(target="/opt/test/a", action="Bypass")])))
        p = policy.validate({"dns_shield": True, "lan": True})
        self.assertEqual(policy.validate(p), p)
        self.assertIn("reject", json.dumps(render(PROFILE, "tun", p)))
