# Android routing · Peregrine 1.0.4

Read the [shared routing order](../../ROUTING.md). Android VpnService owns the VPN interface. Configure apps by installed package rather than executable path. Android routes by UID. For a shared UID the strictest action wins across the group in order Block, TunnelOnly, Tunnel, Bypass. Review the entire group before bulk changes.

**Automatic Bypass** uses `addDisallowedApplication` only for a resolved, unique app UID when lockdown, DNS Shield, IPv6 restrictions and site enforcement allow exclusion. A site default of Tunnel or Block can itself require capture. Active Site Block or Site Tunnel rules prevent OS exclusion. A shared or uncertain UID stays captured. Inspector reports `bypass_mode=os_excluded` or `bypass_mode=policy_direct` with the reason. Direct inside the core still passes through TUN.

Changing the exclusion set can require a replacement capture. Verify the applied status after the change. If permission or establishment fails, review the retained policy and resolve the error before depending on the requested action. TunnelOnly requires a live OS VPN. For shutdown and retry see [Android recovery](RECOVERY.md).

## Wi-Fi sign-in

For a network that requires sign-in, add the login address to **Site Tunnel** with **Bypass**. Check for an overriding app rule. While the VPN waits for sign-in, only eligible Bypass traffic can use the direct path. Tunnel Only and Block still apply. A matching private IP uses Wi-Fi when available even if mobile data is active.

Open **Settings → Inspector → Routes** to review the applied rules and network. An IP address needs no DNS lookup. Eligible public domains may retry through VPN DNS when the local resolver cannot find the name. Some sites may still reject a request if DNS and web traffic use different regions.

## Review saved exceptions

Open **Settings → App Tunnel** for the installed list. Red rows identify missing or disabled apps, duplicate rules and conflicting actions for one UID. Tap **Review** to isolate these rows, then open the details button. Reinstall a missing package or choose **Use default** to remove its exception. For a shared UID, select the group and choose one action. Edits take effect on the next connection or **Apply & reconnect**. Reviewing the list never deletes a saved rule.
