#!/usr/bin/env bash
# This job receives only already-tested Docker save archives.
set -euo pipefail
version=v1.0.5
prefix="ghcr.io/${GITHUB_REPOSITORY,,}"
mkdir dist
for arch in amd64 arm64; do
  docker load -i "$arch/images-linux-$arch-$version.tar.gz"
  for svc in xray hysteria; do
    ref="personal-vpn/$svc:$version-$arch"
    test "$(docker inspect --type image -f '{{.Id}}' "$ref")" = "$(cat "$arch/$svc.id")"
    test "$(docker inspect --type image -f '{{.Architecture}}' "$ref")" = "$arch"
  done
done
for svc in xray hysteria; do
  image="$prefix/$svc"
  children=()
  for arch in amd64 arm64; do
    ref="$image:sha-$GITHUB_SHA-$arch"
    docker tag "personal-vpn/$svc:$version-$arch" "$ref"
    docker push "$ref"
    children+=("$ref")
  done
  docker buildx imagetools create -t "$image:$version" "${children[@]}"
  digest=$(docker buildx imagetools inspect "$image:$version" | awk '$1=="Digest:" {print $2}')
  [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]
  echo "$digest" > "$svc.digest"
  docker buildx imagetools inspect "$image@$digest" --raw > "$svc.json"
  for arch in amd64 arm64; do
    child=$(jq -er --arg arch "$arch" '[.manifests[]|select(.platform.os=="linux" and .platform.architecture==$arch)]|select(length==1)|.[0].digest' "$svc.json")
    actual=$(docker buildx imagetools inspect "$image@$child" --raw | jq -er '.config.digest')
    test "$actual" = "$(cat "$arch/$svc.id")"
  done
done
cp "amd64/images-linux-amd64-$version.tar.gz" dist/
python3 scripts/release_bundle.py --repository "$GITHUB_REPOSITORY" --version "$version" \
  --xray-digest "$(cat xray.digest)" --hysteria-digest "$(cat hysteria.digest)"
(cd dist && sha256sum -c SHA256SUMS)
