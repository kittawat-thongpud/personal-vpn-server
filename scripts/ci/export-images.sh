#!/usr/bin/env bash
set -euo pipefail
arch=$1
version=v$(cat VERSION)
[[ $version == v1.0.5 || ( $version == v1.0.6 && $GITHUB_REF_NAME == codex/smart-recovery-106 ) ]]
test "$RUNNER_ENVIRONMENT" = github-hosted
mkdir images
docker tag personal-vpn/xray:26.10.31 "personal-vpn/xray:$version-$arch"
docker tag personal-vpn/hysteria:2.13.0-pvn384 "personal-vpn/hysteria:$version-$arch"
for svc in xray hysteria; do
  image="personal-vpn/$svc:$version-$arch"
  test "$(docker inspect --type=image -f '{{.Architecture}}' "$image")" = "$arch"
  docker inspect --type=image -f '{{.Id}}' "$image" > "images/$svc.id"
done
docker save "personal-vpn/xray:$version-$arch" "personal-vpn/hysteria:$version-$arch" | gzip -n > "images/images-linux-$arch-$version.tar.gz"
printf '%s\n' "$GITHUB_SHA" > images/source
(cd images && sha256sum *.tar.gz *.id source > SHA256SUMS)
