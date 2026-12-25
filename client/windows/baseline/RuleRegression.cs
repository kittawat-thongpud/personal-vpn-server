using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Threading;
using PersonalVpn;

internal static class RuleRegression
{
    internal static void Run()
    {
        static void Check(bool ok,string message) { if(!ok) throw new InvalidOperationException(message); }
        var work=Directory.CreateTempSubdirectory("pv-app-");
        try
        {
            var policy=new TunnelPolicy { Mode="Tunnel" };
            foreach(var action in new[]{"Tunnel","TunnelOnly","Bypass","Block"})
            {
                var dir=work.CreateSubdirectory(action);
                string main=Path.Combine(dir.FullName,"main.exe");
                File.WriteAllText(main,"");
                File.WriteAllText(Path.Combine(dir.CreateSubdirectory("bin").FullName,"helper.exe"),"");
                policy.Entries.Add(new(){Kind="App",Value=main,Action=action,IncludeFamily=true});
            }
            var missing=Path.Combine(work.FullName,"no-such-folder","missing.exe");
            policy.Entries.Add(new(){Kind="App",Value=missing,Action="Bypass"});
            Check(AppFamilyMatcher.RefreshInstalledPaths(policy,CancellationToken.None)==0,"Unexpected path substitution");
            AppFamilyMatcher.Prepare(policy,CancellationToken.None);
            Check(policy.Entries.Count==9,"Expected 4 parents, 4 helpers and unrelated Bypass");
            foreach(var parent in policy.Entries.Where(x=>x.IncludeFamily))
                Check(policy.Entries.Single(x=>x.ParentImage==parent.Value).Action==parent.Action,"Helper action mismatch");
            var owner=policy.Entries.First(e=>e.Action=="TunnelOnly" && e.IncludeFamily);
            var child=new TunnelException { Kind="App", Value=Path.Combine(Path.GetDirectoryName(owner.Value)!,"bin","helper.exe"),Action="Bypass" };
            var absent=policy.Entries.Single(e=>e.Value==missing);
            var issues=AppRuleReview.Inspect([owner,child,absent],null,CancellationToken.None);
            Check(issues[absent].Issue!=null && issues[owner].Issue.Contains("helper.exe") &&
                issues[child].Issue.Contains("main.exe"),"Both sides of a helper conflict and the stale Bypass need repair hints");
            var conflict=new TunnelPolicy {Mode="Tunnel",Entries=[owner,child]};
            bool caught=false;
            try { AppFamilyMatcher.Prepare(conflict,CancellationToken.None); }
            catch(AppRuleFailure e) { caught=e.Images.Contains(owner.Value) && e.Images.Contains(child.Value); }
            Check(caught && conflict.Entries.Count==2,"Apply lost the blocking paths or changed rules");
            child.Action=owner.Action;
            File.WriteAllText(Path.Combine(work.CreateSubdirectory("no-such-folder").FullName,"missing.exe"),"");
            var fixedRules=AppRuleReview.Inspect([owner,child,absent],null,CancellationToken.None);
            Check(fixedRules.Values.All(v=>v.Issue==null),"Repaired rules still shown as invalid");
            File.Delete(missing);
            foreach(bool include in new[]{false,true})
            {
                var broken=new TunnelPolicy {Mode="Tunnel",Entries=[new(){Kind="App",Value=missing,
                    Action=include ? "Tunnel" : "TunnelOnly",IncludeFamily=include}]};
                try { AppFamilyMatcher.RefreshInstalledPaths(broken,CancellationToken.None); }
                catch(InvalidOperationException e) when(e.Message.Contains("missing.exe") && e.Message.Contains("App Tunnel")) { continue; }
                throw new Exception("Missing protected image was silently dropped");
            }
            string Install(string name)
            {
                var folder=work.CreateSubdirectory(name);
                File.WriteAllText(Path.Combine(folder.CreateSubdirectory("app").FullName,"sample.exe"),"");
                return folder.FullName;
            }
            string old=Path.Combine(Environment.GetEnvironmentVariable("ProgramW6432") ??
                Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),"WindowsApps",
                "ExampleSuite_1.0.0.0_x64__8wekyb3d8bbwe","app","sample.exe");
            string updated=Install("ExampleSuite_2.0.0.0_x64__8wekyb3d8bbwe");
            string other=Install("AnotherSuite_2.0.0.0_x64__8wekyb3d8bbwe");
            string wrong=Install("ExampleSuite_2.0.0.0_x86__8wekyb3d8bbwe");
            string alternate=Install("ExampleSuite_3.0.0.0_x64__8wekyb3d8bbwe");
            Check(PackagedImage.Resolve(old,_=>[other,wrong,updated])==Path.Combine(updated,"app","sample.exe"),"MSIX upgrade");
            Check(PackagedImage.Resolve(old,_=>[other,wrong])==old && PackagedImage.Resolve(old,_=>[alternate,updated])==old,
                "Unrelated or ambiguous MSIX image must not take over");
        }
        finally { work.Delete(true); }

        using var cache=new ServerLatency();
        cache.Select(new ServerProfile {Hysteria="""{"server":"192.0.2.7:443"}"""},"Hysteria 2");
        Check(cache.Selected==new LatencyTarget("192.0.2.7",443),"Idle endpoint unavailable");
        cache.Select(null,"REALITY");
        Check(cache.Selected==null,"Stale latency target");
        var local=WindowsProxy.ForPort(8181);
        Check(TunProxyCheck.Classify(WindowsProxy.Direct(),()=>throw new Exception())=="ProxyOff" &&
            TunProxyCheck.Classify(local,()=>[new IPEndPoint(IPAddress.Loopback,9000)])=="ProxyListenerMissing" &&
            TunProxyCheck.Classify(local,()=>[new IPEndPoint(IPAddress.Loopback,8181)])=="ProxyListening",
            "Windows proxy listener diagnosis");
        Console.WriteLine("PASS installed app and MSIX rules, idle endpoint, local proxy listener");
    }
}
