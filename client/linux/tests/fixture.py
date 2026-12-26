"""Generate synthetic device exports. Only runs in the isolated CI network."""
from pathlib import Path
import json
import sys
from urllib.parse import quote

sys.path.insert(0, "/usr/lib/personal-vpn")
from profiles import parse, render
base=Path("/run/pvn-proof")
data=json.loads((base/"fixture.json").read_text())
(base/"ca.crt").write_text(data["ca"])
r,h=data["reality"],data["hysteria"]
for mode,ip in (("proxy","198.19.8.2"), ("tun","198.19.9.2")):
    links=(f"vless://{r['uuid']}@{ip}:18444?security=reality&sni=fixture.local&pbk={r['publicKey']}&sid={r['shortId']}\n"
           f"hy2://{quote(h['auth'],safe='')}@{ip}:18443?insecure=1&pinSHA256={h['pin']}&sni=fixture.local\n")
    (base/(mode+".txt")).write_text(links)
    for key,p in parse(links.encode()).items():
        (base/(mode+"-"+key)).write_text(json.dumps(p))
        (base/(mode+"-"+key+".json")).write_text(json.dumps(render(p,mode)))
(base/"bad.txt").write_text((base/"proxy.txt").read_text().replace(h["pin"],"11"*32))
(base/"bad-tun").write_text((base/"tun-hysteria2").read_text().replace(h["pin"],"11"*32))
