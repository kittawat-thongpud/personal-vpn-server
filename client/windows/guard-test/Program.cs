using System.Net;
using System.IO;
using System.Text.Json;
using System.Threading;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using PersonalVpn;

if (Environment.GetEnvironmentVariable("GITHUB_ACTIONS") != "true" ||
    Environment.GetEnvironmentVariable("RUNNER_ENVIRONMENT") != "github-hosted")
    throw new InvalidOperationException("Disposable hosted VM required");

if (args is ["--proxy-guard", var token])
{
    Environment.ExitCode=await SystemProxyLease.Watch(token);
    return;
}
if (args is ["standard-owner"] or ["foreign-owner"])
{
    try { await OwnerChecks.Run(args[0]=="standard-owner"); }
    catch (Exception ex) { Console.Error.WriteLine(ex); Environment.ExitCode=1; }
    return;
}
if (args is ["lease", var operation, var index])
{
    var item=PhysicalNetwork.Rows().Single(x=>x.Value.Family==2 && x.Value.Index==uint.Parse(index));
    var row=item.Value;
    if(operation is "acquired" or "restored")
    {
        bool acquired=operation=="acquired";
        if(row.Forwarding!=(acquired?0:1) || acquired!=(PhysicalNetworkLease.ForService().Count>0))
            throw new IOException("Unexpected service lease after "+operation);
        Console.WriteLine("Service physical lease "+operation);
    }
    else
    {
        row.Forwarding=byte.Parse(operation);
        PhysicalNetwork.Write(ref row);
    }
    return;
}
if (args is ["uplink"])
{
    await UplinkChecks.Run();
    return;
}
if (args is ["recovery-live"])
{
    RecoveryLive.Run();
    return;
}
if (args is ["pause-checks"])
{
    try { await PauseChecks.Run(); }
    catch (Exception e) { Console.Error.WriteLine(e); Environment.ExitCode=1; }
    return;
}
if (args is ["paths"])
{
    PathChecks.Run();
    return;
}
if (args is ["inventory"])
{
    Console.WriteLine(PhysicalGuard.InstalledCount());
    return;
}
if (args is ["scm-stop"])
{
    AdapterService.StopForUpgrade();
    return;
}
if (args is ["launch", var helper, .. var childArgs])
{
    if(Path.GetFileName(helper)=="instant.exe")
        File.Copy(Environment.ProcessPath!,helper);
    if(Path.GetFileName(helper)=="native-new.exe")
        File.Copy(Path.Combine(Path.GetDirectoryName(AppContext.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar))!,"first_socket.exe"),helper);
    var startInfo=new System.Diagnostics.ProcessStartInfo(helper) { UseShellExecute=false };
    foreach(var arg in childArgs) startInfo.ArgumentList.Add(arg);
    using var launched=System.Diagnostics.Process.Start(startInfo)!;
    await launched.WaitForExitAsync();
    Environment.ExitCode=launched.ExitCode;
    return;
}
if (args is ["command", var op, var session])
{
    Settings? settings = null;
    if (op is "connect" or "strengthen" or "rollback" or "families")
    {
        var p = new ServerProfile { Id=Guid.Parse(session).ToString("N"), Hysteria = """{"server":"127.0.0.1:18443","tls":{"sni":"fixture.test"},"auth":"lab"}""" };
        settings = new Settings { CaptureMode="TUN", SelectedId=p.Id, Profiles=[p], AllowIpv6Dns=true };
        settings.Apps.Mode="Tunnel";
        settings.Apps.Entries.Add(new TunnelException { Kind="App", Value=Path.Combine(AppContext.BaseDirectory,"locked.exe"), Action="TunnelOnly" });
        settings.Apps.Entries.Add(new TunnelException { Kind="App", Value=Path.Combine(AppContext.BaseDirectory,"tighten.exe"), Action=op=="strengthen" ? "TunnelOnly" : "Tunnel" });
        settings.Apps.Entries.Add(new TunnelException { Kind="App", Value=Path.Combine(AppContext.BaseDirectory,"denied.exe"), Action="Block" });
        settings.Apps.Entries.Add(new TunnelException { Kind="App", Value=Environment.ProcessPath!, Action="Bypass" });
        if(op=="families")
        {
            settings.Apps.Entries.Clear();
            settings.Apps.Mode="Block";
            foreach(string action in new[]{"Block","TunnelOnly","Tunnel","Bypass"})
                settings.Apps.Entries.Add(new TunnelException { Kind="App", Value=Path.Combine(AppContext.BaseDirectory,action,"parent.exe"), Action=action, IncludeFamily=true });
            AppFamilyMatcher.Prepare(settings.Apps,CancellationToken.None);
            if(settings.Apps.Entries.Count!=8) throw new Exception("Missing pre-admitted child");
        }
    }
    var reply = await SessionChannel.Call(new SessionRequest(settings==null ? op : "connect", Guid.Parse(session),settings),CancellationToken.None);
    Console.WriteLine(JsonSerializer.Serialize(reply));
    return;
}
if (args is ["keep", var primary, var secondary])
{
    // Warm an established TCP connection and a connected UDP socket in both
    // families before the service installs its filters. Use the same handles
    // after reauthorization, including during the two service outages.
    var held=new List<Socket>();
    foreach (var (local, remote, port) in new[] {
        ("10.226.171.1","10.226.171.42",primary),("2001:db8:1::1","2001:db8:1::42",secondary) })
    {
        var address=IPAddress.Parse(remote);
        var tcp=new Socket(address.AddressFamily,SocketType.Stream,ProtocolType.Tcp) { NoDelay=true,SendTimeout=300 };
        tcp.Connect(address.AddressFamily==AddressFamily.InterNetwork ? IPAddress.Loopback : IPAddress.IPv6Loopback,int.Parse(port));
        var udp=new Socket(address.AddressFamily,SocketType.Dgram,ProtocolType.Udp) { SendTimeout=300 };
        udp.Bind(new IPEndPoint(IPAddress.Parse(local),0));
        udp.Connect(address,6551);
        held.Add(tcp);
        held.Add(udp);
    }
    while (Console.ReadLine() is { } marker)
    {
        var results=new List<string>();
        foreach (var socket in held)
        {
            try { results.Add(socket.Send(new byte[]{byte.Parse(marker)})==1 ? "sent" : "empty"); }
            catch (SocketException e) { results.Add(e.SocketErrorCode.ToString()); }
        }
        Console.WriteLine(string.Join(" ",results));
    }
    foreach (var socket in held) socket.Dispose();
    return;
}
if (args is ["sink"])
{
    foreach (var host in new[]{"10.226.171.42","2001:db8:1::42"})
    foreach (int port in new[]{53,853,443,6550})
    {
        var remote = new IPEndPoint(IPAddress.Parse(host),port);
        using var udp = new Socket(remote.AddressFamily,SocketType.Dgram,ProtocolType.Udp);
        using var tcp = new Socket(remote.AddressFamily,SocketType.Stream,ProtocolType.Tcp);
        IPAddress local = IPAddress.Parse(remote.AddressFamily==AddressFamily.InterNetwork ? "10.226.171.1" : "2001:db8:1::1");
        udp.Bind(new IPEndPoint(local,0));
        tcp.Bind(new IPEndPoint(local,0));
        tcp.Blocking = false;
        try { udp.SendTo(new byte[]{1,2,3},remote); }
        catch (SocketException e) when (e.SocketErrorCode == SocketError.AccessDenied) { }
        try { tcp.Connect(remote); }
        catch (SocketException e) when (e.SocketErrorCode is SocketError.WouldBlock or SocketError.AccessDenied) { }
        Thread.Sleep(35);
    }
    return;
}
if (args is ["sample",var sampleMode,var samplePort])
{
    var endpoint=sampleMode switch {
        "baseline" => IPAddress.Loopback,
        "policy_direct" => IPAddress.Parse("198.18.0.2"),
        _ => throw new InvalidDataException("Unexpected sample mode")
    };
    // The lab's direct outbound maps the synthetic TUN destination to the
    // exact same one-byte echo server used before activation.
    var durations=new double[20];
    for (int i=0;i<durations.Length;i++)
    {
        using var probe=new TcpClient { NoDelay=true };
        using var deadline=new CancellationTokenSource(TimeSpan.FromSeconds(3));
        var timer=System.Diagnostics.Stopwatch.StartNew();
        await probe.ConnectAsync(endpoint,int.Parse(samplePort),deadline.Token);
        var socketStream=probe.GetStream();
        await socketStream.WriteAsync(new byte[]{42},deadline.Token);
        var buffer=new byte[1];
        await socketStream.ReadExactlyAsync(buffer.AsMemory(),deadline.Token);
        if (buffer[0]!=43) throw new InvalidDataException("Bad sample receipt");
        durations[i]=timer.Elapsed.TotalMicroseconds;
    }
    Array.Sort(durations);
    Console.WriteLine($"Windows benchmark={sampleMode} success=20/20 median_us={(durations[9]+durations[10])/2:F1} p95_us={durations[18]:F1}");
    return;
}
if (args is ["must-reject",var blockedPort])
{
    using var testClient=new TcpClient();
    try
    {
        await testClient.ConnectAsync(IPAddress.Parse("198.18.0.2"),int.Parse(blockedPort)).WaitAsync(TimeSpan.FromSeconds(2));
        await testClient.GetStream().WriteAsync(new byte[]{42});
        var testBuffer=new byte[1];
        var read=await testClient.GetStream().ReadAsync(testBuffer.AsMemory()).AsTask().WaitAsync(TimeSpan.FromSeconds(2));
        if (read>0) throw new InvalidDataException("Block returned application payload");
        Console.WriteLine("denied EOF");
    }
    catch (Exception e) when ((e is SocketException or IOException) && e is not InvalidDataException)
    {
        Console.WriteLine("denied "+e.GetType().Name);
    }
    return;
}
if (args is ["stream", var addressText, var streamPort])
{
    // A single application socket, deliberately without reconnect or retries.
    using var streamClient = new TcpClient { NoDelay = true };
    await streamClient.ConnectAsync(IPAddress.Parse(addressText), int.Parse(streamPort)).WaitAsync(TimeSpan.FromSeconds(2));
    var channel = streamClient.GetStream();
    var stop = Task.Run(() => Console.ReadLine());
    var reply = new byte[1];
    int receipts = 0;
    do
    {
        await channel.WriteAsync(new byte[] {42});
        await channel.ReadExactlyAsync(reply).AsTask().WaitAsync(TimeSpan.FromSeconds(2));
        if (reply[0] != 43) throw new InvalidDataException("Invalid stream receipt");
        Console.WriteLine(++receipts);
        await Task.Delay(75);
    } while (!stop.IsCompleted);
    if (await stop != "finish") throw new InvalidDataException("Unexpected EOF");
    return;
}
if (args is ["transfer" or "via-tunnel", var destination, var destPort])
{
    using var client = new TcpClient();
    await client.ConnectAsync(IPAddress.Parse(destination), int.Parse(destPort)).WaitAsync(TimeSpan.FromSeconds(2));
    await client.GetStream().WriteAsync(new byte[] {42});
    var value = new byte[1];
    await client.GetStream().ReadExactlyAsync(value).AsTask().WaitAsync(TimeSpan.FromSeconds(2));
    if (value[0]!=(args[0]=="via-tunnel"?44:43)) throw new InvalidDataException("Wrong reply");
    Console.WriteLine("receipt");
    return;
}
if (args is not [var name, var v4, var v6] || !name.EndsWith(".test."))
    throw new ArgumentException("Missing isolated test endpoints");
Console.WriteLine($"caller PID={Environment.ProcessId}");
foreach (var (ip, port) in new[] { (IPAddress.Loopback,v4), (IPAddress.IPv6Loopback,v6) })
{
    using var tcp = new TcpClient(ip.AddressFamily);
    try
    {
        await tcp.ConnectAsync(ip, int.Parse(port)).WaitAsync(TimeSpan.FromSeconds(2));
        Console.WriteLine($"{ip.AddressFamily} accepted");
    }
    catch (SocketException e) { Console.WriteLine($"{ip.AddressFamily} {e.SocketErrorCode}"); }
}
void Lookup(AddressFamily family)
{
    // No AI_ADDRCONFIG. A hosted VM can have only loopback IPv6.
    var hints = new Winsock.Info { Family = (int)family, SocketType = (int)SocketType.Stream };
    Console.WriteLine($"issuing GetAddrInfoW {family}");
    int result = Winsock.GetAddrInfoW(name, null, ref hints, out var head);
    if (result != 0) { Console.WriteLine($"GetAddrInfo {family} {(SocketError)result}"); return; }
    int count = 0;
    try
    {
        for (var link = head; link != 0;)
        {
            var info = Marshal.PtrToStructure<Winsock.Info>(link);
            if (info.Family != (int)family) throw new InvalidDataException();
            var data = new byte[family == AddressFamily.InterNetwork ? 4 : 16];
            Marshal.Copy(info.Address + (data.Length == 4 ? 4 : 8), data, 0, data.Length);
            string expected = data.Length == 4 ? "192.0.2.66" : "2001:db8::66";
            if (new IPAddress(data).ToString() != expected) throw new InvalidDataException();
            count++;
            link = info.Next;
        }
    }
    finally { Winsock.FreeAddrInfoW(head); }
    Console.WriteLine($"GetAddrInfo {family} answers={count}");
}

if (name.StartsWith("servicecrash.",StringComparison.Ordinal) || name.StartsWith("pausedcrash.",StringComparison.Ordinal))
{
    // Both requests must begin in the actual SCM gap, even when the first
    // lookup will block until after the replacement service is already up.
    await Task.WhenAll(new[] {AddressFamily.InterNetwork,AddressFamily.InterNetworkV6}
        .Select(f => Task.Factory.StartNew(()=>Lookup(f),CancellationToken.None,
            TaskCreationOptions.LongRunning,TaskScheduler.Default)));
}
else { Lookup(AddressFamily.InterNetwork); Lookup(AddressFamily.InterNetworkV6); }

internal static class Winsock
{
    [StructLayout(LayoutKind.Sequential)]
    internal struct Info
    {
        public int Flags, Family, SocketType, Protocol;
        public nuint Length;
        public nint Canonical, Address, Next;
    }
    [DllImport("ws2_32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    internal static extern int GetAddrInfoW(string name, string? service, ref Info hints, out nint result);
    [DllImport("ws2_32.dll", ExactSpelling = true)]
    internal static extern void FreeAddrInfoW(nint result);
}
