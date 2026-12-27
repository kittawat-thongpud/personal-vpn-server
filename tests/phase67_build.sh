#!/usr/bin/env bash
# Stage a 384 KiB option only in the disposable build workspace. Preserve the
# original 6.5 preparation, tests, profiles and hashes for historical reruns.
set -euo pipefail
test "$RUNNER_ENVIRONMENT" = github-hosted
test "$GITHUB_ACTIONS" = true
test -d "$RUNNER_TEMP"
git clone --quiet --depth=1 --branch app/v2.13.0 https://github.com/HyNetworks/hysteria.git "$RUNNER_TEMP/hy"
fixture="$RUNNER_TEMP/profile"
cp -R server/staging "$fixture"
sed -i '/case "f512":/i\	case "f384":\n		return baselineListener, 384 * 1024, nil' "$fixture/budget_linux.go"
sed -i '/"control": {425984, 0}/i\		"f384": {425984, 393216},' "$fixture/budget_linux_test.go"
python3 "$fixture/prepare.py" "$RUNNER_TEMP/hy"
python3 tests/phase67_stage.py "$RUNNER_TEMP/hy"
export GOWORK=off CGO_ENABLED=0
(cd "$RUNNER_TEMP/hy/core" && go test -mod=readonly ./receivebudget)
root=$PWD
(cd "$RUNNER_TEMP/hy/app" && go build -mod=readonly -trimpath -ldflags='-s -w' -o "$root/.cache/phase5-hy" .)
sha256sum .cache/phase5-hy
