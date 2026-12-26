#!/bin/bash
# Native builds and disposable gateway fixtures run on Actions only.
set -euo pipefail
[[ "${RUNNER_ENVIRONMENT:-}" == github-hosted && $(uname -m) == x86_64 ]]
repo=$PWD
out="$repo/build/linux"
mkdir -p "$out"
revision=$(python3 -c 'import json;print(json.load(open("spec/contracts.json"))["sing_box_revision"])')
git clone --filter=blob:none --no-checkout https://github.com/SagerNet/sing-box.git "$RUNNER_TEMP/linux-core"
cd "$RUNNER_TEMP/linux-core"
git checkout --detach "$revision"
test "$(git rev-parse HEAD)" = "$revision"
python3 "$repo/core/singbox/check_patch.py"
export CGO_ENABLED=0 GOOS=linux GOARCH=amd64
flags=(-trimpath -ldflags='-s -w -checklinkname=0' -tags 'with_gvisor,with_quic,with_utls')
go build "${flags[@]}" -o "$out/sing-box" ./cmd/sing-box
"$out/sing-box" version
cp LICENSE "$out/LICENSE-sing-box"
echo "$revision" > "$out/CORE-SOURCE"
mkdir -p cmd/pvn-fixture
# Issue the synthetic origin certificate for the actual test destination.
# Jammy's curl resolves --connect-to differently across SOCKS and CONNECT.
sed 's/net.ParseIP("10.0.2.2"),net.ParseIP("127.0.0.1")/net.ParseIP("198.18.0.1"),net.ParseIP("127.0.0.1")/' "$repo/client/android/test-fixture/main.go" > cmd/pvn-fixture/main.go
grep -F 'IPAddresses:[]net.IP{net.ParseIP("198.18.0.1")' cmd/pvn-fixture/main.go >/dev/null
go build "${flags[@]}" -o "$out/fixture" ./cmd/pvn-fixture
cd "$out"
curl --fail --location --retry 3 -o xray.zip https://github.com/XTLS/Xray-core/releases/download/v26.10.31/Xray-linux-64.zip
echo 'e4bd9119f50ae7c41658b1abd0679ae06f98bd864a2907ff33f2f2cf7081b214  xray.zip' | sha256sum -c -
unzip -p xray.zip xray > xray
chmod +x xray
