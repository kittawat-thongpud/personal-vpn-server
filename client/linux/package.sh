#!/bin/bash
set -euo pipefail
[[ "${RUNNER_ENVIRONMENT:-}" == github-hosted && $(uname -m) == x86_64 ]]
src=client/linux
native=build/linux
version="$(cat client/VERSION)+ubuntu0~dev.${GITHUB_RUN_ID}.${GITHUB_RUN_ATTEMPT}"
root=$(mktemp -d "$RUNNER_TEMP/peregrine-deb.XXXXXXXX")
lib="$root/usr/lib/personal-vpn"
chmod 755 "$root"
install -d "$root/DEBIAN" "$lib" dist
cat > "$root/DEBIAN/control" <<EOF
Package: personal-vpn
Version: $version
Section: net
Priority: optional
Architecture: amd64
Maintainer: Personal VPN contributors <noreply@users.noreply.github.com>
Depends: python3 (>= 3.10), iproute2, systemd (>= 249), pkexec | policykit-1, ca-certificates, curl, nftables
Recommends: python3-gi, gir1.2-gtk-3.0, python3-gi-cairo, gir1.2-ayatanaappindicator3-0.1
Description: Personal VPN Peregrine for Ubuntu (development)
 CLI and desktop client for REALITY and Hysteria 2 with local proxy and system TUN.
EOF
install -m755 "$src/postinst" "$src/prerm" "$root/DEBIAN/"
install -Dm755 "$src/personal-vpn" "$root/usr/bin/personal-vpn"
install -m755 "$native/sing-box" "$src/pvn-tun" "$src/pvn-runtime" "$lib/"
install -m644 "$src"/*.py "$native/CORE-SOURCE" "$lib/"
echo "$version" > "$lib/VERSION"
install -Dm644 "$src/personal-vpn-tun.service" "$root/usr/lib/systemd/system/personal-vpn-tun.service"
install -Dm644 "$src/personal-vpn-guard.service" "$root/usr/lib/systemd/system/personal-vpn-guard.service"
install -Dm644 "$src/personal-vpn-proxy.service" "$root/usr/lib/systemd/user/personal-vpn-proxy.service"
install -Dm644 "$src/personal-vpn.desktop" "$root/usr/share/applications/personal-vpn.desktop"
install -Dm644 client/windows/app/Assets/personal-vpn.png "$root/usr/share/pixmaps/personal-vpn.png"
install -Dm644 "$native/LICENSE-sing-box" "$root/usr/share/doc/personal-vpn/copyright"
install -m644 "$src/README.md" "$root/usr/share/doc/personal-vpn/"
dpkg-deb --root-owner-group -Zxz -z4 --build "$root" "dist/personal-vpn_${version}_amd64.deb"
(cd dist && sha256sum personal-vpn_*.deb > SHA256SUMS.txt)
