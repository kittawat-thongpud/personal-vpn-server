#!/usr/bin/env bash
set -euo pipefail
[[ "$GITHUB_EVENT_NAME" == push && ( "$GITHUB_REF" == refs/heads/reforge/v1-peregrine || ( "$GITHUB_REF" == refs/heads/codex/production-105 && "$(cat client/VERSION)" == 1.0.5 ) || ( "$GITHUB_REF" == refs/heads/codex/smart-recovery-106 && "$(cat client/VERSION)" == 1.0.6 ) ) ]]
version=$(cat client/VERSION)
tools="$ANDROID_HOME/build-tools/35.0.0"
input=client/android/app/build/outputs/apk/release/app-release-unsigned.apk
output="android-stage/PersonalVPN-Android-$version.apk"
mkdir -p android-stage
umask 077
store=$(mktemp)
trap 'rm -f "$store"' EXIT
printf '%s' "$STORE_B64" | base64 -d >"$store"
unset STORE_B64
"$tools/zipalign" -P 16 4 "$input" "$RUNNER_TEMP/aligned.apk"
input="$RUNNER_TEMP/aligned.apk"
"$tools/zipalign" -c -P 16 4 "$input"
"$tools/apksigner" sign --v4-signing-enabled false --ks "$store" --ks-type PKCS12 --ks-pass env:STORE_PASS --key-pass env:STORE_PASS --out "$output" "$input"
unset STORE_PASS
"$tools/apksigner" verify --verbose --print-certs "$output" > android-stage/ANDROID-SIGNATURE.txt
test "$(sed -n 's/^Signer #1 certificate SHA-256 digest: //p' android-stage/ANDROID-SIGNATURE.txt)" = f3b001e35be832185f44fa115dccc3033cfbff0b7bb91f2cae819b7608abe896
"$tools/aapt2" dump badging "$output" > "$RUNNER_TEMP/release-badging"
code=$(PYTHONPATH=client/release python3 -c 'import publish,sys;print(publish.version_code(sys.argv[1]))' "$version")
grep -F "package: name='dev.personalvpn.client' versionCode='$code' versionName='$version'" "$RUNNER_TEMP/release-badging"
if grep -q 'application-debuggable' "$RUNNER_TEMP/release-badging"; then exit 1; fi
python3 scripts/ci/abi.py client/android/app/libs/personalvpn.aar "$output"
(cd android-stage && sha256sum *.apk ANDROID-SIGNATURE.txt > SHA256SUMS-android.txt)
