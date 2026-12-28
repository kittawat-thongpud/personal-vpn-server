using System;
using System.Linq;
using System.Net;
using System.Net.NetworkInformation;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Threading;

namespace PersonalVpn;

internal sealed record PhysicalObservation(string Identity,Underlay Link,long Notified,string Transport="unknown");

[ComVisible(true),Guid("DCB00007-570F-4A9B-8D69-199FDBA5723B"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IConnectionEvents
{
    void NetworkConnectionConnectivityChanged(Guid id,int connectivity);
    void NetworkConnectionPropertyChanged(Guid id,int flags);
}

// netlistmgr.h. Use the connection for the endpoint's actual egress
// interface. The aggregate machine status includes our own Wintun.
[ComVisible(true),ClassInterface(ClassInterfaceType.None)]
public sealed class PhysicalEvents : IConnectionEvents, IDisposable
{
    [ComImport,Guid("DCB00000-570F-4A9B-8D69-199FDBA5723B"),InterfaceType(ComInterfaceType.InterfaceIsDual)]
    private interface IManager
    {
        void GetNetworks(int flags,out nint items);
        void GetNetwork(Guid id,out nint item);
        void GetNetworkConnections(out IConnections items);
    }
    [ComImport,Guid("DCB00006-570F-4A9B-8D69-199FDBA5723B"),InterfaceType(ComInterfaceType.InterfaceIsDual)]
    private interface IConnections
    {
        void GetEnumerator(out nint items);
        [PreserveSig] int Next(uint count, out IConnection item, out uint read);
    }
    [ComImport,Guid("DCB00005-570F-4A9B-8D69-199FDBA5723B"),InterfaceType(ComInterfaceType.InterfaceIsDual)]
    private interface IConnection
    {
        void GetNetwork([MarshalAs(UnmanagedType.IUnknown)]out object network);
        void IsInternet(out short value);
        void IsConnected(out short value);
        void GetConnectivity(out int flags);
        void GetConnectionId(out Guid id);
        void GetAdapterId(out Guid id);
    }
    [ComImport,Guid("55272A00-42CB-11CE-8135-00AA004BB851"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IProperties
    {
        [PreserveSig] int Read([MarshalAs(UnmanagedType.LPWStr)] string name,[MarshalAs(UnmanagedType.Struct)] out object result,nint errors);
    }
    private readonly IManager? manager;
    private readonly IPAddress endpoint;
    private IConnectionPoint? subscription;
    private int cookie;
    private Action<PhysicalObservation>? report;
    private long sequence;
    internal PhysicalEvents(IPAddress endpoint,Action<PhysicalObservation> report)
    {
        this.endpoint=endpoint;
        this.report=report;
        try
        {
            manager=(IManager)Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("DCB00C01-570F-4A9B-8D69-199FDBA5723B"),true)!)!;
            var events=typeof(IConnectionEvents).GUID;
            ((IConnectionPointContainer)manager).FindConnectionPoint(ref events,out subscription);
            subscription!.Advise(this,out cookie);
        }
        catch(COMException) { AdapterService.Trace("NLM unavailable. Connectivity unknown."); }
        NetworkChange.NetworkAddressChanged+=AddressChanged;
        NetworkChange.NetworkAvailabilityChanged+=AvailabilityChanged;
    }
    private static bool Portal(IConnection item)
    {
        item.GetNetwork(out object network);
        if(network is not IProperties props) return false;
        foreach(string name in new[]{"NA_InternetConnectivityV4","NA_InternetConnectivityV6"})
            if(props.Read(name,out object data,0)==0 && (Convert.ToInt32(data)&1)!=0) return true;
        return false;
    }
    private Underlay Signal(Guid id)
    {
        if(manager==null) return Underlay.Unknown;
        manager.GetNetworkConnections(out var all);
        while(all.Next(1,out var item,out var read)==0 && read==1)
        {
            item.GetAdapterId(out var adapter);
            if(id!=adapter) continue;
            item.GetConnectivity(out var flags);
            if(Portal(item)) return Underlay.Portal;
            if((flags&0x440)!=0) return Underlay.Validated;
            if((flags&0x330)!=0) return Underlay.Offline;
        }
        return Underlay.Unknown;
    }
    internal PhysicalObservation Read(long notified)
    {
        try
        {
            var rows=PhysicalNetwork.Rows().Where(row=>row.Value.Connected!=0).ToArray();
            if(rows.Length==0) return new("",Underlay.NoLink,notified);
            uint index=TunSupport.BestInterfaceIndex(endpoint);
            var active=rows.Where(r=>r.Value.Index==index).Select(r=>r.Nic).FirstOrDefault();
            if(active==null) return new("",Underlay.Unknown,notified);
            var props=active.GetIPProperties();
            var key=active.Id+"/"+string.Join(",",props.GatewayAddresses.Select(g=>g.Address.ToString()).Order())+
                "/"+string.Join(",",props.UnicastAddresses.Select(a=>a.Address.ToString()).Order());
            string transport=active.NetworkInterfaceType switch {
                NetworkInterfaceType.Wireless80211=>"wifi", NetworkInterfaceType.Ethernet=>"ethernet",
                NetworkInterfaceType.Wwanpp or NetworkInterfaceType.Wwanpp2=>"cellular", _=>"other"
            };
            try { return new(key,Signal(Guid.Parse(active.Id)),notified,transport); }
            catch(COMException) { return new(key,Underlay.Unknown,notified,transport); }
        }
        catch(Exception e) when(e is NetworkInformationException or System.ComponentModel.Win32Exception or InvalidOperationException or ArgumentException)
        { return new("",Underlay.Unknown,notified); }
    }
    private void Changed()
    {
        long stamp=Environment.TickCount64;
        long current=Interlocked.Increment(ref sequence);
        ThreadPool.QueueUserWorkItem(_=>{
            var observation=Read(stamp);
            if(Interlocked.Read(ref sequence)==current) Volatile.Read(ref report)?.Invoke(observation);
        });
    }
    public void NetworkConnectionConnectivityChanged(Guid id,int connectivity)=>Changed();
    public void NetworkConnectionPropertyChanged(Guid id,int flags)=>Changed();
    private void AddressChanged(object? sender,EventArgs args)=>Changed();
    private void AvailabilityChanged(object? sender,NetworkAvailabilityEventArgs args)=>Changed();
    public void Dispose()
    {
        Volatile.Write(ref report,null);
        NetworkChange.NetworkAddressChanged-=AddressChanged;
        NetworkChange.NetworkAvailabilityChanged-=AvailabilityChanged;
        if(cookie!=0) try { subscription?.Unadvise(cookie); } catch(COMException) { }
    }
}
