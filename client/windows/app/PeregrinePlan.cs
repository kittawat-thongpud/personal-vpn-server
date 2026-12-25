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

    public static JsonObject Build(Settings input, LocalPaths paths, out LinkPath[] excluded, out bool policyDirect)
    {
        var config=Compile(input,paths,out excluded,out policyDirect);
#if PEREGRINE_LAB
        LabNetwork.LimitToTestNetwork(config,input.Selected.Name=="Recovery-Faults",input.Selected.Name=="Uplink-Transport");
#endif
        return config;
    }

    internal static JsonObject Compile(Settings input, LocalPaths paths, out LinkPath[] excluded, out bool policyDirect)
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
        bool canSplit = !s.DnsShield && apps.All(e=>e.Action=="Bypass");
        policyDirect = fallback=="Bypass" || apps.Concat(sites).Any(e=>e.Action=="Bypass");
        excluded=paths.Exclusions(s,apps,sites);
        if (tun)
        {
            var exclusions = new JsonArray(ip + (ip.AddressFamily == AddressFamily.InterNetwork ? "/32" : "/128"));
            foreach (var path in excluded)
                if (!exclusions.Any(v=>(string?)v==path.Prefix)) exclusions.Add(path.Prefix);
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
        if(tun)
        {
            rules.Add(new JsonObject{["process_path_regex"]=new JsonArray(TunPlan.PathPattern(Path.Combine(AppContext.BaseDirectory,"cores","sing-box.exe"))),["outbound"]="tunnel"});
            dnsRules.Add(new JsonObject{["domain"]=new JsonArray("api.ipify.org","icanhazip.com"),["server"]="remote-dns"});
        }
        if (!s.AllowIpv6Dns) rules.Add(new JsonObject { ["ip_version"]=6, ["action"]="reject" });

        void DnsRule(string domain, string action)
        {
            var rule=new JsonObject { ["domain_suffix"]=new JsonArray(domain) };
            string? tag=action=="Block" ? null :
                action=="Bypass" && canSplit ? paths.DnsServer(domain,servers) : "remote-dns";
            if (tag==null) { rule["action"]="predefined"; rule["rcode"]="REFUSED"; }
            else rule["server"]=tag;
            dnsRules.Add(rule);
        }
        void AddRule(TunnelException e, string target)
        {
            bool app=e.Kind=="App";
            var rule=new JsonObject {
                [app ? "process_path_regex" : e.Kind=="Domain" ? "domain_suffix" : "ip_cidr"]=new JsonArray(target)
            };
            if(app && e.IncludeFamily && e.Action is "TunnelOnly" or "Block")
            {
                // Also constrain images appearing in this folder after the
                // snapshot when they arrive via TUN, even before attribution.
                var folder=TunPlan.PathPattern(Path.GetDirectoryName(e.Value)!);
                rule["process_path_regex"]=new JsonArray(target,folder[..^1]+@"\\.*\.exe$");
            }
            if (e.Action=="Block") rule["action"]="reject";
            else { rule["action"]="route"; rule["outbound"]=Policy.Tag(e.Action); }
            rules.Add(rule);
            if (e.Kind=="Domain") DnsRule(target,e.Action);
        }
        if(s.DnsShield)
        {
            // Apply before explicit direct exceptions. DNS-only. Do not
            // redirect protected DNS to a new provider or edit site groups.
            foreach(var name in new[]{"doubleclick.net","googlesyndication.com","google-analytics.com","app-measurement.com"})
                DnsRule(name,"Block");
        }
        // A comma-separated group has no single specificity score. Compare
        // individual normalized targets inside each security tier.
        var destinations=sites.SelectMany(e=>SiteTargets.Parse(e.Kind,e.Value)
            .Select(target=>(Entry:e,Target:target,Score:e.Kind=="Domain" ? target.Length :
                System.Net.IPNetwork.Parse(target).PrefixLength))).OrderByDescending(t=>t.Score).ToArray();
        foreach (string[] tier in new[]{new[]{"Block"},new[]{"TunnelOnly"},new[]{"Tunnel","Bypass"}})
        {
            foreach (var e in apps.Where(e=>tier.Contains(e.Action))) AddRule(e,TunPlan.PathPattern(e.Value));
            foreach (var hit in destinations.Where(t=>tier.Contains(t.Entry.Action))) AddRule(hit.Entry,hit.Target);
        }
        if(excluded.Length!=0 && canSplit)
        {
            if(excluded.Any(x=>x.Kind=="tailscale")) DnsRule("ts.net","Bypass");
            if(excluded.Any(x=>x.Kind=="lan"))
                foreach(var name in new[]{"lan","local"}) DnsRule(name,"Bypass");
        }
        string defaultDns="remote-dns";
        if (fallback=="Bypass" && canSplit)
        {
            foreach (var suffix in new[]{"lan","local","ts.net"}) DnsRule(suffix,"Bypass");
            defaultDns=paths.DnsServer("",servers) ?? defaultDns;
        }
        if (fallback == "Block") rules.Add(new JsonObject { ["action"]="reject" });
        var config = new JsonObject {
            ["log"]=new JsonObject { ["level"]="error" },
            ["inbounds"]=new JsonArray(inbound),
            ["outbounds"]=new JsonArray(transport,new JsonObject { ["type"]="direct", ["tag"]="direct" }),
            ["dns"]=new JsonObject { ["servers"]=servers, ["rules"]=dnsRules, ["final"]=defaultDns, ["reverse_mapping"]=true,
                ["strategy"]=s.AllowIpv6Dns ? "prefer_ipv4" : "ipv4_only" },
            ["route"]=new JsonObject { ["rules"]=rules, ["auto_detect_interface"]=tun, ["default_domain_resolver"]="remote-dns",
                ["final"]=fallback=="Block" ? "tunnel" : Policy.Tag(fallback) }
        };
        return config;
    }
}
