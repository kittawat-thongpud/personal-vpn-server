using System;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using System.Text.RegularExpressions;

namespace PersonalVpn;

// The caller supplies matched app actions for the verified owner(s). Neither a
// profile nor an executable name can mark a socket as an internal control.
internal sealed record SiteIR(string Id, string Pattern, RouteAction Action);
internal sealed record PolicyIR(RouteAction[] Apps, SiteIR[] Sites, RouteAction? AppDefault,
    RouteAction? SiteDefault, bool ServerV6, bool Shield)
{
    internal sealed record Decision(RouteAction Action, string Reason, string Winner, string Dns, BypassMode? Mode);

    static int Match(string target, string pattern)
    {
        var p = pattern.ToLowerInvariant().TrimEnd('.');
        if (IPAddress.TryParse(target, out var ip))
        {
            if (p.EndsWith(".*", StringComparison.Ordinal))
            {
                var octets = p.Split('.');
                int n = Array.IndexOf(octets, "*");
                if (octets.Length != 4 || octets.Skip(n).Any(x => x != "*")) throw new FormatException();
                p = string.Join(".", octets.Select(x => x == "*" ? "0" : x)) + "/" + (8 * n);
            }
            var parts = p.Split('/');
            if (!IPAddress.TryParse(parts[0], out var network) || network.AddressFamily != ip.AddressFamily) return -1;
            if (parts.Length == 1) return ip.Equals(network) ? ip.GetAddressBytes().Length * 8 + 1 : -1;
            if (parts.Length != 2) throw new FormatException();
            int bits = int.Parse(parts[1], System.Globalization.CultureInfo.InvariantCulture);
            return new System.Net.IPNetwork(network, bits).Contains(ip) ? bits : -1;
        }
        var name = target.ToLowerInvariant().TrimEnd('.');
        bool wildcard = p.StartsWith("*.", StringComparison.Ordinal);
        if (wildcard) p = p.Substring(2);
        if (name == p) return wildcard ? -1 : p.Length * 2 + 1;
        return name.EndsWith("." + p, StringComparison.Ordinal) ? p.Length * 2 : -1;
    }

    internal Decision Decide(string target, bool verifiedControl = false, bool android = false, bool uniqueOwner = false)
    {
        Decision Emit(RouteAction a, string why, string id)
        {
            bool exclude = android && uniqueOwner && !Shield && why == "app" && Apps.Length == 1 &&
                Sites.All(s => s.Action == RouteAction.Bypass) && SiteDefault is null or RouteAction.Bypass;
            BypassMode? mode = a != RouteAction.Bypass ? null : exclude ? BypassMode.os_excluded : BypassMode.policy_direct;
            return new(a, why, id, a == RouteAction.Block ? "refused" : a == RouteAction.Bypass ? "direct" : "tunnel", mode);
        }
        if (verifiedControl) return new(RouteAction.Bypass, "control", "internal", "none", BypassMode.os_excluded);
        if (!ServerV6 && IPAddress.TryParse(target, out var ip) && ip.GetAddressBytes().Length == 16)
            return Emit(RouteAction.Block, "ipv6_disabled", "server");
        var hits = Sites.Select(s => (s, score: Match(target, s.Pattern))).Where(t => t.score >= 0)
            .OrderByDescending(t => t.score).ThenBy(t => t.s.Action).ThenBy(t => t.s.Id, StringComparer.Ordinal)
            .Select(t => t.s).ToArray();
        RouteAction? app = Apps.Length == 0 ? null : Apps.Min();
        foreach (var hard in new[] { RouteAction.Block, RouteAction.TunnelOnly })
        {
            if (app == hard) return Emit(hard, "app", "app");
            if (hits.FirstOrDefault(s => s.Action == hard) is SiteIR hit) return Emit(hard, "site", hit.Id);
        }
        if (app.HasValue) return Emit(app.Value, "app", "app");
        if (hits.Length > 0) return Emit(hits[0].Action, "site", hits[0].Id);
        if (AppDefault.HasValue) return Emit(AppDefault.Value, "default", "app_default");
        return Emit(SiteDefault ?? RouteAction.Tunnel, "default", SiteDefault.HasValue ? "site_default" : "implicit");
    }
}
