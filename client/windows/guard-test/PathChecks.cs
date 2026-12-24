using System.IO;
using PersonalVpn;
using System.Net;
using System.Text.Json.Nodes;
using System.Net.NetworkInformation;

internal static class PathChecks
{
    internal static void Run()
    {
        if(Backend.HealthStage("outbound","ttfb",0)!="outbound · ttfb" ||
           Backend.HealthStage("capture","",503)!="capture · HTTP 503" ||
           Backend.HealthStage("capture","endpoint_dns",0)!=null ||
           Backend.HealthStage("outbound","untrusted",0)!=null)
            throw new InvalidDataException("Probe stage classification");
        var fixture=new ServerProfile { Hysteria="""{"server":"192.0.2.1:443","tls":{"sni":"fixture.test"},"auth":"lab"}""" };
        var config=new Settings { CaptureMode="TUN", Profiles=[fixture],SelectedId=fixture.Id,Sites=new() { Mode="Tunnel" } };
        var policy=config.Sites;
        policy.Entries.Add(new() { Kind="Domain", Value="lan,local,ts.net,example.test", Action="Bypass" });
        var magic=IPAddress.Parse("100.100.100.100");
        var lan=IPAddress.Parse("192.168.7.1");
        var zt=IPAddress.Parse("10.46.136.125");
        uint mesh=6;
        var paths=new LocalPaths([
            new("Ethernet","lan",8,lan,"192.168.7.0/24",false),
            new("Ethernet","lan",8,lan,null,true),
            new("Wi-Fi","lan",3,lan,"192.168.7.0/24",false),
            new("ZeroTier","zerotier",7,zt,"10.46.136.0/24",false),
            new("Tailscale","tailscale",6,magic,"100.100.100.100/32",true)
        ], ip => ip.Equals(magic) ? mesh : ip.Equals(zt) ? 7u : 8u);
        JsonObject Compile(int count)
        {
            var plan=PeregrinePlan.Compile(config,paths,out var exclusions,out var direct);
            if (!direct || exclusions.Length!=count || exclusions.Any(p=>p.Index==3) ||
                plan["inbounds"]![0]!["route_exclude_address"]!.AsArray().Count!=count+1)
                throw new InvalidDataException("Incorrect active exclusions");
            return plan["dns"]!.AsObject();
        }
        static void Need(JsonObject doc, string host,string expected)
        {
            // Preserve rule order and reject unsupported selectors. A health
            // host is exact, while split DNS uses a label-delimited suffix.
            var row=doc["rules"]!.AsArray().First(x=>{
                if(x!["domain"] is JsonArray names) return names.Any(y=>host==(string)y!);
                if(x["domain_suffix"] is JsonArray suffixes) return suffixes.Any(y=>
                    host==(string)y! || host.EndsWith("."+(string)y!,StringComparison.Ordinal));
                throw new InvalidDataException("Missing DNS selector");
            });
            if ((string?)(row!["server"] ?? row["rcode"])!=expected)
                throw new InvalidDataException($"Wrong DNS target for {host}");
        }
        var normal=Compile(3);
        Need(normal,"api.ipify.org","remote-dns");
        Need(normal,"icanhazip.com","remote-dns");
        Need(normal,"box.ts.net","magic-dns");
        Need(normal,"printer.lan","lan-dns");
        Need(normal,"home.local","lan-dns");
        Need(normal,"example.test","direct-dns");
        if (!normal["servers"]!.AsArray().Any(x=>(string?)x!["server"]=="100.100.100.100" &&
            (string?)x["bind_interface"]=="Tailscale")) throw new InvalidDataException("Unbound MagicDNS");
        config.MeshDirect=false;
        Compile(1);
        config.MeshDirect=true;
        config.LanDirect=false;
        Compile(2);
        config.LanDirect=true;
        config.DnsShield=true;
        var shield=Compile(0);
        Need(shield,"ads.doubleclick.net","REFUSED");
        Need(shield,"example.test","remote-dns");
        if(policy.Entries.Count!=1 || shield["servers"]!.AsArray().Count!=1) throw new InvalidDataException("Shield bypassed policy");
        config.DnsShield=false;
        mesh=8;
        Need(Compile(2),"box.ts.net","REFUSED");
        policy.Entries.Add(new() { Kind="Domain", Value="private.lan", Action="Tunnel" });
        policy.Entries.Add(new() { Kind="Domain", Value="secure.lan", Action="TunnelOnly" });
        policy.Entries.Add(new() { Kind="Domain", Value="blocked.lan", Action="Block" });
        var strict=Compile(0);
        Need(strict,"private.lan","remote-dns");
        Need(strict,"secure.lan","remote-dns");
        Need(strict,"blocked.lan","REFUSED");
        config.Apps.Mode="Tunnel";
        config.Apps.Entries.Add(new() { Kind="App",Value=Environment.ProcessPath!,Action="TunnelOnly" });
        var locked=Compile(0);
        Need(locked,"example.test","remote-dns");
        if (locked["servers"]!.AsArray().Count!=1) throw new InvalidDataException("DNS broker lost protection");
        var sink=NetworkInterface.GetAllNetworkInterfaces().Single(n=>n.Name=="PvnLabSink").GetIPProperties();
        if (TunSupport.BestInterfaceIndex(IPAddress.Parse("10.226.171.42"))!=sink.GetIPv4Properties().Index ||
            TunSupport.BestInterfaceIndex(IPAddress.Parse("2001:db8:1::42"))!=sink.GetIPv6Properties().Index)
            throw new InvalidDataException("Non-TUN host routes changed");
        Console.WriteLine("P2-10/16 split DNS, bound resolvers, route movement and real non-TUN host routes verified");
    }
}
