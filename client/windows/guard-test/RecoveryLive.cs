using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Windows;
using System.Windows.Threading;
using PersonalVpn;

internal static class RecoveryLive
{
    private static int checks;
    private static int response=1;
    private static async Task Serve(TcpListener listener,CancellationToken stop)
    {
        while(!stop.IsCancellationRequested)
        {
            using var client=await listener.AcceptTcpClientAsync(stop);
            var stream=client.GetStream();
            byte[] request=new byte[1];
            await stream.ReadExactlyAsync(request,stop);
            if(request[0]==1)
            {
                Interlocked.Increment(ref checks);
                int outcome=Volatile.Read(ref response);
                if(outcome!=0) await stream.WriteAsync(new byte[]{(byte)outcome},stop);
            }
            else if(request[0]==2) await stream.WriteAsync(new byte[4096],stop);
            else throw new InvalidDataException("Unknown lab request");
        }
    }

    private static async Task Payload()
    {
        using var c=new TcpClient();
        using var limit=new CancellationTokenSource(PeregrineSpec.PROBE_STAGE_TIMEOUT_MS);
        await c.ConnectAsync(IPAddress.Parse("198.18.0.12"),18600,limit.Token);
        await c.GetStream().WriteAsync(new byte[]{2},limit.Token);
        await c.GetStream().ReadExactlyAsync(new byte[4096],limit.Token);
    }

    // Only explicit Site Bypass rules can deliver these two Wintun IPs to
    // the local mock. Exercise a redirect and a subsequent session refresh.
    private static async Task Login()
    {
        using var limit=new CancellationTokenSource(TimeSpan.FromSeconds(7));
        using var http=new HttpClient(new HttpClientHandler { UseProxy=false });
        using var site=new TcpListener(IPAddress.Loopback,18603);
        site.Start();
        var request=http.GetStringAsync("http://198.18.0.13:18603/login",limit.Token);
        foreach(bool redirect in new[]{true,false})
        {
            using var incoming=await site.AcceptTcpClientAsync(limit.Token);
            var stream=incoming.GetStream();
            using var reader=new StreamReader(stream);
            var path=redirect ? "/login" : "/refresh";
            if(await reader.ReadLineAsync(limit.Token)!="GET "+path+" HTTP/1.1")
                throw new InvalidDataException("Portal request "+path);
            while(await reader.ReadLineAsync(limit.Token) is { Length: > 0 }) { }
            var response=redirect
                ? "302 Found\r\nLocation: http://198.18.0.14:18603/refresh\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
                : "200 OK\r\nContent-Length: 2\r\n\r\nOK";
            await stream.WriteAsync(System.Text.Encoding.ASCII.GetBytes("HTTP/1.1 "+response),limit.Token);
        }
        if(await request!="OK") throw new InvalidDataException("Portal login refresh failed");
    }

    internal static void Run()
    {
        Exception? error=null;
        var sta=new Thread(()=>{
            var app=new Application { ShutdownMode=ShutdownMode.OnExplicitShutdown };
            app.Startup+=async (_,_)=>{
                try { await Scenarios(); }
                catch(Exception ex) { error=ex; }
                finally { app.Shutdown(); }
            };
            app.Run();
        });
        sta.SetApartmentState(ApartmentState.STA);
        sta.Start();
        if(!sta.Join(TimeSpan.FromMinutes(8))) throw new TimeoutException("Recovery WPF");
        if(error!=null) throw new InvalidOperationException("Live matrix",error);
    }

    private static async Task Scenarios()
    {
        using var end=new CancellationTokenSource();
        using var listener=new TcpListener(IPAddress.Loopback,18600);
        listener.Start();
        var server=Serve(listener,end.Token);
        using var tls=new TcpListener(IPAddress.Loopback,18601);
        using var portal=new TcpListener(IPAddress.Loopback,18602);
        tls.Start();
        portal.Start();
        var p=new ServerProfile { Name="Recovery-Faults",
            Hysteria="""{"server":"127.0.0.1:18443","tls":{"sni":"fixture.test"},"auth":"lab"}""" };
        var settings=new Settings { CaptureMode="TUN",Profiles=[p],SelectedId=p.Id,AllowIpv6Dns=true };
        settings.Apps.Mode="Tunnel";
        settings.Apps.Entries.Add(new() { Kind="App",Value=System.IO.Path.Combine(AppContext.BaseDirectory,"locked.exe"),Action="TunnelOnly" });
        settings.Apps.Entries.Add(new() { Kind="App",Value=Environment.ProcessPath!,Action="Bypass" });
        Guid id=Guid.NewGuid();
        Task<SessionReply> Command(string op) => SessionChannel.Call(new(op,id,op=="connect" ? settings : null),CancellationToken.None);
        async Task<SessionReply> Until(string expected,int seconds=15)
        {
            var clock=Stopwatch.StartNew();
            while(true)
            {
                if(server.IsFaulted) await server;
                var s=await Command("status");
                if(s.State==expected) return s;
                if(s.State=="ActionRequired" || clock.Elapsed.TotalSeconds>seconds) throw new InvalidOperationException($"{s.State} {s.Reason} instead of {expected}");
                await Task.Delay(80);
            }
        }
        var ui=new MainWindow(settings,preview:true);
        ui.Show();
        try
        {
            await Command("connect");
            await Until("Verifying");
            await ui.ObserveLabSession();
            foreach(var (name,op,expected) in new[]{
                ("F1","lab-link","WaitingForNetwork"),("F2","lab-wan","WaitingForInternet"),("F3","lab-portal","CaptivePortal")})
            {
                var sample=await Command(op);
                if(sample.State!=expected || sample.NetworkEventMs==0 || sample.Retries!=0 || sample.Locks!=1)
                    throw new InvalidOperationException(name+" "+sample);
                while(ui.DisplayedStatus!=expected && Environment.TickCount64-sample.NetworkEventMs<PeregrineSpec.OS_EVENT_UI_LIMIT_MS)
                    await Task.Delay(15);
                await Dispatcher.Yield(DispatcherPriority.ApplicationIdle);
                long elapsed=Environment.TickCount64-sample.NetworkEventMs;
                Console.WriteLine($"{name} injected OS signal to WPF {ui.DisplayedStatus} {elapsed} ms NCSI detection unmeasured");
                if(ui.DisplayedStatus!=expected || elapsed>=PeregrineSpec.OS_EVENT_UI_LIMIT_MS || checks!=0)
                    throw new InvalidOperationException("Unexpected UI delay or gateway traffic");
            }
            if(tls.Pending() || portal.Pending()) throw new InvalidOperationException("Unrequested diagnosis");
            var beforeDiagnosis=await Command("status");
            using(var expiry=new CancellationTokenSource(TimeSpan.FromSeconds(7)))
            {
                await Command("diagnose");
                using(var handshake=await tls.AcceptTcpClientAsync(expiry.Token))
                {
                    byte[] first=new byte[1];
                    await handshake.GetStream().ReadExactlyAsync(first,expiry.Token);
                    if(first[0]!=22) throw new InvalidDataException("Missing TLS hello");
                    // Drop the unauthenticated peer. There must be no HTTP fallback here.
                }
                using(var client=await portal.AcceptTcpClientAsync(expiry.Token))
                {
                    var stream=client.GetStream();
                    using var request=new StreamReader(stream);
                    if(await request.ReadLineAsync(expiry.Token)!="HEAD / HTTP/1.1") throw new InvalidDataException();
                    while(await request.ReadLineAsync(expiry.Token) is {Length:>0}) { }
                    await stream.WriteAsync("HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:18602/login\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"u8.ToArray(),expiry.Token);
                }
                SessionReply diagnosticResult;
                do {
                    await Task.Delay(75,expiry.Token);
                    diagnosticResult=await Command("status");
                } while(diagnosticResult.Diagnosis=="Checking");
                if(diagnosticResult.Diagnosis?.Contains("scope=physical_path error=")!=true ||
                    !diagnosticResult.Diagnosis.Contains("scope=captive_portal http_status=302") ||
                    diagnosticResult.Locks!=1 || diagnosticResult.State!="CaptivePortal" || diagnosticResult.Retries!=0 ||
                    diagnosticResult.Generation!=beforeDiagnosis.Generation || checks!=0 || tls.Pending() || portal.Pending())
                    throw new InvalidOperationException("Unexpected diagnosis effects "+diagnosticResult);
            }
            Console.WriteLine("P3-12 one explicit TLS + HTTP pair, redirect refused, no retry or policy change");
            await Command("lab-up");
            var live=await Until("Connected");
            if(checks!=1) throw new InvalidOperationException("Expected exactly one successful recovery");
            Volatile.Write(ref response,0);
            for(int i=0;i<10;i++)
            {
                await Payload();
                await Task.Delay(1800);
                var active=await Command("status");
                if(active.State!="Connected" || active.Generation!=live.Generation || checks!=1)
                    throw new InvalidOperationException("F6 probe or degradation during actual RX "+active);
                if(i==9 && active.Received<=live.Received) throw new InvalidOperationException("Missing tunnel download increment");
            }
            Console.WriteLine("F6 gateway unavailable, ten 4096-byte receipts, no probe or restart");
            var degraded=await Until("Degraded",40);
            if(degraded.Retries!=0 || checks!=2) throw new InvalidOperationException("F4 first failure");
            var observed=new HashSet<int>();
            long limit=Environment.TickCount64+190000;
            long? firstDue=null;
            while(true)
            {
                var sample=await Command("status");
                if(sample.Locks!=1 || sample.Generation!=live.Generation || sample.State=="Paused")
                    throw new InvalidOperationException("F4 policy changed "+sample);
                if(sample.State=="Reconnecting" && observed.Add(sample.Retries))
                {
                    firstDue??=sample.Due;
                    if(firstDue==null || sample.Due!=firstDue+(sample.Retries-1)*30000L)
                        throw new InvalidOperationException("F4 timer drift "+sample);
                    if(sample.Retries==6) break;
                }
                if(Environment.TickCount64>limit) throw new TimeoutException("F4 "+sample);
                await Task.Delay(180);
            }
            if(!observed.SetEquals(Enumerable.Range(1,6)) || checks!=8) throw new InvalidOperationException("F4 retry sequence");
            await Task.Delay(3000);
            if(tls.Pending() || portal.Pending()) throw new InvalidDataException("Consent was reused");
            if(checks!=8 || (await Command("status")).State!="Reconnecting") throw new InvalidOperationException("F4 early retry");
            Volatile.Write(ref response,1);
            var renewed=await Until("Connected",40);
            if(checks!=9 || renewed.Locks!=1 || renewed.Generation!=live.Generation || renewed.Retries!=0 ||
               renewed.CorePid!=live.CorePid || renewed.RecoveryTrigger!="timer")
                throw new InvalidOperationException("F4 same-path recovery "+renewed);
            Console.WriteLine("F4 soft confirmation, six 30-second slots, same-path recovery under WFP");
            await Command("disconnect");
            await Until("Disconnected");
            await ui.EndLabSession();
            id=Guid.NewGuid();
            Volatile.Write(ref response,1);
            await Command("connect");
            await Until("Verifying");
            await Command("lab-up");
            var current=await Until("Connected");
            Volatile.Write(ref response,0);
            await Until("Degraded",35);
            int afterFailure=checks;
            await Task.Delay(250);
            await Payload();
            var recoveredByRx=await Until("Connected",8);
            if(checks!=afterFailure || current.CorePid!=recoveredByRx.CorePid || recoveredByRx.Locks!=1 ||
               recoveredByRx.Generation!=current.Generation || recoveredByRx.Retries!=0)
                throw new InvalidOperationException("P5 live traffic must recover on the same core under WFP");
            Console.WriteLine("P5 real RX recoveredByRx after monitor failure, same core, no extra probe");
            await Command("disconnect");
            await Until("Disconnected");
            settings.Apps.Entries.RemoveAll(e=>e.Action=="Bypass");
            settings.Sites=new TunnelPolicy { Mode="Tunnel", Entries=[
                new() { Kind="IP", Value="198.18.0.13, 198.18.0.14", Action="Bypass" }
            ] };
            foreach(var (op,waiting) in new[]{("lab-portal","CaptivePortal"),("lab-wan","WaitingForInternet")})
            {
                id=Guid.NewGuid();
                int before=checks;
                Volatile.Write(ref response,0);
                await Command("connect");
                await Until("Verifying");
                await Command(op);
                var initial=await Until(waiting);
                await Login();
                await Task.Delay(PeregrineSpec.PASSIVE_VETO_WINDOW_MS+2000);
                var held=await Command("status");
                if(held.State!=waiting || held.Locks!=1 || held.Retries!=0 || checks!=before+1)
                    throw new InvalidOperationException("F3b failed protected recheck "+held);
                // The login server now grants access. No lab-up or adapter event.
                Volatile.Write(ref response,1);
                await Login();
                var restored=await Until("Connected",40);
                if(restored.Generation!=initial.Generation || restored.Locks!=1 || checks!=before+2 ||
                   tls.Pending() || portal.Pending()) throw new InvalidOperationException("F3b stale "+waiting);
                await Login();
                Console.WriteLine("F3b "+waiting+" recovered without NLM change, HTTP Site Bypass 302/200 retained, no physical diagnosis");
                await Command("disconnect");
                await Until("Disconnected");
            }
            foreach(var (code,reason) in new[]{(3,"AuthRejected"),(4,"PinRejected"),(5,"Revoked")})
            {
                id=Guid.NewGuid();
                int before=checks;
                Volatile.Write(ref response,code);
                await Command("connect");
                await Until("Verifying");
                await Command("lab-up");
                var terminal=await Until("ActionRequired");
                if(terminal.Reason!=reason || terminal.Due!=null || terminal.Retries!=0 || checks!=before+1 || terminal.Locks!=1)
                    throw new InvalidOperationException("F5 "+terminal);
                Console.WriteLine("F5 fixture rejection "+reason+" 0 retries");
                await Command("disconnect");
                await Until("Disconnected");
            }
        }
        finally
        {
            end.Cancel();
            try { await server; } catch(OperationCanceledException) { }
            if((await Command("status")).State!="Disconnected") { await Command("disconnect"); await Until("Disconnected"); }
        }
    }
}
