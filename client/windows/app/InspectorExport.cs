using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

namespace PersonalVpn;

// Export only recognized backend telemetry. Never include a caller-supplied
// free-text message, URL, profile, app path, hostname or resolver address.
internal static class InspectorExport
{
    private static readonly HashSet<string> Events = new(
        Enum.GetNames<VpnState>().Select(s => "state." + s.ToLowerInvariant()))
    {
        "backend.diagnose.start", "backend.diagnose.result", "backend.retry", "backend.underlay",
        "backend.health.trace", "backend.inspector.routing", "backend.inspector.policy", "backend.inspector.proxy", "backend.service_unavailable"
    };
    private static readonly HashSet<string> Terms = new(
        Enum.GetNames<ReasonCode>().Concat(Enum.GetNames<ProbeStage>()).Concat(Enum.GetNames<BypassMode>()))
    { "ProxyListenerMissing", "ProxyListening", "ProxyManual", "ProxyOff", "ProxyAutoConfig", "ProxyUnknown",
      "PackageUpdated", "AppPreflightFailed", "PolicyRejected", "DisconnectRequired", "ApplyReconnect", "UnderlayBinding", "SharingActive", "none", "unavailable", "skipped", "outbound", "capture", "explicit_user", "verified_link_route", "policy_rules", "connectivity_unknown" };

    internal static LogEntry Redact(LogEntry entry)
    {
        var fields = new List<string>();
        foreach (Match m in Regex.Matches(entry.Message,
            @"(?:^|\s)(trigger|probe_scope|failed_stage|bypass_mode|reason|endpoint_dns)=(\w+)(?=\s|$)"))
            if (Terms.Contains(m.Groups[2].Value)) fields.Add(m.Value.Trim());
        foreach (Match m in Regex.Matches(entry.Message,
            @"(?:^|\s)(generation|http_status|retries|locks|updated|leased_rows|elapsed_ms|duration_ms|os_event_to_observer_ms)=([0-9]{1,7})(?=\s|$)"))
            fields.Add(m.Value.Trim());
        foreach (Match m in Regex.Matches(entry.Message,
            """(?:\{|,)"(dns|dial|tls|ttfb|body)":([0-9]{1,7})(?=[,}])"""))
            fields.Add(m.Groups[1].Value + "_ms=" + m.Groups[2].Value);
        return new(entry.Time, entry.Level is "WARN" or "ERROR" ? entry.Level : "INFO",
            Events.Contains(entry.Event) ? entry.Event : "backend.event", string.Join(" ", fields));
    }
}
