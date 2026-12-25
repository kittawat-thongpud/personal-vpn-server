using System;
using System.ComponentModel;
using System.Linq;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;

namespace PersonalVpn;

internal static class TunProxyCheck
{
    internal static string Read()
    {
        try
        {
            var settings=WindowsProxy.Read();
            return Classify(settings,()=>IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners());
        }
        catch(Exception e) when(e is Win32Exception or InvalidOperationException or NotSupportedException or System.Security.SecurityException)
        {
            return "ProxyUnknown";
        }
    }

    internal static string Classify(ProxySnapshot settings,Func<IPEndPoint[]> listeners)
    {
        if ((settings.Flags & 4)!=0) return "ProxyAutoConfig";
        if ((settings.Flags & 2)==0) return "ProxyOff";
        IPEndPoint[]? active=null;
        foreach(string part in settings.Server.Split(';',StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            int sep=part.IndexOf('=');
            if(sep>=0 && !part[..sep].Equals("http",StringComparison.OrdinalIgnoreCase) &&
                !part[..sep].Equals("https",StringComparison.OrdinalIgnoreCase)) continue;
            string endpoint=part[(sep+1)..].Trim();
            if(!IPEndPoint.TryParse(endpoint,out var target) || target.Port==0 || !IPAddress.IsLoopback(target.Address)) continue;
            active??=listeners();
            if(!active.Any(x=>x.Port==target.Port && (x.Address.Equals(target.Address) ||
                x.Address.Equals(IPAddress.IPv6Any) ||
                x.Address.Equals(IPAddress.Any) && target.AddressFamily==AddressFamily.InterNetwork)))
                return "ProxyListenerMissing";
        }
        return active==null ? "ProxyManual" : "ProxyListening";
    }
}
