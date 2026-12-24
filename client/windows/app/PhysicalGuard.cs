using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Linq;
using System.Buffers.Binary;
using System.Net;
using System.Security.AccessControl;
using System.Security.Principal;

namespace PersonalVpn;

// Runtime (static) BFE objects. No dynamic session, persistent or boot flags.
// Closing every engine handle is intentional, including before the core starts.
internal sealed class PhysicalGuard
{
    private static readonly Guid ProviderKey = new(PeregrineSpec.WFP_PROVIDER_GUID);
    private static readonly Guid LayerKey = new(PeregrineSpec.WFP_SUBLAYER_GUID);
    private static Guid FilterKey(int index)
    {
        var bytes = new Guid(PeregrineSpec.WFP_FILTER_NAMESPACE_GUID).ToByteArray();
        BinaryPrimitives.WriteInt32BigEndian(bytes.AsSpan(12), checked(index+1));
        return new Guid(bytes);
    }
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
    private const uint Block = 0x1001, ByteBlob = 12, UInt64Type = 4, NotEqual = 10;
    public int Count { get; private set; }

    private static void Check(uint code)
    {
        if (code != 0) throw new Win32Exception(unchecked((int)code), $"WFP error 0x{code:X8}");
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct Provider
    {
        public Guid key; public nint name, description; public uint flags; public Blob data; public nint serviceName;
    }
    private sealed record Inventory(bool Provider, bool Layer, List<Guid> Keys, byte[] Stamp);
    private static Inventory Read(nint handle)
    {
        var provider = ProviderKey;
        var layer = LayerKey;
        uint found = FwpmProviderGetByKey0(handle,ref provider,out var native);
        if (found == 0x80320005) return new(false,false,new(),Array.Empty<byte>());
        Check(found);
        var stamp = Array.Empty<byte>();
        try
        {
            var value = Marshal.PtrToStructure<Provider>(native);
            if ((value.flags & 1) != 0) throw new InvalidOperationException("Unexpected persistent provider");
            if (value.data.size == 24)
            {
                stamp=new byte[24];
                Marshal.Copy(value.data.data,stamp,0,stamp.Length);
            }
        }
        finally { FwpmFreeMemory0(ref native); }
        found = FwpmSubLayerGetByKey0(handle,ref layer,out native);
        if (found != 0x80320007)
        {
            Check(found);
            try
            {
                var sub=Marshal.PtrToStructure<Sublayer>(native);
                if (sub.provider==0 || Marshal.PtrToStructure<Guid>(sub.provider)!=ProviderKey || (sub.flags&1)!=0)
                    throw new InvalidOperationException("Foreign or persistent WFP sublayer");
            }
            finally { FwpmFreeMemory0(ref native); }
        }
        var keys = new List<Guid>();
        Check(FwpmFilterCreateEnumHandle0(handle,0,out var cursor));
        try
        {
            int offset = Marshal.OffsetOf<Filter>(nameof(Filter.provider)).ToInt32();
            while (true)
            {
                Check(FwpmFilterEnum0(handle,cursor,256,out var rows,out var count));
                try
                {
                    for (int i=0; i<count; i++)
                    {
                        var row=Marshal.ReadIntPtr(rows,i*IntPtr.Size);
                        var owner=Marshal.ReadIntPtr(row,offset);
                        if (owner==0 || Marshal.PtrToStructure<Guid>(owner)!=ProviderKey) continue;
                        var filter=Marshal.PtrToStructure<Filter>(row);
                        if ((filter.flags&3)!=0 || filter.sublayer!=LayerKey || filter.action!=Block)
                            throw new InvalidOperationException("Unexpected WFP object under provider");
                        keys.Add(filter.key);
                    }
                }
                finally { if (rows!=0) FwpmFreeMemory0(ref rows); }
                if (count<256) break;
            }
        }
        finally { Check(FwpmFilterDestroyEnumHandle0(handle,cursor)); }
        return new(true, found==0, keys, stamp);
    }
    private static void Remove(nint handle, Inventory existing)
    {
        if (!existing.Provider) return;
        foreach (Guid id in existing.Keys)
        {
            var key=id;
            Check(FwpmFilterDeleteByKey0(handle,ref key));
        }
        var layer = LayerKey;
        var provider = ProviderKey;
        if (existing.Layer) Check(FwpmSubLayerDeleteByKey0(handle,ref layer));
        Check(FwpmProviderDeleteByKey0(handle,ref provider));
    }

    private static void Transaction(Action<nint> action)
    {
        var session = new Session { wait = PeregrineSpec.PIPE_TIMEOUT_MS };
        Check(FwpmEngineOpen0(0,10,0,ref session,out var handle));
        try
        {
            Check(FwpmTransactionBegin0(handle,0));
            action(handle);
            Check(FwpmTransactionCommit0(handle));
        }
        finally { Check(FwpmEngineClose0(handle)); } // abort on any exception
    }
    internal static int InstalledCount()
    {
        int count=0;
        Transaction(h => {
            var live=Read(h);
            count=live.Provider ? live.Layer && live.Keys.Count>0 ? live.Keys.Count : -1 : 0;
        });
        return count;
    }
    internal static void Clear()
    {
        Transaction(h=>Remove(h,Read(h)));
        FlushDns();
    }

    public PhysicalGuard(string[] executables, ulong allowedLuid, Guid sessionId, CancellationToken cancel, TunnelPolicy apps)
    {
        cancel.ThrowIfCancellationRequested();
        var roots=apps.Entries.Where(e=>e.IncludeFamily && e.Action=="TunnelOnly").Select(e=>e.Value).ToArray();
        byte[] stamp=new byte[24];
        sessionId.TryWriteBytes(stamp);
        BinaryPrimitives.WriteUInt64LittleEndian(stamp.AsSpan(16),allowedLuid);
        Transaction(handle =>
        {
            engine=handle;
            var live=Read(handle);
            int expected=12+8*(executables.Length+roots.Length);
            if (live.Layer && live.Stamp.SequenceEqual(stamp) && live.Keys.Count==expected &&
                live.Keys.ToHashSet().SetEquals(Enumerable.Range(0,expected).Select(FilterKey)))
            {
                Count=expected;
                return;
            }
            // Rebind a recreated Wintun LUID in one BFE transaction. Readers
            // see the old policy until the complete replacement commits.
            Remove(handle,live);
            Install(executables,roots,allowedLuid,stamp,cancel);
            if (Count!=expected) throw new InvalidDataException("Incomplete WFP plan");
        });
    }
    private void Install(string[] executables, string[] roots, ulong allowedLuid, byte[] stamp, CancellationToken cancel)
    {
        nint name = Marshal.StringToHGlobalUni("Personal VPN TunnelOnly");
        var owner = GCHandle.Alloc(ProviderKey.ToByteArray(),GCHandleType.Pinned);
        var payload = GCHandle.Alloc(stamp,GCHandleType.Pinned);
        try
        {
            var provider = new Provider { key=ProviderKey, name=name,
                data=new Blob { size=(uint)stamp.Length,data=payload.AddrOfPinnedObject() } };
            Check(FwpmProviderAdd0(engine,ref provider,0));
            var sub = new Sublayer { key = LayerKey, provider=owner.AddrOfPinnedObject(), name = name, weight = ushort.MaxValue };
            Check(FwpmSubLayerAdd0(engine, ref sub, 0));
            if (allowedLuid == 0) throw new InvalidOperationException("Wintun identity required");
            AddDns(sub, allowedLuid);
            foreach (string root in roots)
            {
                cancel.ThrowIfCancellationRequested();
                GuardDirectory(root,sub,allowedLuid);
            }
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
        }
        finally { payload.Free(); owner.Free(); Marshal.FreeHGlobal(name); }
    }

    // Arm the dedicated folder before launch. An asynchronous file or process
    // event cannot protect a new program's first socket. FWP_MATCH_PREFIX
    // checks a suffix. Instead, use the interval [folder\, folder]] in the
    // native app ID namespace. ']' is the successor to '\' and the upper bound
    // has no executable leaf. Reject any BFE error rather than dropping scope.
    [StructLayout(LayoutKind.Sequential)]
    private struct Bounds { public Value low,high; }

    private void GuardDirectory(string root,Sublayer sub,ulong luid)
    {
        const uint rangeType=0x102, rangeMatch=5;
        Check(FwpmGetAppIdFromFileName0(root,out var native));
        string folder;
        try
        {
            var id=Marshal.PtrToStructure<Blob>(native);
            if(id.size<4 || id.size%2!=0 || id.data==0) throw new InvalidDataException("Missing family ID");
            var path=Marshal.PtrToStringUni(id.data,checked((int)(id.size/2)))!.TrimEnd('\0');
            int separator=path.LastIndexOf('\\');
            if(separator<=0 || !path.StartsWith(@"\Device\",StringComparison.OrdinalIgnoreCase) ||
                !path[(separator+1)..].Equals(Path.GetFileName(root),StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Invalid family image");
            folder=path[..separator];
        }
        finally { FwpmFreeMemory0(ref native); }

        // Same packing as FWP_RANGE0. Pin the blob descriptors and endpoint
        // strings only for the eight FwpmFilterAdd calls that copy them.
        using var low=new DirectoryBoundary(folder+"\\");
        using var high=new DirectoryBoundary(folder+"]");
        var bounds=new Bounds { low=low.Value, high=high.Value };
        var pin=GCHandle.Alloc(bounds,GCHandleType.Pinned);
        try
        {
            foreach (Guid identity in new[] { App, OriginalApp })
            foreach (Guid layer in new[] { V4, V6 })
                OnOtherInterfaces(layer,sub,luid,Match(identity,rangeType,pin.AddrOfPinnedObject(),rangeMatch));
        }
        finally { pin.Free(); }
    }

    private sealed class DirectoryBoundary : IDisposable
    {
        private readonly nint data;
        private readonly GCHandle descriptor;
        public Value Value => new() { type=ByteBlob, data=descriptor.AddrOfPinnedObject() };
        internal DirectoryBoundary(string id)
        {
            data=Marshal.StringToHGlobalUni(id);
            try
            {
                var blob=new Blob { data=data, size=checked((uint)(id.Length+1)*2) };
                descriptor=GCHandle.Alloc(blob,GCHandleType.Pinned);
            }
            catch { Marshal.FreeHGlobal(data); throw; }
        }
        public void Dispose() { descriptor.Free(); Marshal.FreeHGlobal(data); }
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
                key = FilterKey(Count), provider = sub.provider, name = sub.name, layer = layer, sublayer = sub.key,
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
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmProviderAdd0(nint h,ref Provider provider,nint security);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmProviderGetByKey0(nint h,ref Guid key,out nint provider);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmProviderDeleteByKey0(nint h,ref Guid key);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmSubLayerGetByKey0(nint h,ref Guid key,out nint sub);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmSubLayerDeleteByKey0(nint h,ref Guid key);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmFilterCreateEnumHandle0(nint h,nint template,out nint cursor);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmFilterEnum0(nint h,nint cursor,uint limit,out nint rows,out uint count);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmFilterDestroyEnumHandle0(nint h,nint cursor);
    [DllImport("fwpuclnt.dll")] private static extern uint FwpmFilterDeleteByKey0(nint h,ref Guid key);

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
