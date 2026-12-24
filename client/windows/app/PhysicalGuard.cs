using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Net;
using System.Security.AccessControl;
using System.Security.Principal;

namespace PersonalVpn;

// One dynamic WFP session per service-owned policy generation. Its lifetime
// is independent of the data plane. Install the replacement before releasing
// any previous generation.
internal sealed class PhysicalGuard : IDisposable
{
    private nint engine;
    private static readonly Guid App = new("d78e1e87-8644-4ea5-9437-d809ecefc971");
    private static readonly Guid OriginalApp = new("0e6cd086-e1fb-4212-842f-8a9f993fb3f6");
    private static readonly Guid Interface = new("4cd62a49-59c3-4969-b7f3-bda5d32890a4");
    private static readonly Guid NextHop = new("93ae8f5b-7f6f-4719-98c8-14e97429ef04");
    private static readonly Guid V4 = new("c38d57d1-05a7-4c33-904f-7fbceee60e82");
    private static readonly Guid V6 = new("4a72393b-319f-44bc-84c3-ba54dcb3b6b4");
    private static readonly Guid RemotePort = new("c35a604d-d22b-4e1a-91b4-68f674ee674b");
    private static readonly Guid RemoteIp = new("b235ae9a-1d64-49b8-a44c-5ff3d9095045");
    private static readonly Guid User = new("af043a0a-b34d-4f86-979c-c90371af6e66");
    internal const string Resolver = "172.28.255.2";
    private const uint UInt16Type = 2, UInt32Type = 3, Descriptor = 14;
    private const uint Dynamic = 1, Block = 0x1001, ByteBlob = 12, UInt64Type = 4, NotEqual = 10;
    public int Count { get; private set; }

    private static void Check(uint code)
    {
        if (code != 0) throw new Win32Exception(unchecked((int)code), $"WFP error 0x{code:X8}");
    }
    public PhysicalGuard(IEnumerable<string> executables, ulong allowedLuid, CancellationToken cancel)
    {
        cancel.ThrowIfCancellationRequested();
        var session = new Session { flags = Dynamic, wait = PeregrineSpec.PIPE_TIMEOUT_MS };
        Check(FwpmEngineOpen0(0, 10, 0, ref session, out engine));
        nint name = Marshal.StringToHGlobalUni("Personal VPN TunnelOnly");
        try
        {
            Check(FwpmTransactionBegin0(engine, 0));
            var sub = new Sublayer { key = Guid.NewGuid(), name = name, weight = ushort.MaxValue };
            Check(FwpmSubLayerAdd0(engine, ref sub, 0));
            if (allowedLuid == 0) throw new InvalidOperationException("Wintun identity required");
            AddDns(sub, allowedLuid);
            foreach (string path in executables)
            {
                if (!Path.IsPathFullyQualified(path) || path.StartsWith(@"\\", StringComparison.Ordinal)
                    || path.AsSpan(2).Contains(':') || !path.EndsWith(".exe", StringComparison.OrdinalIgnoreCase)
                    || !File.Exists(path)) throw new InvalidDataException("Local executable required");
                cancel.ThrowIfCancellationRequested();
                Check(FwpmGetAppIdFromFileName0(path, out var blob));
                try
                {
                    // Separate filters are required for OR. Cover both the actual
                    // socket owner and flows carrying an original ALE identity.
                    foreach (Guid identity in new[] { App, OriginalApp })
                    foreach (Guid layer in new[] { V4, V6 })
                    {
                        OnOtherInterfaces(layer, sub, allowedLuid, Match(identity, ByteBlob, blob));
                    }
                }
                finally { FwpmFreeMemory0(ref blob); }
            }
            cancel.ThrowIfCancellationRequested();
            Check(FwpmTransactionCommit0(engine));
        }
        catch { Dispose(); throw; }
        finally { Marshal.FreeHGlobal(name); }
    }

    private static Condition Match(Guid key, uint type, nint data, uint match = 0) =>
        new() { key = key, match = match, value = new Value { type = type, data = data } };

    private void AddDns(Sublayer sub, ulong luid)
    {
        // Match the service SID in the ALE token, never every svchost.exe.
        // The self-relative DACL grants only FWP_ACTRL_MATCH_FILTER.
        var sid = (SecurityIdentifier)new NTAccount(@"NT SERVICE\Dnscache").Translate(typeof(SecurityIdentifier));
        var descriptor = new RawSecurityDescriptor($"O:SYG:SYD:(A;;CC;;;{sid.Value})");
        byte[] bytes = new byte[descriptor.BinaryLength];
        descriptor.GetBinaryForm(bytes, 0);
        var pin = GCHandle.Alloc(bytes, GCHandleType.Pinned);
        nint pointer = Marshal.AllocHGlobal(Marshal.SizeOf<Blob>());
        nint core = 0;
        try
        {
            Marshal.StructureToPtr(new Blob { size = (uint)bytes.Length, data = pin.AddrOfPinnedObject() }, pointer, false);
            var service = Match(User, Descriptor, pointer);
            uint ip = System.Buffers.Binary.BinaryPrimitives.ReadUInt32BigEndian(IPAddress.Parse(Resolver).GetAddressBytes());
            Add(V4, sub, service, Match(RemoteIp, UInt32Type, unchecked((nint)ip), NotEqual));
            OnOtherInterfaces(V4, sub, luid, service);
            Add(V6, sub, service);
            Check(FwpmGetAppIdFromFileName0(CoreIntegrity.Verify("sing-box.exe"), out core));
            foreach (Guid layer in new[] { V4, V6 })
                foreach (int port in new[] { 53, 853 })
                    OnOtherInterfaces(layer, sub, luid, Match(RemotePort, UInt16Type, port), Match(App, ByteBlob, core, NotEqual));
        }
        finally
        {
            if (core != 0) FwpmFreeMemory0(ref core);
            pin.Free();
            Marshal.FreeHGlobal(pointer);
        }
    }

    private void OnOtherInterfaces(Guid layer, Sublayer sub, ulong luid, params Condition[] conditions)
    {
        nint value = Marshal.AllocHGlobal(sizeof(long));
        try
        {
            Marshal.WriteInt64(value, unchecked((long)luid));
            // Either mismatched interface must deny a weak-host route.
            foreach (var key in new[] { Interface, NextHop })
                Add(layer, sub, [..conditions, Match(key, UInt64Type, value, NotEqual)]);
        }
        finally { Marshal.FreeHGlobal(value); }
    }
    private void Add(Guid layer, Sublayer sub, params Condition[] conditions)
    {
        var pin = GCHandle.Alloc(conditions, GCHandleType.Pinned);
        try
        {
            var filter = new Filter {
                key = Guid.NewGuid(), name = sub.name, layer = layer, sublayer = sub.key,
                conditionCount = (uint)conditions.Length, conditions = pin.AddrOfPinnedObject(), action = Block
            };
            uint result = FwpmFilterAdd0(engine, ref filter, 0, out _);
            if (result != 0) throw new Win32Exception(unchecked((int)result), $"WFP filter {Count+1} failed 0x{result:X8}");
            Count++;
        }
        finally { pin.Free(); }
    }

    [DllImport("dnsapi.dll", SetLastError = true)]
    private static extern bool DnsFlushResolverCache();
    internal static void FlushDns()
    {
        if (!DnsFlushResolverCache()) throw new Win32Exception(Marshal.GetLastWin32Error());
    }
    public void Dispose()
    {
        if (engine == 0) return;
        Check(FwpmEngineClose0(engine));
        engine = 0;
    }

    // fwpmtypes.h, default Windows packing. FWP_VALUE0 stores 64-bit values
    // by pointer on both architectures. The filter context union is inline.
    [StructLayout(LayoutKind.Sequential)] private struct Session
    {
        public Guid key; public nint name, description; public uint flags, wait, pid; public nint sid, user; public int kernel;
    }
    [StructLayout(LayoutKind.Sequential)] private struct Blob { public uint size; public nint data; }
    [StructLayout(LayoutKind.Sequential)] private struct Sublayer
    {
        public Guid key; public nint name, description; public ushort flags; public nint provider; public Blob data; public ushort weight;
    }
    [StructLayout(LayoutKind.Sequential)] private struct Value { public uint type; public nint data; }
    [StructLayout(LayoutKind.Sequential)] private struct Condition { public Guid key; public uint match; public Value value; }
    [StructLayout(LayoutKind.Sequential)] private struct Filter
    {
        public Guid key; public nint name, description; public uint flags; public nint provider; public Blob data;
        public Guid layer, sublayer; public Value weight; public uint conditionCount; public nint conditions;
        public uint action; public Guid callout; public ulong contextA, contextB; public nint reserved;
        public ulong id; public Value effectiveWeight;
    }
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmEngineOpen0(nint server, uint auth, nint identity, ref Session session, out nint handle);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmEngineClose0(nint handle);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmTransactionBegin0(nint handle, uint flags);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmTransactionCommit0(nint handle);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmSubLayerAdd0(nint handle, ref Sublayer sub, nint security);
    [DllImport("fwpuclnt.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern uint FwpmGetAppIdFromFileName0(string path, out nint app);
    [DllImport("fwpuclnt.dll")] private static extern void FwpmFreeMemory0(ref nint data);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmFilterAdd0(nint handle, ref Filter filter, nint security, out ulong id);
}
