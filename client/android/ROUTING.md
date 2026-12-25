# Android routing · Peregrine 1.0.3

Read the [shared routing order](../../ROUTING.md). Android VpnService owns the VPN interface. Configure apps by installed package rather than executable path. Android routes by UID. For a shared UID the strictest action wins across the group in order Block, TunnelOnly, Tunnel, Bypass. Review the entire group before bulk changes.

**Automatic Bypass** uses `addDisallowedApplication` only for a resolved, unique app UID when lockdown, DNS Shield, IPv6 restrictions and site enforcement allow exclusion. A site default of Tunnel or Block can itself require capture. Active Site Block or Site Tunnel rules prevent OS exclusion. A shared or uncertain UID stays captured. Inspector reports `bypass_mode=os_excluded` or `bypass_mode=policy_direct` with the reason. Direct inside the core still passes through TUN.

Changing the exclusion set can require a replacement capture. Verify the applied status after the change. If permission or establishment fails, review the retained policy and resolve the error before depending on the requested action. TunnelOnly requires a live OS VPN. For shutdown and retry see [Android recovery](RECOVERY.md).

## Review saved exceptions

Open **Settings → App Tunnel** for the installed list. Red rows identify missing or disabled apps, duplicate rules and conflicting actions for one UID. Tap **Review** to isolate these rows, then open the details button. Reinstall a missing package or choose **Use default** to remove its exception. For a shared UID, select the group and choose one action. Edits take effect on the next connection or **Apply & reconnect**. Reviewing the list never deletes a saved rule.
