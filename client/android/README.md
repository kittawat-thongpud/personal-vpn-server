# Personal VPN for Android · Peregrine 1.0.4

Android 10 (API 29) or later is required. `PersonalVPN-Android-<version>.apk` supports arm64-v8a and x86_64.

1. Match the APK hash and certificate fingerprint to the trusted manifest and ANDROID-SIGNATURE.txt. To upgrade from 0.9.8, 1.0.3 or 1.0.4-rc.1, install over the existing app with the same signing identity. Uninstalling can erase profiles and rules. Stop if Android reports a signature mismatch.
2. Open **Profiles**. Use **Import files** with xray.json or hysteria.json, or **Paste links** with private links.txt content. Never post credentials in logs or chat. Replace any legacy hostname endpoint with the server IP before connecting. SNI remains separate.
3. Choose the server and protocol on Home, tap Connect and review Android's VPN permission dialog. Grant notification permission if you want the ongoing controls and traffic rates. Only one VPN can own this Android user profile at a time.
4. Open **Settings → App Tunnel** to search installed apps, select several and choose an action. Tap **Review** to inspect saved exceptions with an issue. Use Site Tunnel for domain or IP groups. Review [Routing](ROUTING.md) before excluding apps.
5. Use **Inspector** for the last confirmed state and cause. Opening the log starts at the latest event. Reading older entries does not enable automatic scrolling. See [Recovery](RECOVERY.md) for Cancel, Disconnect and background settings.

Home shows TCP connection latency to the active server IP even before connecting and while edits are pending. While the app is visible this refreshes every five minutes. Tap the value to refresh, or tap a different profile's latency to check it once. A TCP timeout does not establish that Hysteria 2 over UDP is down.

The VPN uses Android VpnService with MTU 1280. Returning to the launcher leaves the session active. Removing the app task requests shutdown. The widget and notification control the same session. Force-stop and VPN revocation end app-managed protection.
