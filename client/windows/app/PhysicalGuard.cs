using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;

namespace PersonalVpn;

// One dynamic WFP session per service-owned policy generation. Its lifetime
// is independent of the data plane. Install the replacement before releasing
// any previous generation. A zero LUID denies every path, including loopback.
internal sealed class PhysicalGuard : IDisposable
{
    private nint engine;
    private static readonly Guid App = new("d78e1e87-8644-4ea5-9437-d809ecefc971");
    private static readonly Guid OriginalApp = new("0e6cd086-e1fb-4212-842f-8a9f993fb3f6");
    private static readonly Guid Interface = new("4cd62a49-59c3-4969-b7f3-bda5d32890a4");
    private static readonly Guid NextHop = new("93ae8f5b-7f6f-4719-98c8-14e97429ef04");
    private static readonly Guid V4 = new("c38d57d1-05a7-4c33-904f-7fbceee60e82");
    private static readonly Guid V6 = new("4a72393b-319f-44bc-84c3-ba54dcb3b6b4");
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
                        if (allowedLuid == 0) Add(layer, sub, identity, blob, Guid.Empty, 0);
                        else
                        {
                            // Two filters implement local != tun OR nextHop != tun.
                            Add(layer, sub, identity, blob, Interface, allowedLuid);
                            Add(layer, sub, identity, blob, NextHop, allowedLuid);
                        }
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

    private void Add(Guid layer, Sublayer sub, Guid identity, nint app, Guid nic, ulong luid)
    {
        var conditions = new Condition[2];
        conditions[0] = new Condition { key = identity, value = new Value { type = ByteBlob, data = app } };
        var pin = GCHandle.Alloc(conditions, GCHandleType.Pinned);
        nint value = Marshal.AllocHGlobal(sizeof(long));
        try
        {
            Marshal.WriteInt64(value, unchecked((long)luid));
            conditions[1] = new Condition { key = nic, match = NotEqual, value = new Value { type = UInt64Type, data = value } };
            var filter = new Filter {
                key = Guid.NewGuid(), name = sub.name, layer = layer, sublayer = sub.key,
                conditionCount = luid == 0 ? 1u : 2u, conditions = pin.AddrOfPinnedObject(), action = Block
            };
            Check(FwpmFilterAdd0(engine, ref filter, 0, out _));
            Count++;
        }
        finally { Marshal.FreeHGlobal(value); pin.Free(); }
    }
    public void Dispose()
    {
        var handle = Interlocked.Exchange(ref engine, 0);
        if (handle != 0) Check(FwpmEngineClose0(handle));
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
