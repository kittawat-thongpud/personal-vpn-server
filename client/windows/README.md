# Personal VPN for Windows · Peregrine 1.0.2

## Install and import

1. Use Windows 10 build 19041 or newer. Check the SHA256SUMS entry for `PersonalVPN-Setup-<version>-x64.exe` or `PersonalVPN-Setup-<version>-x86.exe` against your installer. Select the architecture that matches the OS.
2. Choose **Disconnect & exit** in the notification area before updating. Approve elevation for setup. Keep the same PersonalVPN installation directory across versions. Setup installs `PersonalVpnService`. The desktop app runs as the signed-in user (`asInvoker`).
3. In **Profiles → Import profile**, select the device export directory containing xray.json or hysteria.json. Use a literal server IP. A TLS name can remain in its own field. Save and select the server. Protect the folder even after importing.
4. On Home choose Proxy or TUN, confirm the change, select a protocol and press Connect. Check the applied profile, state and cause. Apply pending edits before relying on a new route.

## What Windows controls

Proxy uses the current user's WinINet settings. The default loopback ports are HTTP 17890 and SOCKS 17891. Only proxy-aware software follows them. App Tunnel is unavailable in Proxy. Switch to TUN before adding TunnelOnly. Active TunnelOnly rules prevent switching back to Proxy.

TUN uses Wintun with MTU 1400. A LocalSystem service controls the adapter, sing-box and WFP. A restricted named pipe connects the desktop to the service. The service does not impersonate the user to edit the proxy. Per-app Bypass uses `policy_direct`. Only eligible network prefixes use `os_excluded`. See [Routing](../../ROUTING.md) in the matching source tree.

**Cancel** stops the pending attempt and retains protection in Paused. **Disconnect** releases the session. Closing the window hides it in the tray. Left-click to reopen. Right-click once to open the menu, move away without closing it, then choose one command or dismiss with Escape or an outside click. **Disconnect & exit** closes the desktop and releases the session. An idle installed service is expected.

## Review app rules

Open **Settings → App Tunnel**. A red **!** marks a missing file or a rule that needs attention. Select the red name or the pencil to see what to fix. Use **Choose another .exe** if an app moved. For overlapping helper rules, match the actions or turn off **Include installed helpers** for the parent. Reopen App Tunnel to recheck after reinstalling an app.

A missing ordinary exception remains saved. A missing Tunnel Only app or helper root prevents applying the new policy. The current connection stays in place. When **Apply & reconnect** requires a disconnect, confirming releases the current locks until protection resumes.

## Network adapter preparation

For TUN, the service checks active Ethernet and Wi-Fi interfaces before launching the core. If needed it temporarily disables IP forwarding and weak-host sending. It records the original fields in the protected service registry, keeps them through Pause and recovery, and restores them on Disconnect. If sharing is active or cannot be checked, inspect the warning and disconnect. Do not disable other VPN adapters to work around the warning. Proxy does not acquire this lease.

## Recovery

See [Recovery](../../RECOVERY.md) in the source tree. During an active protected TUN session the service applies outbound app and DNS filters. These survive a core or service crash in the running filtering engine. They have no boot persistence. Do not assume protection after a reboot. Use **Inspector** to check the applied connection before using sensitive apps. Diagnose requires consent to test the physical network. Disconnect before uninstalling from Windows installed apps.
