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
