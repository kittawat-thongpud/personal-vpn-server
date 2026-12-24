using System.Net;
using System.Net.Sockets;
using PersonalVpn;

if (Environment.GetEnvironmentVariable("GITHUB_ACTIONS") != "true" ||
    Environment.GetEnvironmentVariable("RUNNER_ENVIRONMENT") != "github-hosted")
    throw new InvalidOperationException("Disposable hosted VM required");

if (args is ["guard", var path])
{
    using var guard = new PhysicalGuard([Path.GetFullPath(path)], 0, CancellationToken.None);
    Console.WriteLine($"ready filters={guard.Count}");
    if (Console.ReadLine() != "disconnect") throw new InvalidOperationException("Control lost");
    return;
}
if (args is not [var name, var v4, var v6] || !name.EndsWith(".test."))
    throw new ArgumentException("Missing isolated test endpoints");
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
foreach (var family in new[]{ AddressFamily.InterNetwork, AddressFamily.InterNetworkV6 })
{
    try
    {
        var results = Dns.GetHostAddresses(name, family);
        Console.WriteLine($"GetAddrInfo {family} answers={results.Length}");
    }
    catch (SocketException e) { Console.WriteLine($"GetAddrInfo {family} {e.SocketErrorCode}"); }
}
