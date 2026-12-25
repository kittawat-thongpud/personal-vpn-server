using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text.Json;
using PersonalVpn;

internal static class UplinkChecks
{
    internal static async Task Run()
    {
        using var doc=JsonDocument.Parse(await Console.In.ReadToEndAsync());
        var input=doc.RootElement;
        string Field(string name) => input.GetProperty(name).GetString()!;
        var host=Field("host");
        int port=input.GetProperty("port").GetInt32();
        var protocol=Field("protocol");
        var row=PhysicalNetwork.Rows().Single(x=>x.Value.Family==2 && x.Value.Connected!=0 &&
            x.Nic.GetIPProperties().UnicastAddresses.Any(a=>a.Address.ToString()==host));
        Guid nic=Guid.Parse(row.Nic.Id);
        var original=row.Value;
        var profile=new ServerProfile { Name="Uplink-Transport" };
        if (protocol=="REALITY")
        {
            var peer=new {address=host,port,users=new[]{new {id=Field("uuid")}}};
            var realitySettings=new {serverName="fixture.local",publicKey=Field("publicKey"),shortId="0123456789abcdef"};
            profile.Xray=JsonSerializer.Serialize(new {outbounds=new[]{new {protocol="vless",
                settings=new {vnext=new[]{peer}},streamSettings=new {network="raw",security="reality",realitySettings}}}});
        }
        else profile.Hysteria=JsonSerializer.Serialize(new {server=host+":"+port,auth=Field("auth"),
            tls=new {sni="fixture.local",pinSHA256=Field("pin")}});
        var settings=new Settings { Protocol=protocol,CaptureMode="TUN",Profiles=[profile],SelectedId=profile.Id };
        settings.Apps.Mode="Tunnel";
        Guid session=Guid.NewGuid();
        Task<SessionReply> Command(string op) =>
            SessionChannel.Call(new(op,session,op=="connect"?settings:null),CancellationToken.None);
        async Task<SessionReply> Wait(string expected)
        {
            var clock=Stopwatch.StartNew();
            while(true)
            {
                var result=await Command("status");
                if (result.State==expected) return result;
                if (result.State=="ActionRequired" || clock.Elapsed.TotalSeconds>32)
                    throw new InvalidOperationException($"{protocol} {result.State} {result.Reason} waiting for {expected}");
                await Task.Delay(100);
            }
        }
        PhysicalNetwork.Row Read() => PhysicalNetwork.Read(nic,2) ?? throw new IOException("Missing test interface");
        void Check(byte forwarding,byte weak)
        {
            var live=Read();
            if (live.Forwarding!=forwarding || live.WeakHostSend!=weak ||
                live.WeakHostReceive!=original.WeakHostReceive || live.Mtu!=original.Mtu ||
                live.Metric!=original.Metric || live.AutomaticMetric!=original.AutomaticMetric ||
                live.DisableDefaultRoutes!=original.DisableDefaultRoutes)
                throw new IOException($"Unexpected interface fields: forwarding={live.Forwarding} weak={live.WeakHostSend}");
        }
        async Task Payload()
        {
            using var stop=new CancellationTokenSource(TimeSpan.FromSeconds(12));
            using var tcp=new TcpClient();
            await tcp.ConnectAsync(IPAddress.Parse("198.18.0.14"),input.GetProperty("target").GetInt32(),stop.Token);
            using var tls=new SslStream(tcp.GetStream(),false,(_,cert,_,_)=>cert!=null &&
                cert.GetCertHashString(HashAlgorithmName.SHA256).Equals(Field("pin"),StringComparison.OrdinalIgnoreCase));
            await tls.AuthenticateAsClientAsync(new SslClientAuthenticationOptions {TargetHost="fixture.local"},stop.Token);
            await tls.WriteAsync("GET /uplink HTTP/1.1\r\nHost: fixture.local\r\nConnection: close\r\n\r\n"u8.ToArray(),stop.Token);
            using var reader=new StreamReader(tls);
            var body=await reader.ReadToEndAsync(stop.Token);
            if(!body.StartsWith("HTTP/1.1 200 ") || !body.EndsWith("\r\n\r\nuplink-ok"))
                throw new IOException("Missing authenticated origin payload");
        }
        var appDir=Directory.CreateTempSubdirectory("pv-uplink-");
        bool started=false;
        try
        {
            var fixture=original;
            fixture.Forwarding=1;
            fixture.WeakHostSend=(byte)(protocol=="REALITY"?1:0);
            PhysicalNetwork.Write(ref fixture);
            Check(1,fixture.WeakHostSend);
            Console.WriteLine($"{protocol}: physical NIC index={original.Index} forwarding=1 weak={fixture.WeakHostSend}");
            await Command("connect"); started=true;
            var active=await Wait("Verifying");
            if(active.LeasedRows<1 || active.CorePid==0 || PhysicalGuard.InstalledCount()<12)
                throw new IOException("Missing service lease, core or WFP");
            Check(0,0);
            await Payload();

            // Exercise a real live edit and the two outcomes of the dialog:
            // rejection keeps this session intact, explicit Disconnect allows
            // a fresh session with the entire installed family protected.
            var proposal=settings.Snapshot();
            string main=Path.Combine(appDir.FullName,"sample.exe");
            File.Copy(Environment.ProcessPath!,main);
            File.Copy(main,Path.Combine(appDir.CreateSubdirectory("bin").FullName,"helper.exe"));
            proposal.Apps.Entries.Add(new(){Kind="App",Value=main,Action="TunnelOnly",IncludeFamily=true});
            AppFamilyMatcher.RefreshInstalledPaths(proposal.Apps,CancellationToken.None);
            AppFamilyMatcher.Prepare(proposal.Apps,CancellationToken.None);
            if(proposal.Apps.Entries.Count!=2) throw new IOException("Missing helper");
            var pending=await SessionChannel.Call(new("connect",session,proposal),CancellationToken.None);
            var unchanged=await Command("status");
            if(!pending.RequiresDisconnect || pending.Reason!="Request rejected" || pending.Session!=session ||
                unchanged.CorePid!=active.CorePid || unchanged.Locks!=active.Locks || unchanged.Generation!=active.Generation)
                throw new IOException("Live edit changed a running session before explicit disconnect");
            await Command("disconnect");
            await Wait("Disconnected"); started=false;
            Check(1,fixture.WeakHostSend);
            session=Guid.NewGuid();
            settings=proposal;
            await Command("connect"); started=true;
            var applied=await Wait("Verifying");
            if(applied.Locks!=2 || applied.LeasedRows<1 || applied.CorePid==0 || PhysicalGuard.InstalledCount()!=36)
                throw new IOException($"Unexpected app family protection: locks={applied.Locks}, filters={PhysicalGuard.InstalledCount()}");
            Console.WriteLine($"PASS {protocol}: pending rules retained, explicit reapply locked parent and nested helper");
            Check(0,0);
            await Command("cancel");
            await Wait("Paused");
            Check(0,0);
            await Command("retry");
            await Wait("Verifying");
            await Payload();
            await Command("disconnect");
            await Wait("Disconnected"); started=false;
            Check(1,fixture.WeakHostSend);
            if(PhysicalNetworkLease.ForService().Count!=0 || PhysicalGuard.InstalledCount()!=0)
                throw new IOException("Service left lease or WFP objects behind");
            Console.WriteLine($"PASS {protocol}: auto_detect_interface=true, Wintun -> authenticated HTTPS, pause/resume, physical flags restored");
        }
        finally
        {
            try { if(started){ await Command("disconnect"); await Wait("Disconnected"); } }
            finally {
                var current=Read();
                current.Forwarding=original.Forwarding; current.WeakHostSend=original.WeakHostSend;
                PhysicalNetwork.Write(ref current);
                Check(original.Forwarding,original.WeakHostSend);
                appDir.Delete(true);
            }
        }
    }
}
