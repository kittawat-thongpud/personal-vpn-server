// Included only in the hosted fixture build. Keep Actions control traffic off
// the lab TUN. Leave process matching, WFP and the real Wintun stack enabled.
using System;
using System.Linq;
using System.Text.Json.Nodes;
namespace PersonalVpn;
internal static class LabNetwork
{
    // Only in the disposable CI binary. The mock gateway receives traffic
    // through the actual Wintun capture, sing-box selector and route rules.
    internal static async System.Threading.Tasks.Task<ReasonCode?> Challenge(System.Threading.CancellationToken stop)
    {
        using var deadline=System.Threading.CancellationTokenSource.CreateLinkedTokenSource(stop);
        deadline.CancelAfter(PeregrineSpec.PROBE_STAGE_TIMEOUT_MS);
        try {
            using var c=new System.Net.Sockets.TcpClient();
            await c.ConnectAsync(System.Net.IPAddress.Parse("198.18.0.12"),18600,deadline.Token);
            var stream=c.GetStream();
            await stream.WriteAsync(new byte[]{1},deadline.Token);
            var response=new byte[1];
            await stream.ReadExactlyAsync(response,deadline.Token);
            return response[0] switch {
                1=>null, 3=>ReasonCode.AuthRejected, 4=>ReasonCode.PinRejected, 5=>ReasonCode.Revoked,
                _=>ReasonCode.ProbeUnavailable
            };
        }
        catch(Exception) { return ReasonCode.ProbeUnavailable; }
    }
    internal static void LimitToTestNetwork(JsonObject config,bool recovery,bool uplink)
    {
        config["log"]!["level"]="info";
        var tun = config["inbounds"]![0]!;
        if ((string?)tun["type"]=="mixed") return;
        tun.AsObject().Remove("route_exclude_address");
        tun["route_address"] = new JsonArray("198.18.0.0/24");
        var route = config["route"]!;
        if (uplink)
        {
            // Keep the real transport and native NIC selection. Redirect only
            // the synthetic HTTPS destination at the far side of the tunnel.
            if ((bool?)route["auto_detect_interface"]!=true) throw new InvalidOperationException("Production auto-detection required");
            route["rules"]!.AsArray().Insert(0,new JsonObject{
                ["ip_cidr"]=new JsonArray("198.18.0.14/32"),["action"]="route",
                ["outbound"]="tunnel",["override_address"]="127.0.0.1"
            });
            return;
        }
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
        if(recovery)
        {
            // No real credentials. A synthetic transport supplies exactly
            // one controlled service. Retain the production tunnel selector.
            config["outbounds"]![0]=new JsonObject { ["tag"]="tunnel", ["type"]="direct" };
            route["rules"]!.AsArray().Insert(0,new JsonObject{
                ["ip_cidr"]=new JsonArray("198.18.0.12/32"), ["port"]=18600, ["action"]="route",
                ["outbound"]="tunnel", ["override_address"]="127.0.0.1"
            });
        }
        // Only this CI destination is served via the verified core exception.
        // A separate .test suffix targets the non-TUN mock resolver directly.
        config["dns"] = new JsonObject {
            ["servers"]=new JsonArray(new JsonObject { ["type"]="udp", ["tag"]="remote-dns", ["server"]="127.0.0.53" }),
            ["final"]="remote-dns"
        };
    }
}
