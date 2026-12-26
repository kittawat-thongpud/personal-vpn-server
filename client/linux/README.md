# Personal VPN · Peregrine for Ubuntu

Ubuntu 22.04, 24.04 and 26.04 LTS on amd64. The same development deb contains the CLI, GTK desktop, service and pinned sing-box build. It is separate from stable client 1.0.4. Do not install a development build on a remote-only machine. System TUN and the egress guard affect **all users** and can cut off remote administration.

## Install

Use the artifact matching a successful Ubuntu desktop and CLI workflow run. Extract the archive, compare its checksum with the trusted run and install from that directory.

```bash
sha256sum -c SHA256SUMS.txt
sudo apt install ./personal-vpn_*_amd64.deb
systemctl --user daemon-reload
personal-vpn --version
```

Use a normal login with a systemd user session. Open **Personal VPN** from Applications or run `personal-vpn gui`. If you installed without recommended dependencies, the desktop requires python3-gi, python3-gi-cairo and gir1.2-gtk-3.0. Install gir1.2-ayatanaappindicator3-0.1 and enable the desktop's AppIndicator support to use the tray. When an indicator host is connected the close button hides the window. Otherwise closing the window exits GTK. Both leave an active session running. Reopen the app or use the CLI to disconnect.

## Connect and manage profiles

```bash
personal-vpn import home /path/to/links.txt
personal-vpn list
personal-vpn connect home --protocol reality --mode proxy
personal-vpn status --json
personal-vpn pause
personal-vpn retry
personal-vpn disconnect
personal-vpn latency home
personal-vpn connect home --protocol hysteria2 --mode tun
personal-vpn inspector
personal-vpn disconnect
```

Import the device's xray.json and hysteria.json together under one name or use the exported links. Use `--replace` to replace an existing profile. Use `personal-vpn edit --help` to change IP, port, TLS name and REALITY fingerprint, or **Settings → VPN configure**. A changed IP applies to both protocols. The client only accepts literal server IPs. Hysteria 2 uses the exported pin or normal certificate verification.

Profiles are private plaintext JSON (0600) under ~/.config/personal-vpn/profiles or XDG_CONFIG_HOME. Protect your account, exports and backups. The root launcher validates the request and regenerates the config. Its launch file is truncated after startup. Protected recovery keeps a second private in-memory filesystem copy under /run/personal-vpn-link until the service stops.

## Settings and CLI equivalents

| Desktop control | CLI example | Effect |
| --- | --- | --- |
| VPN configure | `personal-vpn ports 17890 17891 7688` | Local HTTP, SOCKS and upstream HTTP ports |
| GNOME system proxy | `personal-vpn preset system_proxy on` | Opt in to per-user proxy changes. Existing proxy conflicts fail. Only unchanged keys are restored |
| Upstream HTTP | `personal-vpn preset chain_reality on` | Chain REALITY through the local HTTP proxy in Proxy mode only |
| IPv6 DNS | `personal-vpn preset ipv6_dns on` | Allow IPv6 answers with IPv4 preference. IPv4 answers are the default |
| App Tunnel | `personal-vpn apps` | List executables running under this login |
| Choose app | `personal-vpn app add /opt/editor/editor TunnelOnly --helpers` | Include apps in the executable's dedicated folder and subfolders |
| Game Direct | `personal-vpn app add /usr/bin/curl Bypass` | Route this executable directly through the policy engine |
| Site Tunnel | `personal-vpn site add IP '10.184.6.32,2.2.2.*' Bypass --name Campus` | Group IP addresses, CIDRs and trailing IPv4 wildcards |
| Domain exception | `personal-vpn site add Domain 'example.org,example.com' Tunnel` | Match domains and subdomains |
| Defaults | `personal-vpn app default Tunnel` | App and site support Disabled, Tunnel, Bypass and Block |
| Rule maintenance | `personal-vpn site list`, `personal-vpn site remove 1` | Use 1-based positions from list. Both lists support edit |
| Transfer | `personal-vpn site export sites.json`, `personal-vpn site import sites.json` | Shared Windows/Android v1 schema. Import replaces the list. Export requires a new file |
| Routing presets | `personal-vpn preset lan on` | Other toggles include mesh, dns_shield, kill_switch, auto_recover and light |
| Apply changes | `personal-vpn apply --release-locks` | Explicitly disconnect and reconnect. This releases protection during the gap |
| Inspector | `personal-vpn logs`, `personal-vpn logs --export events.json`, `personal-vpn logs --clear` | Bounded recent observations, without device credentials |
| Diagnose | `personal-vpn diagnose --allow-direct` | Explicit physical HTTP test to 1.1.1.1. A protected session refuses this request |
| Cancel | `personal-vpn cancel` | Pause a connecting service. Use retry to resume |

Rules and settings are shared with the desktop. A change is pending until applied. Adding the first rule enables its list with Tunnel as default. Missing executables have a red ! in App Tunnel. Repair missing Tunnel Only targets and helper roots before connecting. A disabled list contributes no active rules. Block exceptions take precedence, followed by app actions, site matches, the app default, the site default and finally Tunnel. Proxy ignores app exceptions and rejects active Tunnel Only or Kill Switch.

## Linux networking and recovery

- Proxy listens on loopback. Use SOCKS5 hostname resolution (socks5h). Other local accounts can use these ports. GNOME settings only affect software that honors them. A TCP server measurement reflects endpoint reachability, not a QUIC handshake. The 60-second graph uses TUN interface counters or systemd proxy unit accounting when available. Proxy accounting can include both loopback and transport traffic.
- TUN requests administrator authorization through polkit. The systemd service owns pvntun0, IPv4 and IPv6 table 17890, priorities 17888–17890 and marked core sockets. Competing network managers, policy routes and other VPNs require a separate compatibility check. Only detected on-link private or existing mesh prefixes can leave the engine as os_excluded. Active policy constraints keep them in policy_direct. Check Inspector for the applied mode.
- DNS on port 53 is captured by TUN. The normal resolver uses DoH through the tunnel. Explicit domain Bypass can use a numeric system resolver when no incompatible app rules, guard or DNS Shield are active. Local suffixes require a matching private resolver. DNS Shield blocks selected tracking suffixes. Application-encrypted DNS, private resolver configurations, containers and traffic forwarded for other machines have different visibility.
- Linux uses executable paths from the socket owner. Snap, Flatpak, interpreters, helper processes and shared executables can identify differently from launcher names. The service has network and process-inspection capabilities for cross-user attribution. Debugging syscalls are restricted. If process attribution is missing with active app rules, the fallback is Tunnel. This is a computer-wide session, intended for a trusted single-user machine.
- Active Tunnel Only or Kill Switch starts a separate runtime nftables guard before TUN. It restricts computer-wide physical output to core traffic and essential address configuration. A paused protected session retains the guard and permits policy_direct while holding VPN transport. A protected service crash uses systemd recovery. The guard remains until explicit Disconnect or reboot. Unprotected TUN has no crash-time egress lock. Do not rely on protection after reboot.
- HTTPS verification runs through the selected tunnel. An uplink change prompts rechecking. Automatic recovery uses bounded retries with jitter. Pause holds the session for manual Retry. If the service cannot start and the guard remains, use `personal-vpn disconnect --mode tun`. For local administrator recovery use `sudo /usr/lib/personal-vpn/pvn-tun stop`. Never flush the system ruleset.
- Disconnect before logout, updating or removing with `sudo apt remove personal-vpn`. Removal leaves the user's profiles. The pinned source revision is in /usr/lib/personal-vpn/CORE-SOURCE. See client/linux/build-core.sh and core/singbox/patch.py for the build inputs and /usr/share/doc/personal-vpn/copyright for the core license.

## Verification boundary

GitHub-hosted native Ubuntu runners install the same amd64 artifact. They exercise synthetic REALITY and Hysteria 2 servers, isolated Linux network namespaces, nftables counters with positive controls, GTK on Xvfb and a memory-backed GNOME proxy configuration. The harness runs the installed privileged launcher using sudo and replaces the health URL and trust anchor for the isolated origin. It does not contact the live VPS. Interactive polkit dialogs, shell tray hosts, native Wayland and roaming on a physical Wi-Fi adapter need desktop smoke testing.
