#!/usr/bin/env bash
# Only builds an opt-in candidate. The image pins and deployment are untouched.
set -euo pipefail
root=$(pwd)
dst=$1
rev=ca8fbd874fd6ca82413948de6dc5924405e103e1
git clone --quiet --depth=1 --branch app/v2.13.0 https://github.com/HyNetworks/hysteria.git "$dst"
test "$(git -C "$dst" rev-parse HEAD)" = "$rev"
python3 server/staging/prepare.py "$dst"
export CGO_ENABLED=0 GOWORK=off
(cd "$dst/core" && go test -mod=readonly ./receivebudget)
mkdir -p "$root/.cache"
(cd "$dst/app" && go build -mod=readonly -trimpath -ldflags='-s -w' -o "$root/.cache/phase5-hy" .)
sha256sum "$root/.cache/phase5-hy"
