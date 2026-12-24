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
        var direct = route["rules"]!.AsArray().Where(x => (string?)x?["outbound"]=="direct").ToArray();
        if(direct.Length==0) throw new InvalidOperationException("Missing Bypass test route");
        foreach(var bypass in direct) bypass!["override_address"] = "127.0.0.1";
        // A second sink gives the app-family test positive proof of which
        // outbound the real process router selected, even for equal basenames.
        if(direct.Length>1)
        {
            config["outbounds"]!.AsArray().Add(new JsonObject { ["type"]="direct", ["tag"]="lab-tunnel-sink" });
            foreach(var rule in route["rules"]!.AsArray().Where(x=>(string?)x?["outbound"]=="tunnel" && x?["process_path_regex"]!=null))
            {
                rule!["outbound"]="lab-tunnel-sink";
                rule["override_address"]="127.0.0.2";
            }
        }
        // Only this CI destination is served via the verified core exception.
        // A separate .test suffix targets the non-TUN mock resolver directly.
        config["dns"] = new JsonObject {
            ["servers"]=new JsonArray(new JsonObject { ["type"]="udp", ["tag"]="remote-dns", ["server"]="127.0.0.53" }),
            ["final"]="remote-dns"
        };
    }
}
