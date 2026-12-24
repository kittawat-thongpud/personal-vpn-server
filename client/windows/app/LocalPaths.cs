using System;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Text.Json.Nodes;

namespace PersonalVpn;

// Evidence comes from the up adapter, its assigned prefix and the kernel's
// chosen next hop. A name alone cannot exempt a private or CGNAT range.
internal sealed record LinkPath(string Name, string Kind, uint Index, IPAddress Sample, string? Prefix, bool Dns);
internal sealed class LocalPaths
{
    private readonly LinkPath[] links;
    private readonly Func<IPAddress,uint> best;
    private static readonly IPAddress Magic = IPAddress.Parse("100.100.100.100");
    private static readonly System.Net.IPNetwork[] Local = {
        System.Net.IPNetwork.Parse("10.0.0.0/8"),System.Net.IPNetwork.Parse("192.168.0.0/16"),
        System.Net.IPNetwork.Parse("172.16.0.0/12"),System.Net.IPNetwork.Parse("fc00::/7")
    };
    private static readonly System.Net.IPNetwork Tail = System.Net.IPNetwork.Parse("100.64.0.0/10");

    internal LocalPaths(IEnumerable<LinkPath> candidates, Func<IPAddress,uint> select)
    {
        best=select;
        links=candidates.Where(Active).ToArray();
    }
    internal bool Active(LinkPath link) => link.Index!=0 && best(link.Sample)==link.Index;

    internal static LocalPaths Read(bool ipv6)
    {
        var paths=new List<LinkPath>();
        foreach (var nic in NetworkInterface.GetAllNetworkInterfaces())
        {
            if (nic.OperationalStatus!=OperationalStatus.Up || nic.Name==AdapterService.AdapterName) continue;
            string label=nic.Name+" "+nic.Description;
            string kind=label.Contains("Tailscale",StringComparison.OrdinalIgnoreCase) ? "tailscale" :
                label.Contains("ZeroTier",StringComparison.OrdinalIgnoreCase) ? "zerotier" :
                PhysicalNetwork.IsUnderlay(nic) ? "lan" : "";
            if (kind=="" || !Guid.TryParse(nic.Id,out var id)) continue;
            try
            {
                var ip=nic.GetIPProperties();
                foreach (ushort family in ipv6 ? new ushort[]{2,23} : new ushort[]{2})
                {
                    if (PhysicalNetwork.Read(id,family) is not { Connected:1, Forwarding:0, WeakHostSend:0 } row) continue;
                    var af=(AddressFamily)family;
                    foreach (var unicast in ip.UnicastAddresses.Where(x=>x.Address.AddressFamily==af))
                    {
                        var a=unicast.Address;
                        int bits=unicast.PrefixLength;
                        if (a.IsIPv6LinkLocal || bits<=0 || bits>=a.GetAddressBytes().Length*8) continue;
                        var range=Local.FirstOrDefault(n=>n.Contains(a));
                        if (kind=="tailscale" && Tail.Contains(a)) range=Tail;
                        if (range.PrefixLength==0 || bits<range.PrefixLength) continue;
                        string cidr=SiteTargets.Normalize("IP",a+"/"+bits);
                        byte[] sample=System.Net.IPNetwork.Parse(cidr).BaseAddress.GetAddressBytes();
                        sample[^1]|=1;
                        if (a.Equals(new IPAddress(sample))) sample[^1]^=(byte)(bits==sample.Length*8-1 ? 1 : 3);
                        paths.Add(new(nic.Name,kind,row.Index,new IPAddress(sample),cidr,false));
                    }
                    if (kind=="tailscale" && family==2)
                        paths.Add(new(nic.Name,kind,row.Index,Magic,Magic+"/32",true));
                    foreach (var a in ip.DnsAddresses.Where(a=>a.AddressFamily==af))
                    {
                        if (kind=="tailscale" || IPAddress.IsLoopback(a) || a.IsIPv6LinkLocal || a.Equals(Magic) ||
                            a.Equals(IPAddress.Any) || a.Equals(IPAddress.IPv6Any) || a.ToString()==PhysicalGuard.Resolver) continue;
                        paths.Add(new(nic.Name,kind,row.Index,a,null,true));
                    }
                }
            }
            catch (NetworkInformationException) { /* hot unplug, no exemption */ }
        }
        return new(paths,TunSupport.BestInterfaceIndex);
    }

    internal LinkPath[] Exclusions(Settings settings, TunnelException[] apps, TunnelException[] sites)
    {
        // Per-app selection and domain enforcement require the full TUN.
        if (settings.DnsShield || settings.CaptureMode!="TUN" || settings.Apps.Mode=="Block" || settings.Sites?.Mode=="Block" ||
            apps.Length!=0 || sites.Any(x=>x.Action!="Bypass")) return [];
        return links.Where(x=>x.Prefix!=null && Active(x) && (x.Kind=="lan" ? settings.LanDirect : settings.MeshDirect))
            .DistinctBy(x=>x.Prefix).ToArray();
    }

    internal string? DnsServer(string domain, JsonArray servers)
    {
        bool Suffix(string zone) => domain==zone || domain.EndsWith("."+zone,StringComparison.Ordinal);
        bool mesh=Suffix("ts.net");
        bool local=Suffix("local") || Suffix("lan");
        var link=links.FirstOrDefault(x=>x.Dns && Active(x) &&
            (mesh ? x.Kind=="tailscale" && x.Sample.Equals(Magic) :
             local ? x.Kind!="tailscale" && Local.Any(n=>n.Contains(x.Sample)) : x.Kind=="lan"));
        if (link==null) return null;
        string tag=mesh ? "magic-dns" : local ? "lan-dns" : "direct-dns";
        if (!servers.Any(x=>(string?)x?["tag"]==tag)) servers.Add(new JsonObject {
            ["type"]="udp",["server"]=link.Sample.ToString(),["tag"]=tag,["bind_interface"]=link.Name
        });
        return tag;
    }
}
