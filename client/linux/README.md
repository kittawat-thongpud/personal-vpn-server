# Personal VPN for Ubuntu · development build

Ubuntu Desktop and CLI on Ubuntu 22.04, 24.04 and 26.04 LTS, amd64. Based on the shared client version. This is a development package and is not part of the stable 1.0.4 release.

## Install

Download the Ubuntu artifact from a trusted Actions run, extract it, and open a terminal in that folder. Compare the checksum with the run before installing.

```bash
sha256sum -c SHA256SUMS.txt
sudo apt install ./personal-vpn_*_amd64.deb
systemctl --user daemon-reload
personal-vpn --version
```

Open **Personal VPN** from Applications or use `personal-vpn gui`. GTK requires `python3-gi` and `gir1.2-gtk-3.0`. Use a regular login with a systemd user manager. Do not run the GUI or CLI with sudo.

## CLI

```bash
personal-vpn import home /path/to/links.txt
personal-vpn list
personal-vpn connect home --protocol reality --mode proxy
personal-vpn status --json
personal-vpn disconnect
personal-vpn connect home --protocol hysteria2 --mode tun
personal-vpn disconnect
personal-vpn remove home
```

You can also import a device's xray.json and hysteria.json together under one name. The app reconstructs its own configuration from credentials. Credentials are saved as private **plaintext** JSON (0600) in ~/.config/personal-vpn/profiles or XDG_CONFIG_HOME. Protect your account, home drive and backups. Do not share exports, credentials or service logs.

## Connection scope

- Local proxy exposes HTTP 127.0.0.1:17890 and SOCKS5 127.0.0.1:17891. Select the proxy in each app and use SOCKS5 hostname resolution (socks5h). Other local accounts can use loopback ports. Desktop proxy settings stay unchanged.
- TUN requests administrator authentication via polkit and affects the whole computer. It uses pvntun0, routing table and priority 17890, IPv4 and IPv6, and sends intercepted port 53 DNS through the VPN. Do not enable over remote administration or alongside other VPNs. Local networks can become unreachable. The endpoint IP must stay reachable on the underlying network.
- Startup checks HTTPS over the selected path. Active status describes a running service after startup verification. There is no continuous Internet monitor. Closing the window leaves the service running. Disconnect before logout, upgrading, or removing with sudo apt remove personal-vpn.
- This build does not implement Tunnel Only, per-app or site rules, a kill switch, or automatic reconnection. Normal networking resumes if the VPN exits. Do not rely on this preview for fail-closed protection. Uninstalling leaves saved profiles in your account.

The bundled sing-box source revision is in /usr/lib/personal-vpn/CORE-SOURCE. See client/linux/build-core.sh and core/singbox/patch.py in the matching project checkout for the reproducible build inputs and /usr/share/doc/personal-vpn/copyright for its license.
