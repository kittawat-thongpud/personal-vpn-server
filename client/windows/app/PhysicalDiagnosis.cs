using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace PersonalVpn;

// A user command, never an input to recovery. Pin each socket to the
// interface carrying the approved endpoint and fail if it disappears.
internal static class PhysicalDiagnosis
{
    internal static async Task<string> Run(string identity,CancellationToken stop)
    {
#if !PEREGRINE_LAB
        var selected=PhysicalNetwork.Rows().FirstOrDefault(x=>x.Value.Family==2 &&
            x.Value.Connected!=0 && identity.StartsWith(x.Nic.Id+"/",StringComparison.OrdinalIgnoreCase));
        if(selected.Nic==null) return "No IPv4 physical interface";
        var source=selected.Nic.GetIPProperties().UnicastAddresses
            .FirstOrDefault(x=>x.Address.AddressFamily==AddressFamily.InterNetwork)?.Address;
        if(source==null) return "No IPv4 source";
#endif
        async Task<string> Check(bool tls)
        {
            string scope=tls ? "physical_path" : "captive_portal";
            try
            {
                stop.ThrowIfCancellationRequested();
                using var socket=new Socket(AddressFamily.InterNetwork,SocketType.Stream,ProtocolType.Tcp);
#if PEREGRINE_LAB
                // Hosted guard tests must never contact the public probe.
                await socket.ConnectAsync(new IPEndPoint(IPAddress.Loopback,tls ? 18601 : 18602),stop);
#else
                socket.SetSocketOption(SocketOptionLevel.IP,(SocketOptionName)31,
                    IPAddress.HostToNetworkOrder(checked((int)selected.Value.Index)));
                socket.Bind(new IPEndPoint(source,0));
                await socket.ConnectAsync(new IPEndPoint(IPAddress.Parse("1.1.1.1"),tls ? 443 : 80),stop);
#endif
                using var stream=new NetworkStream(socket);
                using var secure=tls ? new SslStream(stream,true) : null;
                if(secure!=null)
                    await secure.AuthenticateAsClientAsync(new SslClientAuthenticationOptions {
                        TargetHost="1.1.1.1", AllowRenegotiation=false,
                        CertificateChainPolicy=new X509ChainPolicy { DisableCertificateDownloads=true,
                            RevocationMode=X509RevocationMode.NoCheck }
                    },stop);
                Stream transport=(Stream?)secure ?? stream;
                await transport.WriteAsync("HEAD / HTTP/1.1\r\nHost: 1.1.1.1\r\nConnection: close\r\n\r\n"u8.ToArray(),stop);
                byte[] prefix=new byte[13];
                await transport.ReadExactlyAsync(prefix,stop);
                string header=Encoding.ASCII.GetString(prefix);
                if(!header.StartsWith("HTTP/1.",StringComparison.Ordinal) || header[8]!=' ' || header[12]!=' ' ||
                    !int.TryParse(header.AsSpan(9,3),out int status) || status is <100 or >599) throw new InvalidDataException();
                return $"scope={scope} http_status={status}";
            }
            catch(Exception error) { return $"scope={scope} error={error.GetType().Name}"; }
        }
        return string.Join(" · ",await Task.WhenAll(Check(true),Check(false)));
    }
}
