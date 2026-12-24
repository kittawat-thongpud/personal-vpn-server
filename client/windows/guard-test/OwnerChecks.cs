using PersonalVpn;
using System.IO;
using System.IO.Pipes;
using System.Net;
using System.Net.Sockets;
using System.Security.Principal;

internal static class OwnerChecks
{
    private const string Pipe = "PersonalVpnService.Peregrine.1";

    [System.Runtime.InteropServices.DllImport("userenv.dll", CharSet=System.Runtime.InteropServices.CharSet.Unicode, SetLastError=true)]
    private static extern bool GetUserProfileDirectory(Microsoft.Win32.SafeHandles.SafeAccessTokenHandle token,
        System.Text.StringBuilder path, ref uint size);

    private static void InitializeProfile()
    {
        // Start-Process -Credential loads the correct HKCU but copies the
        // parent runner's environment, including USERPROFILE and TEMP.
        using var identity=WindowsIdentity.GetCurrent();
        uint size=32768;
        var home=new System.Text.StringBuilder((int)size);
        if (!GetUserProfileDirectory(identity.AccessToken,home,ref size))
            throw new System.ComponentModel.Win32Exception();
        string profile=home.ToString();
        if (!Path.IsPathFullyQualified(profile) || !Directory.Exists(profile))
            throw new InvalidDataException("Local profile unavailable");
        string local=Path.Combine(profile,"AppData","Local");
        Environment.SetEnvironmentVariable("USERPROFILE",profile);
        Environment.SetEnvironmentVariable("USERNAME",identity.Name.Split('\\')[^1]);
        Environment.SetEnvironmentVariable("LOCALAPPDATA",local);
        Environment.SetEnvironmentVariable("APPDATA",Path.Combine(profile,"AppData","Roaming"));
        foreach (var name in new[]{"TMP","TEMP"})
            Environment.SetEnvironmentVariable(name,Path.Combine(local,"Temp"));
        if (!StringComparer.OrdinalIgnoreCase.Equals(Store.Root,Path.Combine(local,"PersonalVPN")))
            throw new InvalidDataException("Storage must resolve inside the authenticated test user's local profile");
        Console.WriteLine("Storage matches the standard token profile");
    }

    internal static async Task Run(bool owner)
    {
        if (owner && new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator))
            throw new InvalidOperationException("Owner fixture must have no administrative role");
        if (owner) InitializeProfile();
        using var limit = new CancellationTokenSource(TimeSpan.FromSeconds(30));
        var token = limit.Token;
        if (!owner)
        {
            // Try opening the pipe itself, so a denial later in the protocol
            // (or failure to read the SCM PID) cannot satisfy the ACL test.
            using var denied = new NamedPipeClientStream(".", Pipe, PipeDirection.InOut, PipeOptions.Asynchronous);
            try { await denied.ConnectAsync(token); }
            catch (UnauthorizedAccessException) { Console.WriteLine("Foreign SID denied at pipe open"); return; }
            throw new InvalidOperationException("Foreign SID opened the service pipe");
        }

        async Task<SessionReply> Call(string name, Guid id, Settings? config = null)
            => await SessionChannel.Call(new SessionRequest(name,id,config),token);

        var id = Guid.NewGuid();
        if ((await Call("status",Guid.Empty)).State!="Disconnected") throw new InvalidDataException("Expected idle service");
        using (var invalid = new NamedPipeClientStream(".",Pipe,PipeDirection.InOut,PipeOptions.Asynchronous,
                   TokenImpersonationLevel.Identification))
        {
            await invalid.ConnectAsync(token);
            // An otherwise valid status frame with an unknown member. The
            // receiver must reject framing/JSON, not dispatch a command.
            await SessionChannel.Write(invalid,new {Operation="status",Session=id,Unexpected=true},token);
            try
            {
                if (await invalid.ReadAsync(new byte[4],token)!=0)
                    throw new InvalidOperationException("Unexpected command member was accepted");
            }
            catch (IOException) { } // closed by service after strict decode
        }
        if ((await Call("restartService",id)).Reason!="Request rejected") throw new InvalidDataException("Unexpected operation");
        var p = new ServerProfile { Hysteria = """{"server":"127.0.0.1:18443","tls":{"sni":"fixture.test"},"auth":"lab"}""" };
        var config = new Settings { CaptureMode="Proxy", SelectedId=p.Id, Profiles=[p] };
        config.Apps.Mode="Tunnel";
        config.Apps.Entries.Add(new TunnelException {Kind="App",Value=Environment.ProcessPath!,Action="TunnelOnly"});
        var refused = await Call("connect",id,config);
        if (refused.State!="Disconnected" || refused.Reason!=Policy.TunnelRequired)
            throw new InvalidDataException("Service accepted locked application in Proxy");
        config.Apps.Entries.Clear();
        var start=await Call("connect",id,config);
        if (start.Session!=id || start.Reason=="Request rejected") throw new InvalidDataException("Proxy not admitted");
        try
        {
            var current=start;
            while(current.State!="Verifying")
            {
                if (current.State=="ActionRequired" || current.Session!=id) throw new InvalidDataException(current.Reason);
                await Task.Delay(80,token);
                current=await Call("status",id);
            }
            var listeners=System.Net.NetworkInformation.IPGlobalProperties.GetIPGlobalProperties()
                .GetActiveTcpListeners().Where(x=>x.Port==config.HttpPort).ToArray();
            if (listeners.Length!=1 || !listeners[0].Address.Equals(IPAddress.Loopback))
                throw new InvalidDataException("Expected only a loopback mixed listener");
            using var client=new TcpClient(AddressFamily.InterNetwork);
            await client.ConnectAsync(IPAddress.Loopback,config.HttpPort,token);
            var stream=client.GetStream();
            await stream.WriteAsync(new byte[]{5,1,0},token);
            var reply=new byte[2];
            await stream.ReadExactlyAsync(reply,token);
            if (reply[0]!=5 || reply[1]!=0) throw new InvalidDataException("SOCKS5 greeting failed");
            CheckProxyOwnership(config.HttpPort);
        }
        finally
        {
            await Call("disconnect",id);
            while((await Call("status",id)).State!="Disconnected") await Task.Delay(80,token);
        }
        if (System.Net.NetworkInformation.IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners()
            .Any(x=>x.Port==config.HttpPort)) throw new InvalidDataException("Orphan proxy listener");
        ClickChecks.Run();
        Console.WriteLine("Standard owner, strict frames, Proxy rejection, loopback and HKCU restore passed");
    }

    private static void CheckProxyOwnership(int port)
    {
        var before=WindowsProxy.Read();
        try
        {
            using(var lease=new SystemProxyLease(port,new SessionLog()))
                if (!lease.IsCurrent) throw new InvalidDataException("No user proxy lease");
            if (!WindowsProxy.Matches(WindowsProxy.Read(),before)) throw new InvalidDataException("Failed to restore");
            var other=WindowsProxy.ForPort(port+1);
            using(var lease=new SystemProxyLease(port,new SessionLog()))
            {
                WindowsProxy.Write(other);
                if (lease.IsCurrent) throw new InvalidDataException("No conflict detected");
            }
            if (!WindowsProxy.Matches(WindowsProxy.Read(),other)) throw new InvalidDataException("Overwrote new settings");
        }
        finally { WindowsProxy.Write(before); }
    }
}
