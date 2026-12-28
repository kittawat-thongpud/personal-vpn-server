"""Extend the known Phase 1 boot and calibration on disposable GitHub workers."""
import os
from pathlib import Path

here = Path(__file__).resolve().parent
template = (here.parent / "android_bypass/device.sh").read_text()


def replace(needle, value):
    global template
    assert template.count(needle) == 1, needle
    template = template.replace(needle, value)


replace('harness=$(cd "$(dirname "$0")" && pwd)', 'harness="$PWD/tests/android_compat"')
replace('sudo ip address add 198.18.0.1/32 dev lo', '''for n in 1 2 3 4 5; do sudo ip address add 198.18.0.$n/32 dev lo; done
for addr in 10.203.40.5 198.51.100.6; do
    sudo ip address add "$addr/32" dev lo
    sudo iptables -t nat -A OUTPUT -p tcp -d "$addr" --dport 80 -m owner --uid-owner nobody -j DNAT --to-destination "$addr:20181"
    sudo iptables -t nat -A OUTPUT -p tcp -d "$addr" --dport 80 -m owner --uid-owner "$(id -u)" -j DNAT --to-destination "$addr:20180"
done
for n in 1 2; do sudo ip -6 address add 2001:db8:ab::$n/128 dev lo; done
sudo ip6tables -A OUTPUT -m owner --uid-owner nobody ! -o lo -j REJECT
case "$SUITE" in
  portal) echo portal > "$lab/ap" ;;
  mobility|iplogin|dual|renewal|handover) echo unvalidated > "$lab/ap" ;;
  *) echo open > "$lab/ap" ;;
esac
echo home > "$lab/epoch"
python3 "$harness/portal.py" "$lab/ap" > "$proof/ap.txt" &
ap_pid=$!''')
replace('  sudo pkill', '  if [[ -n "$' + '{ap_pid:-}" ]]; then kill "$ap_pid"; fi\n  sudo pkill')
replace(r'''        sudo iptables -t nat -A OUTPUT -p "$proto" -d 198.18.0.1 --dport "$source" \
          -m owner --uid-owner "$owner" -j DNAT --to-destination "198.18.0.1:$((target+offset))"''',
        r'''        for n in 1 2 3 4 5; do
          sudo iptables -t nat -A OUTPUT -p "$proto" -d 198.18.0.$n --dport "$source" \
            -m owner --uid-owner "$owner" -j DNAT --to-destination "198.18.0.$n:$((target+offset))"
        done
        for n in 1 2; do
          sudo ip6tables -t nat -A OUTPUT -p "$proto" -d 2001:db8:ab::$n --dport "$source" \
            -m owner --uid-owner "$owner" -j DNAT --to-destination "[2001:db8:ab::$n]:$((target+offset))"
        done''')
replace("DNS:*.shop.ab.test", "DNS:*.shop.ab.test,IP:198.18.0.2,IP:198.18.0.5,IP:2001:db8:ab::1,IP:2001:db8:ab::2")
replace('sudo chown nobody "$gateway"', '''mv "$gateway/xray-fixture" "$gateway/xray-real"
install -m 755 "$harness/extend_gateway.py" "$gateway/xray-fixture"
sudo chown nobody "$gateway"''')
replace('$harness/server.py', '$harness/compat_server.py')
replace('adb shell svc wifi enable', '''adb reverse tcp:19191 tcp:18181
adb shell settings put global mobile_data_always_on 1
if [[ "$SUITE" == handover ]]; then
    # This AP has an HTTP listener only. Android 14 NetworkMonitor reads
    # this switch from DeviceConfig when creating each physical network.
    adb shell device_config put connectivity captive_portal_use_https 0
    test "$(adb shell device_config get connectivity captive_portal_use_https)" = 0
fi
adb shell settings put global captive_portal_mode 1
adb shell settings put global captive_portal_use_https 0
adb shell settings put global captive_portal_http_url http://10.0.2.2:18181/check
adb shell settings put global captive_portal_https_url https://10.0.2.2:18182/check
adb shell settings put global captive_portal_fallback_url http://10.0.2.2:18181/check
adb shell svc wifi enable''')
replace('adb shell appops set', '''adb install -r "$client/probeAlias/build/outputs/apk/debug/probeAlias-debug.apk"
adb shell appops set''')
replace('-e class dev.personalvpn.client.BypassTest','-e suite "$SUITE" -e class dev.personalvpn.client.CompatibilityTest')
# Renewal exercises six additional real 30 s intervals on each protocol.
replace('timeout 780 ', 'timeout 1350 ' if os.environ.get("SUITE")=="renewal" else 'timeout 1000 ')
replace('source "$lab/boot.sh"', '''source "$lab/boot.sh"
if [[ "$SUITE" == dual || "$SUITE" == renewal || "$SUITE" == handover ]]; then
    # Only this disposable Android emulator. Model a Wi-Fi-only private login
    # while the public control, mock DNS and tunnel work on both networks.
    adb root
    adb wait-for-device
    test "$(adb shell id -u)" = 0
    adb shell ip link show wlan0
fi''')
replace('adb shell pm grant', '''if [[ "$SUITE" == dual || "$SUITE" == renewal || "$SUITE" == handover ]]; then
    vpnuid=$(adb shell pm list packages -U dev.personalvpn.client | sed -n 's/^package:dev.personalvpn.client uid://p')
    [[ "$vpnuid" =~ ^[0-9]+$ ]]
    adb shell "iptables -I OUTPUT 1 -p tcp --dport 80 -d 10.203.40.5 -m owner --uid-owner $vpnuid ! -o wlan0 -j REJECT --reject-with tcp-reset"
    if [[ "$SUITE" == renewal || "$SUITE" == handover ]]; then
        adb shell "iptables -I OUTPUT 1 -p tcp --dport 80 -d 198.51.100.6 -m owner --uid-owner $vpnuid ! -o wlan0 -j REJECT --reject-with tcp-reset"
    fi
fi
adb shell pm grant''')
replace('  timeout 8 "$adb_binary" emu kill', '''  {
    if [[ "$SUITE" == handover ]]; then
        adb shell device_config get connectivity captive_portal_use_https
        adb shell dumpsys network_stack | grep -E 'NetworkMonitor|PROBE_|Validation result' | tail -60 || true
    fi
    adb shell cmd wifi status
    adb shell cmd wifi list-networks
    adb shell cmd wifi list-scan-results
    adb shell dumpsys wifi | grep -E 'DISABLED_|NETWORK_SELECTION|ASSOCIATION_REJECTION' | tail -20
    adb logcat -d -s System.out:I | grep 'Radio setup' | tail -20
  } > "$proof/radio.txt" 2>&1
  if [[ "$SUITE" == dual ]]; then
    adb shell iptables -nvxL OUTPUT | grep 10.203.40.5 > "$proof/wifi-only.txt"
  fi
  timeout 8 "$adb_binary" emu kill''')
(Path(os.environ["RUNNER_TEMP"]) / "device.sh").write_text(template)
