# Sourced by ubuntu.sh in the disposable namespace only.
client ip -6 addr add fd00:9::1/64 dev pvn-c nodad
server ip -6 addr add fd00:9::2/64 dev pvn-d nodad
sudo ip netns exec pvn-server /usr/bin/python3 -m http.server 18080 --bind 198.19.9.2 --directory /var/empty >"$RUNNER_TEMP/direct.log" 2>&1 &
server nft add table inet proof
server nft 'add chain inet proof input { type filter hook input priority 0; policy accept; }'
server nft 'add rule inet proof input iifname "lo" tcp dport 18080 drop'
server nft 'add rule inet proof input iifname "pvn-d" meta l4proto { udp, tcp } th dport { 53, 853, 18081 } counter drop'
attempt_locked() {
    client /usr/bin/python3 - <<'PY'
import socket
for af, host in ((socket.AF_INET, "198.19.9.2"), (socket.AF_INET6, "fd00:9::2")):
    for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
        for port in (53,853,18081):
            with socket.socket(af,kind) as s:
                s.settimeout(.075)
                try:
                    if kind == socket.SOCK_STREAM:
                        s.connect((host,port))
                    else:
                        for suffix in (1,28):
                            s.sendto(bytes.fromhex("abcd01000001000000000000047465737400")+bytes([0,suffix,0,1]), (host,port))
                except OSError:
                    pass
PY
}
count_physical() {
    server nft -j list chain inet proof input | /usr/bin/python3 -c 'import json,sys;print(next(e["counter"]["packets"] for x in json.load(sys.stdin)["nftables"] for e in x.get("rule",{}).get("expr",[]) if "counter" in e))'
}
attempt_locked
test "$(count_physical)" -ge 12
server nft flush chain inet proof input
server nft 'add rule inet proof input iifname "lo" tcp dport 18080 drop'
server nft 'add rule inet proof input iifname "pvn-d" meta l4proto { udp, tcp } th dport { 53, 853, 18081 } counter drop'
/usr/bin/python3 - <<'PY'
import sys,json,os
from pathlib import Path
sys.path.insert(0,"/usr/lib/personal-vpn")
from runtime import prepare
root=Path("/run/pvn-proof")
for proto in ("hysteria2","reality"):
    obj=json.loads((root/("tun-"+proto)).read_text())
    obj["settings"]=dict(app=dict(mode="Tunnel",rules=[
        dict(target=os.path.realpath("/usr/bin/python3"), action="TunnelOnly"),
        dict(target="/usr/bin/curl", action="Bypass")]),
        site=dict(mode="Tunnel",rules=[dict(kind="IP",target="198.19.9.2",action="Tunnel"),
                                        dict(kind="IP",target="fd00:9::2",action="Bypass"),
                                        dict(kind="Domain",target="forbidden.test",action="Block")]),
        dns_shield=True)
    (root/("guard-"+proto)).write_text(json.dumps(obj))
    (root/"compiled").write_text(json.dumps(prepare(obj,"tun")["config"]))
PY
"$lib/sing-box" check -c "$proof/compiled"
direct() {
    client /usr/bin/curl -q --silent --noproxy '*' --max-time 1 -o /dev/null -w '%{http_code}' http://198.19.9.2:18080/ | grep -qE '^(200|404)$'
}
wait_state() {
    for t in {1..100}; do
        if systemctl show personal-vpn-tun -p StatusText --value | grep -q "^.*\"phase\": \"$1\", \"cause\":" && \
           systemctl show personal-vpn-tun -p StatusText --value | /usr/bin/python3 -c 'import sys,json; assert json.load(sys.stdin)["phase"] == sys.argv[1]' "$1" 2>/dev/null; then return; fi
        sleep .15
    done
    systemctl show personal-vpn-tun -p StatusText
    return 1
}
for protocol in reality hysteria2; do
    sudo "$lib/pvn-tun" start < "$proof/guard-$protocol"
    wait_state Connected
    client nft list table inet pvn_guard
    direct
    attempt_locked
    test "$(count_physical)" = 0
    sudo "$lib/pvn-tun" pause
    wait_state Paused
    direct
    attempt_locked
    test "$(count_physical)" = 0
    before=$(systemctl show personal-vpn-tun -p MainPID --value)
    sudo kill -KILL "$before"
    for t in {1..50}; do
        pid=$(systemctl show personal-vpn-tun -p MainPID --value)
        if [[ $pid -gt 0 && $pid != "$before" ]] && systemctl is-active --quiet personal-vpn-tun; then break; fi
        sleep .15
    done
    test "$pid" -gt 0
    test "$pid" != "$before"
    wait_state Paused
    client nft list table inet pvn_pause >/dev/null
    direct
    attempt_locked
    test "$(count_physical)" = 0
    sudo "$lib/pvn-tun" retry
    wait_state Connected
    for part in core supervisor; do
        pid=$(systemctl show personal-vpn-tun -p MainPID --value)
        if [[ $part = core ]]; then pid=$(pgrep -P "$pid" -x sing-box); fi
        start=$(date +%s%3N)
        sudo kill -KILL "$pid"
        attempt_locked
        client nft list table inet pvn_guard >/dev/null
        until direct; do test "$(( $(date +%s%3N) - start ))" -lt 10000; sleep .1; done
        elapsed=$(( $(date +%s%3N) - start ))
        test "$elapsed" -lt 10000
        wait_state Connected
        attempt_locked
        test "$(count_physical)" = 0
        echo "PASS $protocol $part SIGKILL, Bypass recovered in $elapsed ms, no physical IPv4/IPv6 TCP UDP DNS"
    done
    sudo "$lib/pvn-tun" stop
    clean_link
    if client nft list table inet pvn_guard 2>/dev/null; then exit 1; fi
    echo "PASS $protocol protected pause/retry and explicit unlock"
done
attempt_locked
test "$(count_physical)" -ge 12
echo "PASS positive controls before and after TUN"
client ip address add 192.168.74.1/24 dev pvn-c
for kind in lan kill_switch; do
    /usr/bin/python3 - "$kind" <<'PY'
import sys,json
from pathlib import Path
root = Path("/run/pvn-proof")
cfg = json.loads((root/"tun-reality").read_text())
cfg["settings"] = {"lan": True, "kill_switch": sys.argv[1]=="kill_switch"}
(root/"local").write_text(json.dumps(cfg))
PY
    sudo "$lib/pvn-tun" start < "$proof/local"
    wait_state Connected
    if [[ $kind = lan ]]; then
        client ip route get 192.168.74.2 | grep pvn-c
        personal-vpn status --json | grep -q '"bypass_mode": "os_excluded"'
    else
        client ip route get 192.168.74.2 | grep pvntun0
        personal-vpn status --json | grep -q '"bypass_mode": "policy_direct"'
        client nft list table inet pvn_guard >/dev/null
        old=$(count_physical)
        sudo kill -KILL "$(pgrep -P "$(systemctl show personal-vpn-tun -p MainPID --value)" -x sing-box)"
        attempt_locked
        test "$(count_physical)" = "$old"
    fi
    sudo "$lib/pvn-tun" stop
    clean_link
done
client ip address del 192.168.74.1/24 dev pvn-c
echo "PASS LAN OS exclusions and standalone Kill Switch suppression of exclusions"
# Delay the handshake to exercise Cancel during the actual startup probe.
server nft 'add rule inet proof input iifname "pvn-d" udp dport 18443 drop'
sudo "$lib/pvn-tun" start < "$proof/guard-hysteria2" &
job=$!
wait_state Verifying
sudo "$lib/pvn-tun" pause
wait_state Paused
wait "$job"
client nft list table inet pvn_guard >/dev/null
direct
sudo "$lib/pvn-tun" stop
clean_link
echo "PASS Cancel during verification retains the guard and direct path"
