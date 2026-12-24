// Included only in the hosted fixture build. Keep Actions control traffic off
// the lab TUN. Leave process matching, WFP and the real Wintun stack enabled.
using System;
using System.Linq;
using System.Text.Json.Nodes;
namespace PersonalVpn;
internal static class LabNetwork
{
    internal static void LimitToTestNetwork(JsonObject config)
    {
        config["log"]!["level"]="info";
        var tun = config["inbounds"]![0]!;
        if ((string?)tun["type"]=="mixed") return;
        tun.AsObject().Remove("route_exclude_address");
        tun["route_address"] = new JsonArray("198.18.0.0/24");
        var route = config["route"]!;
        route["auto_detect_interface"] = false;
        var bypass = route["rules"]!.AsArray().Single(x => (string?)x?["outbound"]=="direct")!;
        bypass["override_address"] = "127.0.0.1";
        // Only this CI destination is served via the verified core exception.
        // A separate .test suffix targets the non-TUN mock resolver directly.
        config["dns"] = new JsonObject {
            ["servers"]=new JsonArray(new JsonObject { ["type"]="udp", ["tag"]="remote-dns", ["server"]="127.0.0.53" }),
            ["final"]="remote-dns"
        };
    }
}
