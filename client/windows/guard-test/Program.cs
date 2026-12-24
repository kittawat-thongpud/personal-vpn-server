using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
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
foreach (var family in new[]{ AddressFamily.InterNetwork, AddressFamily.InterNetworkV6 })
{
    // No AI_ADDRCONFIG. A hosted VM can have only loopback IPv6.
    var hints = new Winsock.Info { Family = (int)family, SocketType = (int)SocketType.Stream };
    int result = Winsock.GetAddrInfoW(name, null, ref hints, out var head);
    if (result != 0) { Console.WriteLine($"GetAddrInfo {family} {(SocketError)result}"); continue; }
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
