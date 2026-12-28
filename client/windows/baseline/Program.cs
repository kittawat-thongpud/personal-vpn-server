using System;
using System.Reflection;
using System.Threading.Tasks;
using PersonalVpn;

// Isolate existing pure validation methods from privileged desktop startup.
var suite = typeof(PeregrineSpec).Assembly.GetType("PersonalVpn.Tests", true)!;
foreach (string name in args)
{
    if (name == "ProxySafety")
    {
        var locked = new Settings { CaptureMode = "TUN" };
        locked.Apps.Entries.Add(new TunnelException { Kind="App", Value=@"C:\Apps\a.exe", Action="TunnelOnly" });
        var empty = new Settings();
        Policy.EnsureProxySafety("TUN", locked, locked);
        Policy.EnsureProxySafety("Proxy", empty, null);
        foreach (var (configured,active) in new[] { (locked,empty), (empty,locked), (locked,locked) })
        {
            try { Policy.EnsureProxySafety("Proxy",configured,active); }
            catch (InvalidOperationException) { continue; }
            throw new Exception("Lost a lock on proxy transition");
        }
        if (locked.CaptureMode != "TUN") throw new Exception("Existing mode mutated");
        if (Array.IndexOf(Policy.Actions("Proxy"), "TunnelOnly") >= 0 ||
            Array.IndexOf(Policy.Actions("TUN"), "TunnelOnly") < 0) throw new Exception("Lock selector mismatch");
        var sites = new Settings { Sites = new TunnelPolicy { Mode = "Tunnel" } };
        sites.Sites.Entries.Add(new TunnelException { Kind="Domain", Value="example.test", Action="TunnelOnly" });
        foreach (var candidate in new[] { sites, locked })
        {
            candidate.CaptureMode = "Proxy";
            try { candidate.Validate(); }
            catch (InvalidOperationException e) when (e.Message == Policy.TunnelRequired) { continue; }
            throw new Exception("Lock in Proxy configuration");
        }
        Console.WriteLine("PASS refuse unsafe switch before teardown");
        continue;
    }
    if(name=="RecoveryVectors")
    {
        var cases=new System.Collections.Generic.HashSet<string>();
        long now=0;
        RecoveryDecision fsm=new(()=>now);
        foreach(var line in System.IO.File.ReadLines("client/android/app/src/test/resources/recovery-cases.txt"))
        {
            if(line.StartsWith('#')) continue;
            var v=line.Split(' ');
            if(cases.Add(v[0])) fsm=new(()=>now);
            now=long.Parse(v[1]); long epoch=long.Parse(v[3]);
            var link=Enum.Parse<Underlay>(v[4]);
            switch(v[2])
            {
                case "start": case "retry": fsm.Start(epoch,link,v[2]=="retry");break;
                case "observe": fsm.Observe(epoch,link);break;
                case "probe": fsm.Probe(epoch,link,v[5]=="-"?null:Enum.Parse<ReasonCode>(v[5]));break;
                case "payload": fsm.Payload(epoch);break;
                case "expire": fsm.ExpireIfDue(epoch);break;
                case "cancel": fsm.Cancel();break;
                default: throw new Exception(line);
            }
            var d=fsm.Current;
            if(d.State.ToString()!=v[6] || d.Retry!=int.Parse(v[7]) || (d.Due?.ToString()??"-")!=v[8]
               || fsm.ShouldProbe(fsm.Epoch)!=(v[9]=="yes")) throw new Exception(line+" produced "+d);
        }
        if(cases.Count!=8) throw new Exception("Missing recovery vectors");
        foreach(var signal in new[]{Underlay.Unknown,Underlay.Validated})
        {
            now=0;
            var test=new RecoveryDecision(()=>now);
            test.Start(1,signal,true);
            test.Probe(1,signal,ReasonCode.ProbeUnavailable);
            now=2000;
            for(int i=1;i<=60;i++)
            {
                var next=test.Probe(1,signal,ReasonCode.EndpointDial);
                if(next.Due!=30000L*i || next.Retry!=i) throw new Exception("Schedule drift");
                now=next.Due.Value-1;
                if(test.ShouldProbe(1) || test.ExpireIfDue(1)) throw new Exception("Early retry");
                now++;
                if(test.ShouldProbe(1)!=(i<60)) throw new Exception("Deadline off by one");
            }
            if(!test.ExpireIfDue(1) || test.Current.Reason!=ReasonCode.RetryExhausted) throw new Exception("Missing pause");
            now+=3600000;
            if(test.ShouldProbe(1) || test.ExpireIfDue(1)) throw new Exception("Late timer");
        }
        Console.WriteLine("PASS 30s slots, 30min cap, no catch-up or dormant probes");
        var monitor=new RecoveryDecision(()=>now);
        const Underlay good=Underlay.Validated;
        monitor.Start(1,good,true);
        monitor.Probe(1,good,ReasonCode.ProbeUnavailable);
        if(monitor.ResumeFromTraffic(1,good,10,1)) throw new Exception("Unverified payload");
        monitor.Probe(1,good,null);
        monitor.Probe(1,good,ReasonCode.ProbeUnavailable);
        if(monitor.ResumeFromTraffic(2,good,100,8) || monitor.ResumeFromTraffic(1,good,100,0) ||
           monitor.ResumeFromTraffic(1,good,20000,8) || monitor.ResumeFromTraffic(1,Underlay.NoLink,100,8) ||
           !monitor.ResumeFromTraffic(1,Underlay.Offline,100,8)) throw new Exception("Payload scope");
        now+=20000;
        monitor.Probe(1,good,ReasonCode.ProbeUnavailable);
        monitor.Probe(1,good,ReasonCode.ProbeUnavailable);
        if(!monitor.KeepForRetry(1,true) || monitor.KeepForRetry(1,false) || monitor.KeepForRetry(2,true))
            throw new Exception("Fresh stream ownership");
        monitor.Probe(1,good,ReasonCode.ProbeUnavailable);
        if(monitor.KeepForRetry(1,true)) throw new Exception("Unbounded reuse");
        monitor.Probe(1,good,null);
        monitor.Probe(1,good,ReasonCode.CaptureMismatch);
        if(monitor.ResumeFromTraffic(1,good,200,8)) throw new Exception("Capture failure");
        monitor.Cancel();
        if(monitor.ResumeFromTraffic(1,good,200,8) || monitor.KeepForRetry(1,true)) throw new Exception("Cancelled");
        Console.WriteLine("PASS P5 observer attribution, stale data, closed core and fallback");
        foreach(var id in cases) Console.WriteLine("PASS "+id);
        continue;
    }
    if(name=="FamilyIdentity")
    {
        RuleRegression.Run();
        var tree=new AppFamilyMatcher();
        var images=new System.Collections.Generic.HashSet<string>(StringComparer.OrdinalIgnoreCase){@"C:\Suite\host.exe"};
        var parent=new OpenImage(new(10,100),1,@"C:\Suite\host.exe","host",1);
        var child=new OpenImage(new(11,110),10,@"C:\Suite\bin\helper.exe","helper",1);
        var unrelated=new OpenImage(new(10,120),1,@"C:\Other\host.exe","host",1);
        if(tree.Start(parent,images)!=parent.Path || tree.Start(child,images)!=parent.Path) throw new Exception("Missing family");
        tree.Stop(parent.Key);
        if(tree.Start(unrelated,images)!=null || tree.Start(child with{Key=new(12,130)},images)!=null ||
            tree.Start(parent,images)!=null || tree.Start(child with{Key=new(13,140),ParentPid=11},images)!=parent.Path)
            throw new Exception("PID reuse, delayed start or parent exit confused identity");
        var policy=new TunnelPolicy{Mode="Tunnel",Entries=[
            new(){Kind="App",Value=parent.Path,Action="TunnelOnly",IncludeFamily=true},
            new(){Kind="App",Value=child.Path,Action="Bypass",ParentImage=parent.Path}]};
        bool rejected=false;
        try { Policy.ValidateTunnel(policy,true); } catch(InvalidOperationException) { rejected=true; }
        if(!rejected) throw new Exception("Helper demoted TunnelOnly");
        Console.WriteLine("PASS family identity, conflicting helper, orphan, PID reuse and stale start");
        continue;
    }
    if (name == "AppPaths")
    {
        var policy = new TunnelPolicy { Mode="Tunnel" };
        policy.Entries.Add(new TunnelException { Kind="App", Value=@"C:\Apps\a\client.exe", Action="Block" });
        policy.Entries.Add(new TunnelException { Kind="App", Value=@"C:\Apps\b\client.exe", Action="Bypass" });
        Policy.ValidateTunnel(policy,true);
        foreach (var bad in new[] { @"c:\apps\A\CLIENT.EXE","client.exe",@"C:\Apps\a\client.dll" })
        {
            policy.Entries[1].Value = bad;
            try { Policy.ValidateTunnel(policy,true); }
            catch (InvalidOperationException) { continue; }
            throw new Exception("Invalid app path accepted");
        }
        Console.WriteLine("PASS verified path and duplicate constraints");
        continue;
    }
    if (name is not ("SiteTunnelTransferPolicy" or "NetworkRecoveryPolicy" or "RecoveryNetworkPolicy" or "HealthDiagnosticsPolicy"))
        throw new ArgumentException(nameof(args));
    var result = suite.GetMethod(name,BindingFlags.NonPublic | BindingFlags.Static)!.Invoke(null,null);
    if (result is Task<string[]> asyncChecks)
        foreach (var check in await asyncChecks) Console.WriteLine(check);
    Console.WriteLine("PASS " + name);
}
