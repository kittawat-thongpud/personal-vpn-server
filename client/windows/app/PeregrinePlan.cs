using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Text.Json.Nodes;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Collections.Generic;

namespace PersonalVpn;

internal static class PeregrinePlan
{
    // Construct from validated typed fields. No client-supplied command,
    // log path, resolver, file path to a certificate, or raw core options.
    internal static JsonObject Transport(Settings s)
    {
        bool reality = s.Protocol == "REALITY";
        var p = ProfileReader.Read(JsonNode.Parse((reality ? s.Selected.Xray : s.Selected.Hysteria)!)!.AsObject(), reality);
        var tls = new JsonObject { ["enabled"] = true };
        var o = new JsonObject { ["tag"] = "tunnel", ["tls"] = tls };
        if (reality)
        {
            var raw = p["outbounds"]![0]!;
            var peer = raw["settings"]!["vnext"]![0]!;
            var auth = raw["streamSettings"]!["realitySettings"]!;
            o["type"] = "vless";
            o["server"] = (string)peer["address"]!;
            o["server_port"] = (int)peer["port"]!;
            o["uuid"] = (string)peer["users"]![0]!["id"]!;
            o["flow"] = "xtls-rprx-vision";
            tls["server_name"] = (string)auth["serverName"]!;
            tls["utls"] = new JsonObject { ["enabled"] = true, ["fingerprint"] = "chrome" };
            tls["reality"] = new JsonObject { ["enabled"] = true, ["public_key"] = (string)auth["password"]!, ["short_id"] = (string)auth["shortId"]! };
        }
        else
        {
            var endpoint = IPEndPoint.Parse((string)p["server"]!);
            o["type"] = "hysteria2"; o["server"] = endpoint.Address.ToString(); o["server_port"] = endpoint.Port;
            o["password"] = (string)p["auth"]!;
            tls["server_name"] = (string)p["tls"]!["sni"]!;
            if ((string?)p["tls"]!["pinSHA256"] is { Length: >0 } pin)
                tls["certificate_sha256"] = new JsonArray(Convert.ToBase64String(Convert.FromHexString(pin.Replace(":", ""))));
            if (p["obfs"] != null)
            {
                string password = (string?)p["obfs"]!["salamander"]?["password"] ?? throw new InvalidDataException("Unsupported obfuscation.");
                o["obfs"] = new JsonObject { ["type"] = "salamander", ["password"] = password };
            }
        }
        return o;
    }

    public static JsonObject Build(Settings input)
    {
        var s = input.Snapshot();
        Policy.Upgrade(s);
        s.Validate();
        bool tun = s.CaptureMode == "TUN";
        var transport = Transport(s);
        var ip = ProfileReader.Literal((string)transport["server"]!);
        var rules = new JsonArray();
        var dnsRules = new JsonArray();
        var servers = new JsonArray(new JsonObject { ["type"]="https", ["tag"]="remote-dns", ["server"]="1.1.1.1", ["path"]="/dns-query", ["detour"]="tunnel" });
        var sites = s.Sites!.Mode == "Disabled" ? Array.Empty<TunnelException>() : s.Sites.Entries.ToArray();
        var apps = tun && s.Apps.Mode != "Disabled" ? s.Apps.Entries.ToArray() : Array.Empty<TunnelException>();
        string fallback = tun && s.Apps.Mode != "Disabled" ? s.Apps.Mode : s.Sites.Mode == "Disabled" ? "Tunnel" : s.Sites.Mode;
        JsonObject inbound;
        var localDns = NetworkInterface.GetAllNetworkInterfaces()
            .Where(n => n.Name != AdapterService.AdapterName && n.OperationalStatus == OperationalStatus.Up &&
                        n.NetworkInterfaceType is NetworkInterfaceType.Ethernet or NetworkInterfaceType.Wireless80211)
            .SelectMany(n => n.GetIPProperties().DnsAddresses)
            .FirstOrDefault(a => a.AddressFamily == AddressFamily.InterNetwork && !IPAddress.IsLoopback(a) && a.ToString() != PhysicalGuard.Resolver);
        if (localDns != null) servers.Add(new JsonObject { ["type"]="udp", ["tag"]="direct-dns", ["server"]=localDns.ToString() });
        if (tun)
        {
            var exclusions = new JsonArray(ip + (ip.AddressFamily == AddressFamily.InterNetwork ? "/32" : "/128"));
            if (apps.Length == 0 && sites.Length == 0 && s.Apps.Mode != "Block" && s.Sites.Mode != "Block")
                foreach (var cidr in TunSupport.MeshPrefixes().Distinct()) exclusions.Add(cidr);
            inbound = new JsonObject {
                ["type"]="tun", ["tag"]="wintun", ["interface_name"]=AdapterService.AdapterName,
                ["address"]=new JsonArray("172.28.255.1/30", "fd26:706e:1::1/126"), ["mtu"]=PeregrineSpec.MTU,
                ["auto_route"]=true, ["dns_mode"]="native", ["dns_address"]=new JsonArray(PhysicalGuard.Resolver),
                ["route_exclude_address"]=exclusions, ["stack"]="gvisor"
            };
        }
        else inbound = new JsonObject { ["type"]="mixed", ["tag"]="proxy", ["listen"]="127.0.0.1", ["listen_port"]=s.HttpPort };
        rules.Add(new JsonObject { ["port"]=53, ["action"]="hijack-dns" });
        rules.Add(new JsonObject { ["action"]="sniff" });
        rules.Add(new JsonObject { ["protocol"]="dns", ["action"]="hijack-dns" });
        if (!s.AllowIpv6Dns) rules.Add(new JsonObject { ["ip_version"]=6, ["action"]="reject" });

        void AddRule(TunnelException e)
        {
            bool app = e.Kind == "App";
            var targets = app ? new[] { TunPlan.PathPattern(e.Value) } : SiteTargets.Parse(e.Kind,e.Value).ToArray();
            var values = new JsonArray(targets.Select(t => (JsonNode?)JsonValue.Create(t)).ToArray());
            var rule = new JsonObject { [app ? "process_path_regex" : e.Kind == "Domain" ? "domain_suffix" : "ip_cidr"] = values };
            if (e.Action == "Block") rule["action"]="reject";
            else { rule["action"]="route"; rule["outbound"]=Policy.Tag(e.Action); }
            rules.Add(rule);
            if (e.Kind != "Domain") return;
            var dns = new JsonObject { ["domain_suffix"]=values.DeepClone() };
            if (e.Action == "Block") { dns["action"]="predefined"; dns["rcode"]="REFUSED"; }
            else
            {
                // OS-brokered lookups have no trustworthy per-app identity.
                dns["server"]=e.Action=="Bypass" && localDns != null && !Policy.RequiresTun(s) ? "direct-dns" : "remote-dns";
            }
            dnsRules.Add(dns);
        }
        foreach (string action in new[]{"Block","TunnelOnly"})
            foreach (var e in apps.Concat(sites).Where(e => e.Action == action)) AddRule(e);
        foreach (var e in apps.Concat(sites.OrderByDescending(x => x.Value.Length)).Where(e => e.Action is "Tunnel" or "Bypass")) AddRule(e);
        if (fallback == "Block") rules.Add(new JsonObject { ["action"]="reject" });
        var config = new JsonObject {
            ["log"]=new JsonObject { ["level"]="error" },
            ["inbounds"]=new JsonArray(inbound),
            ["outbounds"]=new JsonArray(transport,new JsonObject { ["type"]="direct", ["tag"]="direct" }),
            ["dns"]=new JsonObject { ["servers"]=servers, ["rules"]=dnsRules, ["final"]="remote-dns", ["reverse_mapping"]=true,
                ["strategy"]=s.AllowIpv6Dns ? "prefer_ipv4" : "ipv4_only" },
            ["route"]=new JsonObject { ["rules"]=rules, ["auto_detect_interface"]=tun, ["default_domain_resolver"]="remote-dns",
                ["final"]=fallback=="Block" ? "tunnel" : Policy.Tag(fallback) }
        };
#if PEREGRINE_LAB
        LabNetwork.LimitToTestNetwork(config);
#endif
        return config;
    }
}
