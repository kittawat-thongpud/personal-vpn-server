#!/usr/bin/env bash
set -euo pipefail
[[ $RUNNER_ENVIRONMENT == github-hosted ]]
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"
export ANDROID_USER_HOME="$RUNNER_TEMP/lab-android"
export ANDROID_EMULATOR_HOME="$ANDROID_USER_HOME" ANDROID_AVD_HOME="$ANDROID_USER_HOME/avd"
mkdir -p "$ANDROID_AVD_HOME"
adb_binary="$ANDROID_HOME/platform-tools/adb"
adb() { timeout 90 "$adb_binary" "$@"; }
api=34
sdkmanager 'platform-tools' 'emulator' "system-images;android-$api;google_apis;x86_64" >/dev/null
sudo chmod 666 /dev/kvm
sudo ip -6 addr add 2001:db8:ab::1/128 dev lo
python3 -m http.server 18989 --bind 2001:db8:ab::1 --directory "$ANDROID_AVD_HOME" >/dev/null 2>&1 &
echo open > "$RUNNER_TEMP/ap"
python3 tests/android_compat/portal.py "$RUNNER_TEMP/ap" &
trap 'timeout 8 "$adb_binary" emu kill || true' EXIT
sed -n '/^echo no | avdmanager/,/^adb shell wm dismiss-keyguard/p' client/android/test-emulator.sh > "$RUNNER_TEMP/boot.sh"
source "$RUNNER_TEMP/boot.sh"
adb shell settings put global private_dns_mode off
adb shell settings put global captive_portal_mode 1
adb shell settings put global captive_portal_use_https 0
adb shell settings put global captive_portal_http_url http://10.0.2.2:18181/check
adb shell settings put global captive_portal_https_url https://10.0.2.2:18182/check
adb shell settings put global captive_portal_fallback_url http://10.0.2.2:18181/check
adb shell settings put global mobile_data_always_on 1
adb shell svc data disable
for mode in portal unvalidated open; do
    echo "== $mode"
    echo "$mode" > "$RUNNER_TEMP/ap"
    adb shell svc wifi disable
    sleep 3
    adb shell svc wifi enable
    sleep 15
    adb shell dumpsys connectivity | grep -E 'NetworkAgentInfo.*WIFI|Transports: WIFI|Active default network:' | cut -c1-560 | head -8 || true
    adb shell ip -6 address show dev wlan0 || true
    adb shell ip -6 route show table all | grep wlan0 | head || true
    adb shell 'echo -e "HEAD / HTTP/1.0\r\n\r\n" | toybox nc -w 3 2001:db8:ab::1 18989' | head -1 || true
done
adb shell svc data enable
sleep 9
adb shell dumpsys connectivity | grep -E 'NetworkAgentInfo.*(WIFI|CELLULAR)|Transports: (WIFI|CELLULAR)|Active default network:' | cut -c1-560 | head -10 || true
adb shell dumpsys network_stack | grep -iE 'PROBE_HTTP|10.0.2.2:18181' | tail -16 || true
