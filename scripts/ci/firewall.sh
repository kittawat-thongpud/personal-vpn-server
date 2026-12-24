#!/usr/bin/env bash
# Only inside a disposable network namespace. Both ends stay inside it.
set -euo pipefail
[[ "$GITHUB_ACTIONS" == true && "$(readlink /proc/1/ns/net)" != "$(readlink /proc/self/ns/net)" ]]
ip link add br-peregrine type veth peer name fixture
ip link set br-peregrine up
ip link set fixture up
ip addr add 192.0.2.1/24 dev br-peregrine
ip -6 addr add 2001:db8::1/64 dev br-peregrine nodad
nft -c -f scripts/vps_egress_firewall.nft
nft -f scripts/vps_egress_firewall.nft
# Apply the same predicates at ingress in this test namespace to check the
# raw mapped representation before Linux's own mapped-address validation.
python3 - <<'PY'
from pathlib import Path
import socket, struct, subprocess, time, re
rules = [line.strip() for line in Path("scripts/vps_egress_firewall.nft").read_text().splitlines() if "daddr" in line]
assert len(rules) == 2
table = 'table netdev proof {\n chain ingress {\n type filter hook ingress device "br-peregrine" priority -500; policy accept;\n'
subprocess.run(["nft","-f","-"], input=table + "\n".join(rules) + "\n }\n}\n", text=True, check=True)
def mac(name):
    return bytes.fromhex(Path("/sys/class/net", name, "address").read_text().strip().replace(":",""))
def count():
    text = subprocess.check_output(["nft","list","table","netdev","proof"],text=True)
    return sum(map(int,re.findall(r'counter packets (\d+)',text)))
with socket.socket(socket.AF_PACKET, socket.SOCK_RAW) as s:
    s.bind(("fixture",0))
    for dest,deny in [("::ffff:192.31.196.33",1),("::ffff:127.0.0.1",1),("fc00::1",1),("10.0.0.1",1),("169.254.169.254",1),("192.31.196.33",0)]:
        before = count()
        if ":" in dest:
            packet = struct.pack("!HIHBB",0x86dd,6<<28,8,17,32)+socket.inet_pton(10,"2001:db8::2")+socket.inet_pton(10,dest)
        else:
            packet = struct.pack("!HBBHHHBBH",0x800,0x45,0,28,1,0,32,17,0)+socket.inet_aton("192.0.2.2")+socket.inet_aton(dest)
        s.send(mac("br-peregrine")+mac("fixture")+packet+struct.pack("!HHHH",12345,12345,8,0))
        time.sleep(.1)
        assert count()-before == deny, dest
        print("PASS predicate",dest,"drop count delta",deny)
PY
nft list table netdev proof
