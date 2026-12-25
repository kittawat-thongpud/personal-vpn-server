# Routing · Peregrine 1.0.2

## Decide a route

Check the applied configuration in Inspector after changing rules. A disabled rule list contributes no exceptions or default. The VPN's own transport needs a path to the configured literal IP. A server with no IPv6 egress cannot carry arbitrary IPv6 traffic.

For captured user traffic, **Block** wins over **TunnelOnly**. Then an explicit app action wins over ordinary site Tunnel or Bypass. With no matching exception use the active app default, then the active site default, then Tunnel. TunnelOnly is an explicit protection rule. Normal Tunnel sends traffic through the VPN without creating that extra lock. An unhealthy tunnel never turns a Tunnel decision into a fallback direct connection.

In **Site Tunnel**, keep entries of the same type together. An IP rule could contain `2.2.2.*,10.46.136.6,2.2.2.2`. A separate domain group could contain `www.example.com,example.org`. Give long groups a name. Review exported site rules before sharing because they can identify private hosts. Importing rules does not provision a server.

## Interpret bypass_mode

- `policy_direct` keeps traffic in the policy engine and uses a direct outbound. The local capture and policy cost remains. In a core restart this path can briefly stall.
- `os_excluded` leaves traffic outside the capture path. The engine cannot inspect those packets or enforce additional site or DNS rules on them.
- Windows uses policy_direct for per-app Bypass. Eligible LAN, ZeroTier and Tailscale prefixes can use OS exclusions. Proxy only covers software using the configured proxy. TunnelOnly requires TUN for OS-level DNS containment. During protected TUN operation the service restricts Windows DNS Client and physical DNS egress while the core handles permitted split DNS.
- [Android app routing](client/android/ROUTING.md) depends on UID ownership and site policy. Inspect the recorded bypass_mode and reason after a policy change.

Read [Recovery](RECOVERY.md) before testing Cancel or switching networks.
