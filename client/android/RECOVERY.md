# Android recovery · Peregrine 1.0.7

1. For a stalled connection tap **Cancel** during Preparing, Connecting, Verifying or Reconnecting. Check for Paused with protection retained. **Retry** starts another attempt. **Disconnect** ends the VPN session.
2. After a Wi-Fi or mobile-data change, inspect the new network generation and latest health result. Old-generation results cannot confirm a new path. With no usable network, waiting can be expected. A verified VPN can stay Connected when Android's validation service is unreachable.
3. For repeated Degraded events inspect the last probe stage. Hysteria 2 needs UDP. REALITY needs TCP. A failed check alone cannot distinguish filtering, poor reception or host failure. Open **Diagnose** only when you consent to a direct test outside the VPN. See the [shared recovery guide](../../RECOVERY.md).
4. To keep the session active, go Home without swiping away the task. For unexpected shutdowns check **Settings → Apps → Personal VPN → Battery**. On Samsung also check **Battery → Background usage limits** for sleeping or deep sleeping apps. Names vary by OS version. Enable notifications for ongoing controls. Manual-only recommendations cannot verify every vendor setting.
5. Removing the task requests disconnect. Force-stop, revoked permission and another VPN taking over end app-managed capture. Confirm the status in Android VPN settings if the process disappeared. Reopen, review permission and reconnect before relying on [app locks](ROUTING.md).

## Smart recovery in 1.0.6

After a monitor failure, fresh tunnel receive activity within the 15-second window can recover a previously verified session on the same network generation. The counter baseline is taken after the checks. Direct traffic cannot qualify. A capture failure, rejected credentials or cancellation prevents that recovery. The first eligible retry can open a fresh verification stream on the live core. A persistent failure follows the bounded retry and transport replacement policy. A direct path for Wi-Fi sign-in still requires an applicable Bypass rule. On an unvalidated link with Bypass, the live-stream retry leaves one check available after the browser finishes signing in.

A transient network failure starts a 30-minute window with retries every 30 seconds. If the sign-in page grants access silently, the next protected check can resume the session on the same Wi-Fi. A new validation event can wake it sooner. Automatic attempts stop when the window expires. Use Retry or wait for connectivity to return. Cancel keeps the session paused even if the network changes.

The login policy stays active during retry waits. If the transport has to be rebuilt, TUN stays in place while the core restarts. Inspector exports include the network generation, transport, validation and wake trigger. No Wi-Fi name or device address is required.

When mobile data already carries a verified VPN, adding Wi-Fi that still needs validation keeps that connection alive. Eligible private login requests can reach Wi-Fi separately. The VPN can move when Android validates Wi-Fi, the mobile link disappears, or the active path fails its checks. Mobile data may continue to be used if Wi-Fi remains unvalidated.

## Wi-Fi return in 1.0.7

Android may report an address, a route, portal clearance and validation in any order. The client keeps the working mobile connection while the sign-in network is incomplete. A single available Wi-Fi with an address, a default route, validation and no captive portal can replace mobile even if mobile verification finished later. The current tunnel is checked again on the new link. An OS validation change alone on the selected Wi-Fi does not interrupt a working VPN.

If that Wi-Fi recently failed, the client rechecks the latest radio state after its 30-second cooldown. It tries the rejected path once per ready period to avoid switching in a loop. Cancel and Disconnect cancel the pending check. This check reads Android network state and does not request a public test outside the VPN.

Settings → Inspector → Routes shows both radio states. Link DNS identifies the interface providing resolvers to the routing plan. Each rule shows which resolver policy applies. A successful private login socket can use a different radio from the VPN. Safe export records radio states, binding results and handover reasons without interface names, IP addresses, Wi-Fi names or app names.
