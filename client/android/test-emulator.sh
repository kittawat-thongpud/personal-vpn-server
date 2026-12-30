#!/usr/bin/env bash
set -euo pipefail
project=$(cd "$(dirname "$0")" && pwd)
api="${ANDROID_TEST_API:-34}"
[[ "$api" == 34 || "$api" == 37.0 ]]
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"
export ANDROID_USER_HOME="$RUNNER_TEMP/pvn-android-user"
export ANDROID_EMULATOR_HOME="$ANDROID_USER_HOME"
export ANDROID_AVD_HOME="$ANDROID_USER_HOME/avd"
adb_binary="$ANDROID_HOME/platform-tools/adb"
# Device operations and crash-log collection must not wait for a dead emulator.
adb() { timeout 90 "$adb_binary" "$@"; }
mkdir -p "$ANDROID_AVD_HOME"
# The emulator needs only its two Linux gateways and debug/test APKs. Free the
# redundant native build inputs/Windows probes and release APK in this job's
# checkout. The signed release is retained in the source-scoped app cache.
rm -f -- "$project/app/libs/personalvpn.aar" "$project/app/libs/reality-probe.exe" "$project/app/libs/health-probe.exe"
df -h "$RUNNER_TEMP"
sdkmanager 'platform-tools' 'emulator' "system-images;android-$api;google_apis;x86_64" >/dev/null
sudo chmod 666 /dev/kvm
sudo ip address add 198.18.0.1/32 dev lo
printf '198.18.0.1 fixture.local\n' | sudo tee -a /etc/hosts >/dev/null
chmod +x "$project/app/libs/test-fixture" "$project/app/libs/xray-fixture"
"$project/app/libs/test-fixture" "$RUNNER_TEMP/fixture.json" "$project/app/libs/xray-fixture" > "$RUNNER_TEMP/fixture.log" 2>&1 &
fixture_pid=$!
trap 'mkdir -p "$project/app/build/emulator"; timeout 10 "$adb_binary" logcat -d -t 2000 > "$project/app/build/emulator/logcat.txt" 2>/dev/null || true; timeout 10 "$adb_binary" shell dumpsys activity exit-info dev.personalvpn.client > "$project/app/build/emulator/exit-info.txt" 2>/dev/null || true; kill "$fixture_pid" 2>/dev/null || true; timeout 10 "$adb_binary" emu kill 2>/dev/null || true' EXIT
for _ in $(seq 1 30); do test -f "$RUNNER_TEMP/fixture.json" && break; sleep 1; done
test -f "$RUNNER_TEMP/fixture.json"
echo no | avdmanager create avd --force --name pvn --path "$ANDROID_AVD_HOME/pvn.avd" --package "system-images;android-$api;google_apis;x86_64" --device pixel_6
test -f "$ANDROID_AVD_HOME/pvn.avd/config.ini"
# Bound userdata to 3 GiB rather than the device template's 7+ GiB default.
python3 - "$ANDROID_AVD_HOME/pvn.avd/config.ini" <<'AVD_SIZE'
from pathlib import Path
import sys
p = Path(sys.argv[1])
lines = [line for line in p.read_text().splitlines() if not line.startswith('disk.dataPartition.size=')]
p.write_text('\n'.join(lines + ['disk.dataPartition.size=3G']) + '\n')
AVD_SIZE
# Keep the manager and the emulator on the same explicit task-local AVD index.
printf 'avd.ini.encoding=UTF-8\npath=%s\ntarget=android-%s\n' "$ANDROID_AVD_HOME/pvn.avd" "$api" > "$ANDROID_AVD_HOME/pvn.ini"
memory=2048
if [ "$api" = 37.0 ]; then memory=3072; fi
emulator -avd pvn -no-window -no-audio -no-boot-anim -no-snapshot -no-metrics -gpu swiftshader -memory "$memory" -partition-size 3072 > "$RUNNER_TEMP/emulator.log" 2>&1 &
emulator_pid=$!
sleep 2
if ! kill -0 "$emulator_pid" 2>/dev/null || grep -q 'FATAL' "$RUNNER_TEMP/emulator.log"; then cat "$RUNNER_TEMP/emulator.log"; exit 1; fi
timeout 180 "$adb_binary" wait-for-device
boot_deadline=$((SECONDS + 180))
while ((SECONDS < boot_deadline)); do
  if ! kill -0 "$emulator_pid" 2>/dev/null || grep -q 'FATAL' "$RUNNER_TEMP/emulator.log"; then cat "$RUNNER_TEMP/emulator.log"; exit 1; fi
  test "$(timeout 10 "$adb_binary" shell getprop sys.boot_completed | tr -d '\r')" = 1 && break
  sleep 2
done
test "$(adb shell getprop sys.boot_completed | tr -d '\r')" = 1
test "$(adb shell getprop ro.build.version.sdk | tr -d '\r')" = "${api%%.*}"
printf 'Emulator qualification API: %s\n' "$api"
adb shell settings put global window_animation_scale 0
adb shell settings put global transition_animation_scale 0
adb shell settings put global animator_duration_scale 0
# Network-recovery scenarios outlast the emulator's screen timeout. Keep the
# isolated UI-test device awake; screen-off recovery is separate acceptance.
adb shell svc power stayon true
adb shell input keyevent KEYCODE_WAKEUP
adb shell wm dismiss-keyguard
baseline_version=
case "${CLIENT_VERSION:-}" in
  1.0.0|1.0.0-dev.*|1.0.1|1.0.1-dev.*|1.0.2|1.0.2-dev.*|1.0.3|1.0.3-dev.*|1.0.4|1.0.4-dev.*|1.0.4-rc.*|1.0.5|1.0.5-rc.[1-9]|1.0.6|1.0.7|1.0.7-rc.[12])
    baseline_version=0.9.8
    baseline_sha256=3b14c0859ea637ad681ae83b57749d91c51f1abee23325cc4d9725b4b3c63bb4
    target_version_code=$(PYTHONPATH="$project/../release" python3 -c 'import publish,sys;print(publish.version_code(sys.argv[1]))' "$CLIENT_VERSION")
    ;;
  0.9.7)
    baseline_version=0.9.6
    baseline_sha256=a7b0b9538a287a25adfe048057329e8820629026e474333c2e17713af46b1e9d
    target_version_code=90700
    ;;
  0.9.8)
    baseline_version=0.9.7
    baseline_sha256=90a9a33ca4bddb1f4eec3e0a03b0f3c713ae4456c86c51c731b19b45137ea8b9
    target_version_code=90800
    ;;
esac
if [[ "$api" == 34 && -n "$baseline_version" ]]; then
  baseline="$RUNNER_TEMP/PersonalVPN-Android-$baseline_version.apk"
  gh release download "client-v$baseline_version" --repo "$GITHUB_REPOSITORY" --pattern "$(basename "$baseline")" --dir "$RUNNER_TEMP"
  printf '%s  %s\n' "$baseline_sha256" "$baseline" | sha256sum -c -
  package=dev.personalvpn.client
  adb install "$baseline"
  adb shell pm grant "$package" android.permission.POST_NOTIFICATIONS
  installed_before="$(adb shell dumpsys package "$package" | awk '/firstInstallTime=/{print; exit}')"
  test -n "$installed_before"
  if [[ $baseline_version == 0.9.8 ]]; then
    adb shell dumpsys package "$package" | grep -F 'versionCode=90800 '
    python3 "$project/../../scripts/ci/android-upgrade.py" seed
    if adb install -r "$project/app/build/outputs/apk/debug/app-debug.apk" > "$RUNNER_TEMP/denied" 2>&1; then
      echo "Wrong signing key replaced the installed application" >&2
      exit 1
    fi
    grep -F INSTALL_FAILED_UPDATE_INCOMPATIBLE "$RUNNER_TEMP/denied"
  fi
  if [[ $CLIENT_VERSION == 1.0.[1-7]* ]]; then
    previous=PersonalVPN-Android-1.0.0.apk
    gh release download client-v1.0.0 --repo "$GITHUB_REPOSITORY" --pattern "$previous" --dir "$RUNNER_TEMP"
    printf '%s  %s\n' fc63b9bb0f92da20bce5849df9fd99f82492f4acb783cad2a5bbbd498ecc220b "$RUNNER_TEMP/$previous" | sha256sum -c -
    adb install -r "$RUNNER_TEMP/$previous"
    adb shell dumpsys package "$package" | grep -F 'versionCode=1000000 '
    adb shell am start -W -n "$package/.MainActivity" -a dev.personalvpn.TEST_HOME | grep -F 'Status: ok'
    python3 "$project/../../scripts/ci/android-upgrade.py" verify
    adb shell am force-stop "$package"
    echo "Verified signed intermediate version 1.0.0"
  fi
  if [[ $CLIENT_VERSION == 1.0.[2-7]* ]]; then
    previous=PersonalVPN-Android-1.0.1.apk
    gh release download client-v1.0.1 --repo "$GITHUB_REPOSITORY" --pattern "$previous" --dir "$RUNNER_TEMP"
    printf '%s  %s\n' c9bd80579240ac841e8920cb97b0059a4afd735e25652e4342a14fa9c1857552 "$RUNNER_TEMP/$previous" | sha256sum -c -
    adb install -r "$RUNNER_TEMP/$previous"
    adb shell dumpsys package "$package" | grep -F 'versionCode=1000100 '
    adb shell am start -W -n "$package/.MainActivity" -a dev.personalvpn.TEST_HOME | grep -F 'Status: ok'
    python3 "$project/../../scripts/ci/android-upgrade.py" verify
    adb shell am force-stop "$package"
    echo "Verified signed intermediate version 1.0.1"
  fi
  if [[ $CLIENT_VERSION == 1.0.[34567]* ]]; then
    previous=PersonalVPN-Android-1.0.2.apk
    gh release download client-v1.0.2 --repo "$GITHUB_REPOSITORY" --pattern "$previous" --dir "$RUNNER_TEMP"
    printf '%s  %s\n' c8466f60d482273952b1ce76f9fbaa274fc58c3a22ab68ca6bffa64f05100e7d "$RUNNER_TEMP/$previous" | sha256sum -c -
    adb install -r "$RUNNER_TEMP/$previous"
    adb shell dumpsys package "$package" | grep -F 'versionCode=1000200 '
    adb shell am start -W -n "$package/.MainActivity" -a dev.personalvpn.TEST_HOME | grep -F 'Status: ok'
    python3 "$project/../../scripts/ci/android-upgrade.py" verify
    adb shell am force-stop "$package"
    echo "Verified signed intermediate version 1.0.2"
  fi
  if [[ $CLIENT_VERSION == 1.0.[4567]* ]]; then
    previous=PersonalVPN-Android-1.0.3.apk
    gh release download client-v1.0.3 --repo "$GITHUB_REPOSITORY" --pattern "$previous" --dir "$RUNNER_TEMP"
    printf '%s  %s\n' fd86863a4e20aef826a22d241705e155445c9d1d2731622f6017dadbec3ba509 "$RUNNER_TEMP/$previous" | sha256sum -c -
    adb install -r "$RUNNER_TEMP/$previous"
    adb shell dumpsys package "$package" | grep -F 'versionCode=1000300 '
    adb shell am start -W -n "$package/.MainActivity" -a dev.personalvpn.TEST_HOME | grep -F 'Status: ok'
    python3 "$project/../../scripts/ci/android-upgrade.py" verify
    adb shell am force-stop "$package"
    echo "Verified signed intermediate version 1.0.3"
  fi
  if [[ $CLIENT_VERSION == 1.0.[567]* ]]; then
    previous=PersonalVPN-Android-1.0.4.apk
    gh release download client-v1.0.4 --repo "$GITHUB_REPOSITORY" --pattern "$previous" --dir "$RUNNER_TEMP"
    printf '%s  %s\n' c5306148405c5ece7deb097e8db32fbfc581c85b4dca0ffbb7d6b5a95bb4f576 "$RUNNER_TEMP/$previous" | sha256sum -c -
    adb install -r "$RUNNER_TEMP/$previous"
    adb shell dumpsys package "$package" | grep -F 'versionCode=1000400 '
    adb shell am start -W -n "$package/.MainActivity" -a dev.personalvpn.TEST_HOME | grep -F 'Status: ok'
    python3 "$project/../../scripts/ci/android-upgrade.py" verify
    adb shell am force-stop "$package"
    echo "Verified signed intermediate version 1.0.4"
  fi
  verify_upgrade() {
    local package_after
    adb install -r "$project/app/build/outputs/apk/release/app-release.apk"
    package_after="$(adb shell dumpsys package "$package")"
    grep -F "versionCode=$target_version_code " <<< "$package_after"
    grep -F "versionName=$CLIENT_VERSION" <<< "$package_after"
    grep -F "$installed_before" <<< "$package_after"
    grep -F 'android.permission.POST_NOTIFICATIONS: granted=true' <<< "$package_after"
    adb shell am start -W -n "$package/.MainActivity" -a dev.personalvpn.TEST_HOME | grep -F 'Status: ok'
    if [[ $baseline_version == 0.9.8 ]]; then python3 "$project/../../scripts/ci/android-upgrade.py" verify; fi
    adb shell pidof "$package"
    echo "Signed Android $1 → $CLIENT_VERSION upgrade retained install identity and notification permission"
  }
  verify_upgrade "$baseline_version"
  adb uninstall "$package"
  if [[ $CLIENT_VERSION == 1.0.4 ]]; then
    # Exercise a second upgrade path without skipping the direct stable-to-stable test.
    previous=PersonalVPN-Android-1.0.4-rc.1.apk
    gh release download client-v1.0.4-rc.1 --repo "$GITHUB_REPOSITORY" --pattern "$previous" --dir "$RUNNER_TEMP"
    printf '%s  %s\n' 747ab9d40c92e7030a6e5bcf393914310264c30b1c2d7046abb00b884706de35 "$RUNNER_TEMP/$previous" | sha256sum -c -
    adb install "$baseline"
    adb shell pm grant "$package" android.permission.POST_NOTIFICATIONS
    python3 "$project/../../scripts/ci/android-upgrade.py" seed
    adb install -r "$RUNNER_TEMP/$previous"
    adb shell dumpsys package "$package" | grep -F 'versionCode=1000391 '
    installed_before="$(adb shell dumpsys package "$package" | awk '/firstInstallTime=/{print; exit}')"
    test -n "$installed_before"
    adb shell am start -W -n "$package/.MainActivity" -a dev.personalvpn.TEST_HOME | grep -F 'Status: ok'
    python3 "$project/../../scripts/ci/android-upgrade.py" verify
    adb shell am force-stop "$package"
    verify_upgrade 1.0.4-rc.1
    adb uninstall "$package"
  fi

  if [[ $CLIENT_VERSION == 1.0.5 ]]; then
    # Exercise a second upgrade path without skipping the direct stable-to-stable test.
    previous=PersonalVPN-Android-1.0.5-rc.1.apk
    gh release download client-v1.0.5-rc.1 --repo "$GITHUB_REPOSITORY" --pattern "$previous" --dir "$RUNNER_TEMP"
    printf '%s  %s\n' 1157febd76641571ec6e8606604a3c9da2fa5046804ebc343688cc733bce24d4 "$RUNNER_TEMP/$previous" | sha256sum -c -
    adb install "$baseline"
    adb shell pm grant "$package" android.permission.POST_NOTIFICATIONS
    python3 "$project/../../scripts/ci/android-upgrade.py" seed
    adb install -r "$RUNNER_TEMP/$previous"
    adb shell dumpsys package "$package" | grep -F 'versionCode=1000491 '
    installed_before="$(adb shell dumpsys package "$package" | awk '/firstInstallTime=/{print; exit}')"
    test -n "$installed_before"
    adb shell am start -W -n "$package/.MainActivity" -a dev.personalvpn.TEST_HOME | grep -F 'Status: ok'
    python3 "$project/../../scripts/ci/android-upgrade.py" verify
    adb shell am force-stop "$package"
    verify_upgrade 1.0.5-rc.1
    adb uninstall "$package"
  fi
  if [[ $CLIENT_VERSION == 1.0.[67] || $CLIENT_VERSION == 1.0.7-rc.[12] ]]; then
    # Exercise a second upgrade path without skipping the direct stable-to-stable test.
    previous=PersonalVPN-Android-1.0.5.apk
    gh release download client-v1.0.5 --repo "$GITHUB_REPOSITORY" --pattern "$previous" --dir "$RUNNER_TEMP"
    printf '%s  %s\n' e2431a67b2b8a3a25430d7d361c5e473866ccf008b55e5bebb7d75d4853ebdb2 "$RUNNER_TEMP/$previous" | sha256sum -c -
    adb install "$baseline"
    adb shell pm grant "$package" android.permission.POST_NOTIFICATIONS
    python3 "$project/../../scripts/ci/android-upgrade.py" seed
    adb install -r "$RUNNER_TEMP/$previous"
    adb shell dumpsys package "$package" | grep -F 'versionCode=1000500 '
    installed_before="$(adb shell dumpsys package "$package" | awk '/firstInstallTime=/{print; exit}')"
    test -n "$installed_before"
    adb shell am start -W -n "$package/.MainActivity" -a dev.personalvpn.TEST_HOME | grep -F 'Status: ok'
    python3 "$project/../../scripts/ci/android-upgrade.py" verify
    adb shell am force-stop "$package"
    verify_upgrade 1.0.5
    adb uninstall "$package"
  fi
  if [[ $CLIENT_VERSION == 1.0.7 || $CLIENT_VERSION == 1.0.7-rc.[12] ]]; then
    # Exercise a second upgrade path without skipping the direct stable-to-stable test.
    previous=PersonalVPN-Android-1.0.6.apk
    gh release download client-v1.0.6 --repo "$GITHUB_REPOSITORY" --pattern "$previous" --dir "$RUNNER_TEMP"
    printf '%s  %s\n' 3f88ff25de177e6aaef63f149c4484259ae7fd9d393a04ed4fc3befc553f1c3d "$RUNNER_TEMP/$previous" | sha256sum -c -
    adb install "$baseline"
    adb shell pm grant "$package" android.permission.POST_NOTIFICATIONS
    python3 "$project/../../scripts/ci/android-upgrade.py" seed
    adb install -r "$RUNNER_TEMP/$previous"
    adb shell dumpsys package "$package" | grep -F 'versionCode=1000600 '
    installed_before="$(adb shell dumpsys package "$package" | awk '/firstInstallTime=/{print; exit}')"
    test -n "$installed_before"
    adb shell am start -W -n "$package/.MainActivity" -a dev.personalvpn.TEST_HOME | grep -F 'Status: ok'
    python3 "$project/../../scripts/ci/android-upgrade.py" verify
    adb shell am force-stop "$package"
    verify_upgrade 1.0.6
    adb uninstall "$package"
  fi
  if [[ $CLIENT_VERSION == 1.0.7-rc.2 ]]; then
    # Actual upgrade from the signed campus pilot on the same device.
    previous=PersonalVPN-Android-1.0.7-rc.1.apk
    gh release download client-v1.0.7-rc.1 --repo "$GITHUB_REPOSITORY" --pattern "$previous" --dir "$RUNNER_TEMP"
    printf '%s  %s\n' e77ffaefea735f34dc51e9751805d4ca3593b37dc7ddb465a225ccfe305aa64c "$RUNNER_TEMP/$previous" | sha256sum -c -
    adb install "$baseline"
    adb shell pm grant "$package" android.permission.POST_NOTIFICATIONS
    python3 "$project/../../scripts/ci/android-upgrade.py" seed
    adb install -r "$RUNNER_TEMP/$previous"
    adb shell dumpsys package "$package" | grep -F 'versionCode=1000691 '
    installed_before="$(adb shell dumpsys package "$package" | awk '/firstInstallTime=/{print; exit}')"
    test -n "$installed_before"
    adb shell am start -W -n "$package/.MainActivity" -a dev.personalvpn.TEST_HOME | grep -F 'Status: ok'
    python3 "$project/../../scripts/ci/android-upgrade.py" verify
    adb shell am force-stop "$package"
    verify_upgrade 1.0.7-rc.1
    adb uninstall "$package"
  fi
fi
# The debug integration suite uses a separate signing identity.
rm -f -- "$project/app/build/outputs/apk/release/app-release.apk"
adb install -r "$project/app/build/outputs/apk/debug/app-debug.apk"
adb install -r "$project/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk"
adb install -r "$project/probe/build/outputs/apk/debug/probe-debug.apk"
adb install -r "$project/probeSolo/build/outputs/apk/debug/probeSolo-debug.apk"
adb install -r "$project/probeAlias/build/outputs/apk/debug/probeAlias-debug.apk"
adb shell appops set dev.personalvpn.client ACTIVATE_VPN allow
adb shell pm grant dev.personalvpn.client android.permission.POST_NOTIFICATIONS
fixture=$(base64 -w 0 "$RUNNER_TEMP/fixture.json")
mkdir -p "$project/app/build/emulator"
adb reverse tcp:18446 tcp:18445
instrument_status=0
# Preserve the full original 570 s suite allowance and separately budget
# 420 s for F1-F6 real timers, gateway faults and one-shot diagnosis,
# plus 120 s for the live stream and paused retries before transport rebuild.
timeout "$((570+420+120))" "$adb_binary" shell am instrument -w -r -e fixture "$fixture" dev.personalvpn.client.test/androidx.test.runner.AndroidJUnitRunner | tee "$project/app/build/emulator/result.txt" || instrument_status=$?
# The test-only recovery progress is written to Android's System.out log.
# Preserve it in the job log even when optional report storage is unavailable.
adb logcat -d -s System.out:I AndroidRuntime:E '*:S' | tail -n 120
if ! grep -Eq '^OK \([0-9]+ tests?\)' "$project/app/build/emulator/result.txt"; then instrument_status=1; fi
for name in click-{Hysteria2,REALITY}-{Preparing,Connecting,Verifying,Reconnecting} app-tunnel site-tunnel home-ui home-large-font home-200-font home-tablet home-pending protocol-options background-guidance background-issues background-once; do
  destination="$project/app/build/emulator/$name.png"
  if ! adb exec-out run-as dev.personalvpn.client cat "files/$name.png" > "$destination"; then
    rm -f "$destination"
  elif ! head -c 8 "$destination" | cmp -s - <(printf '\x89PNG\r\n\x1a\n'); then
    rm -f "$destination"
  fi
done
adb shell am start -W -n dev.personalvpn.client/.MainActivity
sleep 2
adb exec-out screencap -p > "$project/app/build/emulator/home.png"
adb logcat -d -t 300 > "$project/app/build/emulator/logcat.txt"
exit "$instrument_status"
