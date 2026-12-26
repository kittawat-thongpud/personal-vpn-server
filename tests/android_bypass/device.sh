#!/usr/bin/env bash
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]]
harness=$(cd "$(dirname "$0")" && pwd)
client="$RUNNER_TEMP/paired/client/android"
lab="$RUNNER_TEMP/lab"
proof="$PWD/proof"
mkdir -p "$lab" "$proof"
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"
export ANDROID_USER_HOME="$RUNNER_TEMP/paired-android"
export ANDROID_EMULATOR_HOME="$ANDROID_USER_HOME" ANDROID_AVD_HOME="$ANDROID_USER_HOME/avd"
mkdir -p "$ANDROID_AVD_HOME"
adb_binary="$ANDROID_HOME/platform-tools/adb"
adb() { timeout 90 "$adb_binary" "$@"; }
gateway=$(mktemp -d /tmp/bypass.XXXXXXXX)
cleanup() {
  set +e
  timeout 10 "$adb_binary" exec-out run-as dev.personalvpn.client cat files/observations.jsonl > "$proof/device.jsonl"
  timeout 8 "$adb_binary" logcat -d -s System.out:I AndroidRuntime:E '*:S' | grep -E 'Measured | rule=|FATAL EXCEPTION|^.*AndroidRuntime: .*Exception' | tail -50
  timeout 8 "$adb_binary" emu kill
  sudo iptables -t nat -L OUTPUT -n -v | grep 198.18.0.1
  sudo pkill -u nobody -f "$gateway/test-fixture"
  if [[ -f "$lab/pid" ]]; then sudo kill "$(cat "$lab/pid")"; fi
  if [[ -s "$proof/device.jsonl" ]]; then tail -3 "$proof/device.jsonl"; fi
}
trap cleanup EXIT

# Isolated, ephemeral runner. The emulator and the two gateway binaries
# have distinct Linux UIDs. No client policy flag chooses a receipt path.
sudo ip address add 198.18.0.1/32 dev lo
printf '198.18.0.1 fixture.local\n' | sudo tee -a /etc/hosts >/dev/null
sudo iptables -A OUTPUT -m owner --uid-owner nobody ! -o lo -j REJECT
for owner in nobody "$(id -u)"; do
    offset=0
    if [[ $owner == nobody ]]; then offset=1; fi
    for pair in tcp:18445:20445 udp:19000:20000; do
        IFS=: read -r proto source target <<< "$pair"
        sudo iptables -t nat -A OUTPUT -p "$proto" -d 198.18.0.1 --dport "$source" \
          -m owner --uid-owner "$owner" -j DNAT --to-destination "198.18.0.1:$((target+offset))"
    done
done
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=fixture.local' \
  -addext 'subjectAltName=DNS:fixture.local,IP:198.18.0.1,DNS:*.shop.ab.test' \
  -keyout "$lab/key.pem" -out "$lab/ca.pem" 2>/dev/null
sudo python3 "$harness/server.py" "$lab" > "$proof/receipts.jsonl" &
install -m 755 "$client"/app/libs/{test-fixture,xray-fixture} "$gateway/"
sudo chown nobody "$gateway"
sudo -u nobody "$gateway/test-fixture" "$gateway/fixture.json" "$gateway/xray-fixture" > "$lab/gateway.log" 2>&1 &
for _ in {1..45}; do
    if [[ -f "$lab/up" ]] && sudo test -s "$gateway/fixture.json"; then break; fi
    sleep 1
done
test -f "$lab/up"
sudo cat "$gateway/fixture.json" | jq -c --rawfile ca "$lab/ca.pem" '.ca=$ca' > "$lab/config.json"
test -s "$lab/config.json"
# Independent path calibration for identical HTTPS and UDP IP:port tuples.
for marker in physical tunnel; do
    command=()
    if [[ $marker == tunnel ]]; then command=(sudo -u nobody); fi
    "${command[@]}" python3 - "$marker" "$(cat "$lab/ca.pem")" <<'PY'
import socket,ssl,sys,http.client
side=sys.argv[1]
key="check-"+side
context=ssl.create_default_context(cadata=sys.argv[2])
c=http.client.HTTPSConnection('198.18.0.1',18445,timeout=4,context=context)
c.request('GET','/r/'+key)
assert c.getresponse().read().decode()==side+'-'+key
with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
    sock.settimeout(4)
    sock.sendto(key.encode(),('198.18.0.1',19000))
    assert sock.recv(80).decode()==side+'-'+key
print('calibrated TCP + UDP',side)
PY
done
api=34
sdkmanager 'platform-tools' 'emulator' "system-images;android-$api;google_apis;x86_64" >/dev/null
sudo chmod 666 /dev/kvm
# Share the repository's pinned boot procedure, without its separate upgrade,
# signing, UI and benchmark workflows. Direct DNS goes only to the lab stub.
sed -n '/^echo no | avdmanager/,/^adb shell wm dismiss-keyguard/p' client/android/test-emulator.sh \
    | sed 's/^emulator -avd pvn /emulator -avd pvn -dns-server 127.0.0.1 /' > "$lab/boot.sh"
grep -q 'dns-server 127.0.0.1' "$lab/boot.sh"
source "$lab/boot.sh"
adb shell settings put global private_dns_mode off
adb shell svc wifi enable
adb shell svc data disable
adb install -r "$client/app/build/outputs/apk/debug/app-debug.apk"
adb install -r "$client/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk"
adb install -r "$client/probe/build/outputs/apk/debug/probe-debug.apk"
adb install -r "$client/probeSolo/build/outputs/apk/debug/probeSolo-debug.apk"
adb shell appops set dev.personalvpn.client ACTIVATE_VPN allow
adb shell pm grant dev.personalvpn.client android.permission.POST_NOTIFICATIONS
fixture=$(base64 -w 0 "$lab/config.json")
timeout 780 "$adb_binary" shell am instrument -w -r -e fixture "$fixture" -e refversion "$REFVERSION" \
    -e class dev.personalvpn.client.BypassTest dev.personalvpn.client.test/androidx.test.runner.AndroidJUnitRunner \
    | tee "$lab/instrumentation.log"
grep -Eq '^OK \(1 test\)' "$lab/instrumentation.log"
