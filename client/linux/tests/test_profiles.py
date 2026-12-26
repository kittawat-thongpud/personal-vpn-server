import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from profiles import parse, render, Problem, validate


class Tests(unittest.TestCase):
    def setUp(self):
        self.key = base64.urlsafe_b64encode(bytes(range(32))).decode().strip("=")
        self.user = "10000000-0000-4000-8000-000000000001"
        self.real = (f"vless://{self.user}@192.0.2.3:443?security=reality&pbk={self.key}"
                     "&sid=deadbeef&sni=fixture.test&flow=xtls-rprx-vision#test")
        self.hy = ("hysteria2://dev%3Asecret%2F%40@192.0.2.3:443/?insecure=1&sni=fixture.test"
                   "&pinSHA256=" + "ac" * 32 + "&obfs=salamander&obfs-password=a%2Bb")
        self.links = (self.real + "\n" + self.hy).encode()

    def test_export_links(self):
        entries = parse(self.links)
        self.assertEqual(list(entries), ["reality", "hysteria2"])
        self.assertEqual(entries["hysteria2"]["auth"], "dev:secret/@")
        self.assertEqual(entries["hysteria2"]["obfs"], "a+b")
        self.assertEqual(entries["reality"]["key"], self.key)

    def test_json_exports(self):
        data = dict(outbounds=[dict(protocol="vless", settings=dict(vnext=[
            dict(address="192.0.2.3", port=443, users=[dict(id=self.user, flow="xtls-rprx-vision")])]),
            streamSettings=dict(network="raw", security="reality",
                                realitySettings=dict(serverName="fixture.test", password=self.key, shortId="deadbeef")))])
        hy = dict(server="192.0.2.3:443", auth="dev:secret/@", tls=dict(insecure=True, sni="fixture.test",
                  pinSHA256=":".join(["ac"]*32)), obfs=dict(type="salamander", salamander=dict(password="a+b")))
        self.assertEqual(parse(self.links), parse(json.dumps(data).encode()) | parse(json.dumps(hy).encode()))

    def test_bad_exports(self):
        for raw in (self.hy.split("&pin")[0], self.hy + "&insecure=0", self.hy.replace("192.0.2.3","vpn.test"),
                    self.real.replace("deadbeef","abc"), self.real.replace(self.key,"wrong"),
                    self.real.replace(self.user,"BAD"), "{}", "", self.hy + "\n" + self.hy,
                    self.hy + "\n" + self.real.replace("192.0.2.3","192.0.2.4")):
            with self.assertRaises(Problem):
                parse(raw.encode())

    def test_no_injection(self):
        for p in parse(self.links).values():
            p.update(log={"output":"/etc/passwd"}, inbounds=[{"listen":"0.0.0.0"}], route={"final":"direct"})
            for mode in ("tun","proxy"):
                c = render(p, mode)
                self.assertNotIn("passwd", json.dumps(c))
                self.assertEqual(c["route"]["final"], "tunnel")
                self.assertEqual(len(c["outbounds"]),1)
                self.assertNotIn("insecure", c["outbounds"][0]["tls"])
                if mode=="proxy":
                    self.assertEqual([i["listen"] for i in c["inbounds"]], ["127.0.0.1"]*2)
                else:
                    self.assertEqual(c["dns"]["servers"][0]["detour"], "tunnel")
                    self.assertEqual(len(c["inbounds"][0]["address"]), 2)
            with self.assertRaises(Problem):
                validate(dict(p, server="vpn.example"))

    @unittest.skipUnless(sys.platform == "linux", "Uses Unix permissions")
    def test_saved_permissions(self):
        import client
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_CONFIG_HOME=tmp):
            f = Path(tmp) / "links.txt"
            f.write_bytes(self.links)
            client.add("home",[f])
            self.assertEqual(client.names(),["home"])
            self.assertEqual(client.profile_path("home").stat().st_mode & 0o777,0o600)
            with self.assertRaises(Problem):
                client.add("home",[f])
            with self.assertRaises(Problem):
                client.profile_path("../outside")
            f.write_text("broken")
            with self.assertRaises(Problem):
                client.add("home",[f],True)
            self.assertEqual(client.read("home"),parse(self.links))
