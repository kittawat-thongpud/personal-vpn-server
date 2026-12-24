using System.Diagnostics;
using System.IO;
using PersonalVpn;

internal static class PauseChecks
{
    private static Task<SessionReply> Read() =>
        SessionChannel.Call(new("status",Guid.Empty), CancellationToken.None);
    private static async Task<SessionReply> Until(string target)
    {
        var clock=Stopwatch.StartNew();
        while (clock.ElapsedMilliseconds<PeregrineSpec.ADAPTER_READY_TIMEOUT_MS)
        {
            var sample=await Read();
            if (sample.State==target) return sample;
            if (sample.State=="ActionRequired") throw new InvalidOperationException(sample.Reason);
            await Task.Delay(20);
        }
        throw new TimeoutException("Did not reach "+target);
    }

    internal static async Task Run()
    {
        var adapter=AdapterService.CurrentId();
        if (adapter==Guid.Empty) throw new InvalidDataException("Adapter not installed");
        foreach (string protocol in new[]{"REALITY","Hysteria 2"})
        foreach (string stage in new[]{"pipe","Preparing","Connecting","Verifying","Reconnecting","cleanup"})
        {
            var p=new ServerProfile {
                Name="Hold-"+stage,
                Hysteria="""{"server":"127.0.0.1:18443","tls":{"sni":"fixture.test"},"auth":"lab"}""",
                Xray="""{"outbounds":[{"protocol":"vless","settings":{"vnext":[{"address":"127.0.0.1","port":18444,"users":[{"id":"10000000-0000-4000-8000-000000000001"}]}]},"streamSettings":{"network":"raw","security":"reality","realitySettings":{"serverName":"fixture.local","publicKey":"CQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","shortId":"0123456789abcdef"}}}]}"""
            };
            var config=new Settings { Protocol=protocol, CaptureMode="TUN",Profiles=[p],SelectedId=p.Id,AllowIpv6Dns=true };
            config.Apps.Mode="Tunnel";
            config.Apps.Entries.Add(new() { Kind="App",Value=Path.Combine(AppContext.BaseDirectory,"locked.exe"),Action="TunnelOnly" });
            config.Apps.Entries.Add(new() { Kind="App",Value=Environment.ProcessPath!,Action="Bypass" });
            await using var desktop=new Backend();
            var admission=desktop.StartAsync(config);
            if (stage=="pipe")
            {
                // The client is awaiting a delayed response. Do not wait for
                // the session id to come back before dispatching Cancel.
                await Task.Delay(40);
                if (admission.IsCompleted) throw new InvalidDataException("Pipe stall not exercised");
            }
            else
            {
                await admission;
                if (stage=="Reconnecting")
                {
                    var ready=await Until("Verifying");
                    using var child=Process.GetProcessById(ready.CorePid);
                    if (!StringComparer.OrdinalIgnoreCase.Equals(child.MainModule?.FileName,CoreIntegrity.Verify("sing-box.exe"))) throw new InvalidDataException("Wrong core");
                    child.Kill();
                }
                await Until(stage=="cleanup" ? "Verifying" : stage);
            }
            var clock=Stopwatch.StartNew();
            await desktop.CancelAsync();
            var elapsed=clock.Elapsed.TotalMilliseconds;
            await admission;
            if (elapsed>=PeregrineSpec.CANCEL_LIMIT_MS || desktop.State!="Paused" || !desktop.Running)
                throw new InvalidDataException($"Cancel failed {protocol} {stage} after {elapsed} ms");
            await desktop.CancelAsync();
            var hold=await Read();
            Console.WriteLine($"P2-13 protocol={protocol} stage={stage} pause_ms={elapsed:F1} locks={hold.Locks} generation={hold.Generation}");
            if (hold.State!="Paused" || hold.Locks!=1 || hold.CorePid==0 || PhysicalGuard.InstalledCount()!=20)
                throw new InvalidDataException("Repeated cancellation released protection");
            await desktop.RetryAsync();
            var retry=await Until("Verifying");
            if (retry.Generation!=hold.Generation || retry.CorePid!=hold.CorePid || retry.Session!=hold.Session)
                throw new InvalidDataException("Retry changed the session");
            if (stage=="cleanup")
            {
                try { await desktop.StopAsync(); throw new InvalidDataException("Reported successful failed teardown"); }
                catch (InvalidOperationException) when (desktop.State=="ActionRequired") { }
                if (!desktop.Running || PhysicalGuard.InstalledCount()!=20)
                    throw new InvalidDataException("Failed teardown lost retention");
            }
            await desktop.StopAsync();
            if (PhysicalGuard.InstalledCount()!=0 || (await Read()).State!="Disconnected" ||
                desktop.Running || adapter!=AdapterService.CurrentId())
                throw new InvalidDataException("Disconnect or Wintun identity failed");
        }
    }
}
