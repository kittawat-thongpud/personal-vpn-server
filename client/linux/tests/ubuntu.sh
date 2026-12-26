#!/bin/bash
# Only disposable GitHub-hosted Ubuntu runners. TUN rules stay in pvn-client.
set -euo pipefail
[[ ${RUNNER_ENVIRONMENT:-} == github-hosted && ${GITHUB_ACTIONS:-} == true ]]
. /etc/os-release
test "$VERSION_ID" = "$1"
test "$(dpkg --print-architecture)" = amd64
export DEBIAN_FRONTEND=noninteractive
sudo apt-get -o Acquire::Retries=3 update -qq
(cd dist && sha256sum -c SHA256SUMS.txt)
sudo apt-get -o Acquire::Retries=3 install -y --no-install-recommends ./dist/*.deb python3-gi gir1.2-gtk-3.0 python3-gi-cairo xvfb xauth dbus-x11 desktop-file-utils gsettings-desktop-schemas gir1.2-ayatanaappindicator3-0.1 imagemagick
desktop-file-validate /usr/share/applications/personal-vpn.desktop
sudo systemd-analyze verify /usr/lib/systemd/system/personal-vpn-tun.service
/usr/bin/python3 -B -m unittest discover -s client/linux/tests -v
export XDG_RUNTIME_DIR=/run/user/$(id -u)
sudo loginctl enable-linger "$(whoami)"
sudo systemctl start "user@$(id -u).service"
systemctl --user daemon-reload
personal-vpn --version
personal-vpn status --json
lib=/usr/lib/personal-vpn
proof=/run/pvn-proof
sudo install -d -m755 -o "$(whoami)" "$proof"
sudo ip netns add pvn-client
sudo ip netns add pvn-server
server() { sudo ip netns exec pvn-server "$@"; }
client() { sudo ip netns exec pvn-client "$@"; }
cleanup() {
    set +e
    systemctl --user stop personal-vpn-proxy
    sudo systemctl stop personal-vpn-tun personal-vpn-guard
    sudo ip netns pids pvn-server | xargs -r sudo kill
    sudo ip netns delete pvn-client
    sudo ip netns delete pvn-server
    sudo ip route del unreachable 198.18.0.1/32
}
trap cleanup EXIT
trap 'sudo journalctl -u personal-vpn-tun.service --no-pager -n 24; journalctl --user -u personal-vpn-proxy.service --no-pager -n 24; grep -E "fixture HTTP|failed to|panic:" "$RUNNER_TEMP/gateway.log" | tail -n 8 || true' ERR
server ip link set lo up
client ip link set lo up
server ip addr add 198.18.0.1/32 dev lo
sudo ip link add pvn-a type veth peer name pvn-b netns pvn-server
sudo ip addr add 198.19.8.1/30 dev pvn-a
sudo ip link set pvn-a up
server ip addr add 198.19.8.2/30 dev pvn-b
server ip link set pvn-b up
sudo ip link add pvn-c netns pvn-client type veth peer name pvn-d netns pvn-server
client ip addr add 198.19.9.1/30 dev pvn-c
client ip link set pvn-c up
server ip addr add 198.19.9.2/30 dev pvn-d
server ip link set pvn-d up
client ip route add default via 198.19.9.2
# Only the test servers can see the private TLS target. No forwarding or real VPS.
server sysctl -q -w net.ipv4.ip_forward=0
sudo ip route add unreachable 198.18.0.1/32
client ip route add unreachable 198.18.0.1/32
sudo ip netns exec pvn-server runuser -u "$(whoami)" -- "$PWD/build/linux/fixture" "$proof/fixture.json" "$PWD/build/linux/xray" >"$RUNNER_TEMP/gateway.log" 2>&1 &
for t in {1..60}; do [[ -s "$proof/fixture.json" ]] && break; sleep .2; done
test -s "$proof/fixture.json"
/usr/bin/python3 client/linux/tests/fixture.py
for config in "$proof"/{proxy,tun}-*.json; do "$lib/sing-box" check -c "$config"; done
sudo install -d /run/systemd/system/personal-vpn-tun.service.d
sudo install -d /run/systemd/system/personal-vpn-guard.service.d
printf '[Service]\nNetworkNamespacePath=/run/netns/pvn-client\n' | sudo tee /run/systemd/system/personal-vpn-guard.service.d/fixture.conf >/dev/null
mkdir -p "$XDG_RUNTIME_DIR/systemd/user/personal-vpn-proxy.service.d"
sudo install -m644 client/linux/tests/health.py /run/pvn-health.py
sudo tee /run/systemd/system/personal-vpn-tun.service.d/fixture.conf >/dev/null <<'EOF'
[Service]
NetworkNamespacePath=/run/netns/pvn-client
ExecStart=
ExecStart=/usr/bin/python3 -I /run/pvn-health.py tun
EOF
cat > "$XDG_RUNTIME_DIR/systemd/user/personal-vpn-proxy.service.d/fixture.conf" <<'EOF'
[Service]
ExecStart=
ExecStart=/usr/bin/python3 -I /run/pvn-health.py proxy
EOF
sudo systemctl daemon-reload
systemctl --user daemon-reload
/usr/bin/curl --version
systemctl --user show personal-vpn-proxy.service --property=ExecStart | grep pvn-health.py
sudo systemctl show personal-vpn-tun.service --property=ExecStart | grep pvn-health.py
server /usr/bin/curl -q --noproxy '*' --max-time 5 -fsS --cacert "$proof/ca.crt" https://198.18.0.1:18445/ip | grep -Fx 198.18.0.1
personal-vpn import ci "$proof/proxy.txt"
personal-vpn list | grep -F 'ci reality, hysteria2'
sample() {
    "$@" -q --silent --show-error --fail --max-time 8 --cacert "$proof/ca.crt" -D - https://198.18.0.1:18445/sample | grep -i '^X-Pvn-Path: tunnel'
}
clean_link() {
    for fam in -4 -6; do
        test -z "$(client ip "$fam" rule show | grep -E '17888:|17889:|17890' || :)"
        test -z "$(client ip "$fam" route show table all | grep -E 'pvntun0|table 17890' || :)"
    done
    test -z "$(client ip -o link show | grep pvntun0 || :)"
    test -z "$(client nft list tables | grep -E 'pvn_pause|pvn_guard' || :)"
    sudo test ! -s /run/personal-vpn-launch/config.json
}
for protocol in reality hysteria2; do
    personal-vpn connect ci --protocol "$protocol" --mode proxy
    personal-vpn status --json | grep -F '"proxy": "active"'
    personal-vpn status --json | grep -F "\"protocol\": \"$protocol\""
    curl -q --proxy http://127.0.0.1:17890 --noproxy "" -fsS --max-time 8 --cacert "$proof/ca.crt" -D - https://198.18.0.1:18445/sample | grep -i '^X-Pvn-Path: tunnel'
    curl -q --proxy socks5h://127.0.0.1:17891 --noproxy "" -fsS --max-time 8 --cacert "$proof/ca.crt" -D - https://198.18.0.1:18445/sample | grep -i '^X-Pvn-Path: tunnel'
    personal-vpn disconnect
    echo "PASS $protocol loopback HTTP and SOCKS5"
    sudo "$lib/pvn-tun" start < "$proof/tun-$protocol"
    sudo test ! -s /run/personal-vpn-launch/config.json
    test "$(sudo stat -c '%a:%u' /run/personal-vpn-launch/config.json)" = 600:0
    personal-vpn status --json | grep -F '"tun": "active"'
    client ip -4 route get 1.1.1.1 | grep pvntun0
    client ip -6 route get 2606:4700:4700::1111 | grep pvntun0
    client ip -4 route get 198.19.9.2 mark 17893 | grep pvn-c
    client ip -4 route get 198.19.9.2 | grep pvntun0
    sample client curl
    sudo "$lib/pvn-tun" stop
    clean_link
    echo "PASS $protocol TUN and route cleanup"
done
client ip -4 rule add pref 17890 lookup 12345
if sudo "$lib/pvn-tun" start < "$proof/tun-reality"; then echo "Routing conflict accepted"; exit 1; fi
client ip -4 rule show | grep '^17890:.*lookup 12345'
client ip -4 rule del pref 17890 lookup 12345
sudo systemctl reset-failed personal-vpn-tun
clean_link
echo "PASS pre-existing rule preserved"
sudo "$lib/pvn-tun" start < "$proof/tun-hysteria2"
sudo systemctl kill -s SIGKILL --kill-who=main personal-vpn-tun
for t in {1..60}; do [[ $(systemctl show personal-vpn-tun -p ActiveState --value) == failed ]] && break; sleep .2; done
systemctl is-failed personal-vpn-tun
clean_link
sudo systemctl reset-failed personal-vpn-tun
echo "PASS hard-kill cleanup"
if sudo "$lib/pvn-tun" start < "$proof/bad-tun"; then echo "Invalid TUN certificate accepted"; exit 1; fi
sudo systemctl is-failed personal-vpn-tun
clean_link
sudo systemctl reset-failed personal-vpn-tun
echo "PASS failed TUN verification cleanup"
personal-vpn import invalid "$proof/bad.txt"
if personal-vpn connect invalid --protocol hysteria2; then echo "Incorrect certificate accepted"; exit 1; fi
systemctl --user is-failed personal-vpn-proxy
systemctl --user reset-failed personal-vpn-proxy
personal-vpn remove invalid
echo "PASS invalid certificate rejected"
personal-vpn site import client/android/app/src/test/resources/site-tunnel-v1.json
personal-vpn site list | grep 'Local machines'
personal-vpn site export "$proof/sites.json"
personal-vpn site import "$proof/sites.json"
for idx in 3 2 1; do personal-vpn site remove "$idx"; done
personal-vpn site default Tunnel
sudo ip netns exec pvn-server /usr/bin/python3 -m http.server 18082 --bind 198.19.8.2 --directory "$proof" >"$RUNNER_TEMP/site.log" 2>&1 &
personal-vpn site add IP 198.19.8.2 Block
personal-vpn connect ci --protocol reality
curl -q --noproxy '*' --max-time 5 -fsS http://198.19.8.2:18082/sites.json >/dev/null
if curl -q --proxy http://127.0.0.1:17890 --noproxy "" -fsS --max-time 5 http://198.19.8.2:18082/sites.json; then
    echo "Site Block was ignored"; exit 1
fi
personal-vpn disconnect
personal-vpn site edit 1 Domain denied.test Block
personal-vpn app add /usr/bin/curl TunnelOnly
if personal-vpn connect ci --mode proxy; then exit 1; fi
personal-vpn app edit 1 /usr/bin/curl Bypass
personal-vpn app remove 1
personal-vpn app default Disabled
personal-vpn site remove 1
personal-vpn site default Disabled
personal-vpn ports 17990 17991 7688
personal-vpn connect ci --protocol reality
personal-vpn pause
sleep 1
personal-vpn status --json | grep '"phase": "Paused"'
personal-vpn retry
for t in {1..30}; do
    phase=$(personal-vpn status --json | /usr/bin/python3 -c 'import json,sys;print(json.load(sys.stdin).get("phase"))')
    if [[ $phase = Connected ]]; then break; fi
    sleep .2
done
test "$phase" = Connected
curl -q --proxy http://127.0.0.1:17990 --noproxy "" -fsS --max-time 8 --cacert "$proof/ca.crt" -D - https://198.18.0.1:18445/sample | grep -i '^X-Pvn-Path: tunnel'
personal-vpn logs --export "$proof/events.json"
grep -q Paused "$proof/events.json"
personal-vpn logs --clear
personal-vpn logs | grep -Fx '[]'
personal-vpn disconnect
personal-vpn ports 17890 17891 7688
GSETTINGS_BACKEND=memory /usr/bin/python3 -I - <<'PY'
import sys
sys.path.insert(0, "/usr/lib/personal-vpn")
from operations import proxy_lease
from policy import PORTS
from gi.repository import Gio
group = Gio.Settings.new("org.gnome.system.proxy")
http = Gio.Settings.new("org.gnome.system.proxy.http")
group["mode"]="none"
old=http["port"]
proxy_lease(ports=PORTS)
assert group["mode"]=="manual" and http["port"]==17890
http["host"]="changed-by-another-app"
proxy_lease(restore=True)
assert group["mode"]=="none" and http["port"]==old and http["host"]=="changed-by-another-app"
PY
echo "PASS site import/export, live Block, Proxy lock rejection, custom ports, pause, retry, logs and GNOME lease"
source client/linux/tests/protected.sh
server nft delete table inet proof
xvfb-run -a /usr/bin/python3 -X faulthandler -u client/linux/tests/gui.py
clean_link
personal-vpn remove ci
test -z "$(personal-vpn list)"
mkdir -p screenshots
cp "$HOME"/ubuntu-*.png screenshots/
cleanup
trap - ERR EXIT
sudo apt-get remove -y personal-vpn
test ! -e /usr/bin/personal-vpn
test ! -e /usr/lib/personal-vpn/sing-box
echo "PASS Ubuntu $VERSION_ID"
