using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using Microsoft.Win32;
using System.Security.Principal;

namespace PersonalVpn;

// Device lifetime is independent of every GUI / protocol / capture session.
public static class AdapterService
{
    public const string ServiceName = "PersonalVpnService";
    public const string AdapterName = "PersonalVPN";
    internal static int BootstrapAttempts { get; private set; }
    internal static string? BootstrapRecovery { get; private set; }
    public static Guid RequestedId => new(MD5.HashData(Encoding.UTF8.GetBytes("wintun" + AdapterName)));
    private static readonly ManualResetEvent stop = new(false);
    private static readonly MainCallback main = ServiceMain;
    private static readonly ControlCallback control = HandleControl;
    private static IntPtr statusHandle;
    private static readonly object Controls = new();
    private const uint Stopped=1, StartPending=2, StopPending=3, Running=4, ResetPolicy=128;
    private static readonly AutoResetEvent reset = new(false);
    private static bool protectedSession;
    private static uint phase, checkpoint;
    internal static void Trace(string message)
    {
#if PEREGRINE_LAB
        lock (stop)
            System.IO.File.AppendAllText(System.IO.Path.Combine(AppContext.BaseDirectory,"scm-trace.txt"),
                $"{DateTime.UtcNow:O} pid={Environment.ProcessId} {message}{Environment.NewLine}");
#endif
    }
    internal static void Retain(bool retain)
    {
        lock (Controls)
        {
            if (retain && stop.WaitOne(0)) throw new InvalidOperationException("Service stopping");
            protectedSession = retain;
            if (phase==Running && !stop.WaitOne(0)) SetStatus(Running);
        }
    }
    [UnmanagedFunctionPointer(CallingConvention.Winapi)] private delegate void MainCallback(uint argc, IntPtr argv);
    [UnmanagedFunctionPointer(CallingConvention.Winapi)] private delegate uint ControlCallback(uint command, uint eventType, nint eventData, nint context);
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] private struct Entry
    { [MarshalAs(UnmanagedType.LPWStr)] public string? Name; public IntPtr Main; }
    [StructLayout(LayoutKind.Sequential)] private struct Status
    { public uint Type, State, Accepted, Exit, SpecificExit, Checkpoint, WaitHint; }
    private static void SetStatus(uint state, uint error = 0)
    {
        lock (Controls)
        {
            if (phase==Stopped || (phase==StopPending && state==Running)) return;
            bool pending=state is StartPending or StopPending;
            checkpoint = pending ? phase==state ? checkpoint+1 : 1 : 0;
            var status = new Status {
                Type=0x10, State=state, Accepted=state==Running ? protectedSession ? 4u : 5u : 0u,
                Exit=error, Checkpoint=checkpoint, WaitHint=state switch {
                    StartPending => PeregrineSpec.ADAPTER_READY_TIMEOUT_MS,
                    StopPending => PeregrineSpec.SERVICE_STOP_TIMEOUT_MS, _ => 0 }
            };
            Trace($"status={state} accepted={status.Accepted} checkpoint={checkpoint} hint={status.WaitHint} exit={error}");
            if (!SetServiceStatus(statusHandle, ref status)) throw new Win32Exception();
            phase=state;
        }
    }
    public static int Run()
    {
        var entries = new[] { new Entry { Name = ServiceName, Main = Marshal.GetFunctionPointerForDelegate(main) }, new Entry() };
        bool result = StartServiceCtrlDispatcher(entries); GC.KeepAlive(main); GC.KeepAlive(control);
        return result ? 0 : Marshal.GetLastWin32Error();
    }
    private static WintunAdapter OpenOrCreate()
    {
        WintunAdapter adapter;
        try { adapter = new WintunAdapter(AdapterName, RequestedId, openExisting: true); }
        catch (Win32Exception e) when (e.NativeErrorCode is 1168 or 2)
        {
            adapter = new WintunAdapter(AdapterName, RequestedId);
        }
        try
        {
            // A retiring legacy instance can still be visible by name. Before
            // publishing the pipe, require a second handle to the same link.
            using var probe = new WintunAdapter(AdapterName, RequestedId, openExisting: true);
            if (probe.Luid != adapter.Luid || probe.DriverVersion == 0)
                throw new Win32Exception(1168, "Adapter identity not ready.");
            return adapter;
        }
        catch { adapter.Dispose(); throw; }
    }
    private static void ServiceMain(uint argc, IntPtr argv)
    {
        statusHandle = RegisterServiceCtrlHandlerEx(ServiceName, control, 0);
        if (statusHandle==0) return;
        WintunAdapter? adapter=null;
        uint exit=0;
        try
        {
            SetStatus(StartPending);
            // SCM may also be needed by Wintun's driver installation. Release
            // the SCM startup lock before opening the device. The authenticated
            // pipe, rather than the SCM state, indicates session readiness.
            if (RuntimeSession.Present) protectedSession=true;
            SetStatus(Running);
            var opening=Stopwatch.StartNew();
            while (adapter==null)
            {
                try { adapter=OpenOrCreate(); }
                catch (Win32Exception ex) when (opening.ElapsedMilliseconds < PeregrineSpec.ADAPTER_READY_TIMEOUT_MS)
                {
                    Trace("waiting for adapter " + ex.NativeErrorCode);
                    Thread.Sleep(PeregrineSpec.CORE_CRASH_BACKOFF_MS);
                }
            }
            using var stopping = new CancellationTokenSource();
            var host = new PersonalVpnService(adapter.Luid);
            var pipe = host.Listen(stopping.Token);
            while (WaitHandle.WaitAny(new WaitHandle[] { stop,reset })==1) host.Reset();
            stopping.Cancel();
            try { pipe.GetAwaiter().GetResult(); } catch (OperationCanceledException) { }
            SetStatus(StopPending);
            host.StopForScm().GetAwaiter().GetResult();
            SetStatus(StopPending);
        }
        catch (Exception error)
        {
            Trace("shutdown/start error " + error.GetType().Name + " hr=" + error.HResult);
            exit=error is Win32Exception ex && ex.NativeErrorCode!=0 ? (uint)ex.NativeErrorCode : 31;
        }
        try { adapter?.Dispose(); }
        catch { exit=31; }
        SetStatus(Stopped,exit);
    }
    private static uint HandleControl(uint command,uint eventType,nint eventData,nint context)
    {
        lock (Controls)
        {
            Trace($"control={command} previous={phase} retained={protectedSession}");
            if (command==4) return 0; // INTERROGATE must never change phase.
            if (phase!=Running) return 1061;
            if (command==ResetPolicy) { reset.Set(); return 0; }
            if (command is not (1 or 5)) return 120;
            if (command==1 && protectedSession) return 1052;
            SetStatus(StopPending);
            stop.Set();
            return 0;
        }
    }
    [StructLayout(LayoutKind.Sequential)] private struct FailureActions
    {
        internal uint ResetPeriod;
        internal nint RebootMessage, Command;
        internal uint Count;
        internal nint Actions;
    }
    [StructLayout(LayoutKind.Sequential)] private struct RecoveryAction { internal uint Type, Delay; }
    private static void ConfigureRecovery(nint service)
    {
        // SCM repeats the last action on subsequent unexpected exits.
        nint action=Marshal.AllocHGlobal(Marshal.SizeOf<RecoveryAction>());
        try
        {
            Marshal.StructureToPtr(new RecoveryAction { Type=1, Delay=PeregrineSpec.SERVICE_RESTART_MS },action,false);
            var failure=new FailureActions { ResetPeriod=PeregrineSpec.SERVICE_FAILURE_RESET_S,Count=1,Actions=action };
            if (!ChangeServiceConfig2(service,2,ref failure)) throw new Win32Exception();
        }
        finally { Marshal.FreeHGlobal(action); }
    }
    public static uint InstallAndStart()
    {
        BootstrapAttempts = 1; BootstrapRecovery = null;
        if (!WintunAdapter.IsAdministrator) throw new InvalidOperationException("Administrator required to install the adapter service.");
        IntPtr manager = OpenSCManager(null, null, 3);
        if (manager == IntPtr.Zero) throw new Win32Exception();
        IntPtr service = IntPtr.Zero;
        try
        {
            string path = "\"" + Environment.ProcessPath + "\" --adapter-service";
            service = OpenService(manager, ServiceName, 0xF01FF);
            if (service == IntPtr.Zero)
            {
                if (Marshal.GetLastWin32Error() != 1060) throw new Win32Exception();
                service = CreateService(manager, ServiceName, "Personal VPN persistent adapter", 0xF01FF, 0x10, 2, 1, path, null, IntPtr.Zero, null, null, null);
                if (service == IntPtr.Zero) throw new Win32Exception();
            }
            else
            {
                string? previous = Registry.GetValue(@"HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Services\PersonalVpnService", "ImagePath", null) as string;
                if (!string.Equals(previous, path, StringComparison.OrdinalIgnoreCase))
                {
                    foreach (var nic in System.Net.NetworkInformation.NetworkInterface.GetAllNetworkInterfaces())
                        if (nic.Name == AdapterName && System.Linq.Enumerable.Any(nic.GetIPProperties().UnicastAddresses, x => x.Address.ToString() == "172.28.255.1"))
                            throw new InvalidOperationException("Disconnect the active TUN session before updating the adapter service.");
                    StopService(service);
                }
                if (!ChangeServiceConfig(service, 0xffffffff, 2, 0xffffffff, path, null, IntPtr.Zero, null, null, null, null)) throw new Win32Exception();
            }
            ConfigureRecovery(service);
            using var installer = WindowsIdentity.GetCurrent();
            if (!installer.IsSystem)
                Registry.SetValue(PersonalVpnService.Key, "OwnerSid", installer.User!.Value);
            bool startedHere = Start(service);
            try { return VerifyBootstrap(service); }
            catch (AdapterReadinessException error) when (startedHere)
            {
                // Only retry our own failed bootstrap. A stale legacy device can
                // disappear *after* the service opened it. A running service must
                // positively identify as idle before a single controlled restart.
                var current=Query(service);
                if (current.Status.State != Stopped)
                {
                    if (current.Status.State!=Running || (current.Status.Accepted & 1)==0 ||
                        current.Pid==0 || current.Pid!=error.Pid || error.DeviceError!=1168 ||
                        ReadService() is not { State:"Disconnected", CorePid:0, Locks:0 } ||
                        RuntimeSession.Present || HasActiveCapture || PhysicalGuard.InstalledCount()!=0 ||
                        Query(service).Pid!=current.Pid) throw;
                    StopService(service);
                }
                BootstrapAttempts = 2; BootstrapRecovery = error.Message;
                Thread.Sleep(500); Start(service);
                return VerifyBootstrap(service);
            }
        }
        finally { if (service != IntPtr.Zero) CloseServiceHandle(service); CloseServiceHandle(manager); }
    }
    private const string LegacyName = "PersonalVPNAdapter";
    private static void StopLegacy(IntPtr manager, bool retire)
    {
        // Do not operate on a service based on its name alone. Validate the
        // registered, quoted executable, fixed arguments and 0.x package.
        IntPtr legacy=OpenService(manager,LegacyName,retire ? 0x10024U : 0x24U);
        if (legacy==IntPtr.Zero)
        {
            int code=Marshal.GetLastWin32Error();
            if(code==1060) return;
            throw new Win32Exception(code);
        }
        try
        {
            string? cmd=Registry.GetValue(@"HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Services\"+LegacyName,"ImagePath",null) as string;
            const string suffix="\" --adapter-service";
            if(cmd==null || !cmd.StartsWith('"') || !cmd.EndsWith(suffix,StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Unrecognized legacy service registration");
            var exe=cmd[1..^suffix.Length];
            var folder=Path.GetDirectoryName(exe);
            if(folder==null || !Path.IsPathFullyQualified(exe) ||
                !string.Equals(Path.Combine(Path.GetFullPath(folder),"PersonalVPN.exe"),exe,StringComparison.OrdinalIgnoreCase) ||
                !File.Exists(exe) || !File.Exists(Path.Combine(folder,"cores","wintun.dll")) ||
                !File.ReadAllText(Path.Combine(folder,"CLIENT-VERSION.txt")).Trim().StartsWith("0.",StringComparison.Ordinal))
                throw new InvalidOperationException("Cannot verify legacy adapter service ownership");
            StopService(legacy);
            if(retire && !DeleteService(legacy)) throw new Win32Exception();
        }
        finally { CloseServiceHandle(legacy); }
    }
    public static void StopForUpgrade(bool retireLegacy=false)
    {
        if (RuntimeSession.Present || HasActiveCapture) throw new InvalidOperationException("Disconnect the active Personal VPN TUN session before updating its service.");
        IntPtr manager = OpenSCManager(null, null, 1);
        if (manager == IntPtr.Zero) throw new Win32Exception();
        IntPtr service=IntPtr.Zero;
        try
        {
            StopLegacy(manager,retireLegacy);
            service=OpenService(manager,ServiceName,0x24);
            if (service == IntPtr.Zero) { if (Marshal.GetLastWin32Error() != 1060) throw new Win32Exception(); return; }
            StopService(service);
        }
        finally { if (service != IntPtr.Zero) CloseServiceHandle(service); CloseServiceHandle(manager); }
    }
    public static bool HasActiveCapture
    {
        get
        {
            foreach (var nic in System.Net.NetworkInformation.NetworkInterface.GetAllNetworkInterfaces())
                if (nic.Name == AdapterName && System.Linq.Enumerable.Any(nic.GetIPProperties().UnicastAddresses, x => x.Address.ToString() == "172.28.255.1"))
                    return true;
            return false;
        }
    }
    private static ProcessStatus Query(nint service)
    {
        if (!QueryServiceStatusEx(service,0,out var status,Marshal.SizeOf<ProcessStatus>(),out _))
            throw new Win32Exception();
        return status;
    }
    private static void StopService(IntPtr service)
    {
        var clock=Stopwatch.StartNew();
        bool requested=false;
        uint previousPid=0;
        while (clock.ElapsedMilliseconds < PeregrineSpec.SERVICE_STOP_TIMEOUT_MS)
        {
            var current=Query(service);
            var status=current.Status;
            if (current.Pid!=0 && status.State==Running)
            {
                if (previousPid!=0 && previousPid!=current.Pid)
                    throw new InvalidOperationException("Unexpected service restart during stop");
                previousPid=current.Pid;
            }
            if (status.State==Stopped)
            {
                if (status.Exit!=0 || status.SpecificExit!=0)
                    throw new InvalidOperationException($"Service stopped with error {status.Exit}/{status.SpecificExit}");
                if (previousPid!=0)
                {
                    try
                    {
                        using var process=Process.GetProcessById((int)previousPid);
                        int left=Math.Max(0,PeregrineSpec.SERVICE_STOP_TIMEOUT_MS-(int)clock.ElapsedMilliseconds);
                        if (!process.WaitForExit(left)) throw new TimeoutException("SCM process exit timed out");
                    }
                    catch (ArgumentException) { } // process already reaped
                }
                return;
            }
            if (status.State==StopPending) requested=true;
            else if (status.State==Running && !requested && (status.Accepted&1)!=0)
            {
                if (!ControlService(service,1,out _))
                {
                    int code=Marshal.GetLastWin32Error();
                    if (code is not (1061 or 1062)) throw new Win32Exception(code);
                    var raced=Query(service).Status;
                    Console.WriteLine($"SCM STOP returned {code}, observed state={raced.State}");
                    if (raced.State is not (StopPending or Stopped)) throw new Win32Exception(code);
                }
                requested=true;
            }
            else if (status.State is not (Running or StartPending))
                throw new InvalidOperationException($"Unexpected SCM state {status.State}");
            Thread.Sleep(100);
        }
        throw new TimeoutException("Service did not stop cleanly within its deadline");
    }

    // Admin-only reset. An active service serializes teardown with start and
    // retry. Never delete locks from under a running core.
    public static void ResetWfp()
    {
        if (!WintunAdapter.IsAdministrator) throw new UnauthorizedAccessException();
        IntPtr manager=OpenSCManager(null,null,1);
        if (manager==0) throw new Win32Exception();
        IntPtr service=0;
        try
        {
            service=OpenService(manager,ServiceName,0x104);
            if (service==0 && Marshal.GetLastWin32Error()!=1060) throw new Win32Exception();
            var clock=Stopwatch.StartNew();
            bool requested=false;
            while (service!=0)
            {
                if (clock.ElapsedMilliseconds>=PeregrineSpec.SERVICE_STOP_TIMEOUT_MS)
                    throw new TimeoutException("WFP reset not acknowledged");
                var current=Query(service).Status;
                if (current.State==Stopped) break;
                if (current.State==Running)
                {
                    if (!requested)
                    {
                        if (!ControlService(service,ResetPolicy,out _)) throw new Win32Exception();
                        requested=true;
                    }
                    else if ((current.Accepted&1)!=0 && !RuntimeSession.Present && PhysicalGuard.InstalledCount()==0) return;
                }
                Thread.Sleep(100);
            }
            PhysicalNetworkLease.ForService().Restore();
            RuntimeSession.Forget();
            PhysicalGuard.Clear();
        }
        finally { if (service!=0) CloseServiceHandle(service); CloseServiceHandle(manager); }
    }
    public static void Uninstall()
    {
        string? path = Registry.GetValue(@"HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Services\PersonalVpnService", "ImagePath", null) as string;
        if (!string.Equals(path, "\"" + Environment.ProcessPath + "\" --adapter-service", StringComparison.OrdinalIgnoreCase)) return; // An older uninstaller must not stop a newer installation.
        IntPtr manager = OpenSCManager(null, null, 1);
        if (manager == IntPtr.Zero) throw new Win32Exception();
        IntPtr service = OpenService(manager, ServiceName, 0x10024);
        try { if (service == IntPtr.Zero) throw new Win32Exception(); ResetWfp(); StopService(service); if (!DeleteService(service)) throw new Win32Exception(); }
        finally { if (service != IntPtr.Zero) CloseServiceHandle(service); CloseServiceHandle(manager); }
    }
    public static void EnsureRunning()
    {
        IntPtr manager = OpenSCManager(null, null, 1);
        if (manager == IntPtr.Zero) throw new Win32Exception();
        IntPtr service = IntPtr.Zero;
        try
        {
            service = OpenService(manager, ServiceName, 0x14);
            if (service == IntPtr.Zero) throw new InvalidOperationException("Install the Windows setup package to prepare the persistent adapter service.");
            Start(service);
            VerifyBootstrap(service);
        }
        finally { if (service != IntPtr.Zero) CloseServiceHandle(service); CloseServiceHandle(manager); }
    }
    private static bool Start(IntPtr service)
    {
        if (StartService(service, 0, IntPtr.Zero)) return true;
        if (Marshal.GetLastWin32Error() != 1056) throw new Win32Exception();
        return false;
    }
    private static SessionReply ReadService() =>
        SessionChannel.Call(new("status",Guid.Empty), CancellationToken.None).GetAwaiter().GetResult();

    internal static uint BootstrapPid { get; private set; }
    private static uint VerifyBootstrap(nint service)
    {
        // SCM reports Running before device setup to release its startup lock.
        // WintunOpenAdapter also triggers orphan cleanup. Do not race that
        // operation against creation or legacy device removal.
        var clock=Stopwatch.StartNew();
        int lastCode=0;
        uint readyPid=0;
        while (clock.ElapsedMilliseconds < 3 * PeregrineSpec.ADAPTER_READY_TIMEOUT_MS)
        {
            var current=Query(service);
            if (current.Status.State==Stopped) break;
            if (current.Status.State==Running && current.Pid!=0)
            {
                try
                {
                    if (readyPid!=current.Pid)
                    {
                        _=ReadService(); // authenticates the server PID with SCM
                        if (Query(service).Pid!=current.Pid) continue;
                        readyPid=current.Pid;
                    }
                    using var adapter = new WintunAdapter(AdapterName, RequestedId, openExisting:true);
                    uint version=adapter.DriverVersion;
                    var live=Query(service);
                    if (version!=0 && adapter.Luid!=0 && live.Status.State==Running && live.Pid==readyPid)
                    {
                        BootstrapPid=readyPid;
                        return version;
                    }
                }
                catch (Win32Exception ex) { lastCode=ex.NativeErrorCode; }
                catch (Exception ex) when (ex is OperationCanceledException or IOException or TimeoutException)
                { readyPid=0; }
            }
            Thread.Sleep(100);
        }
        var final=Query(service);
        throw new AdapterReadinessException($"Adapter bootstrap failed. Device error: {lastCode}. Pipe PID: {readyPid}. SCM: {final.Status.State}, PID: {final.Pid}, exit: {final.Status.Exit}/{final.Status.SpecificExit}.",readyPid,lastCode);
    }
    private sealed class AdapterReadinessException(string message,uint pid=0,int code=0) : InvalidOperationException(message)
    {
        internal uint Pid => pid;
        internal int DeviceError => code;
    }
    [StructLayout(LayoutKind.Sequential)] private struct ProcessStatus { public Status Status; public uint Pid, Flags; }
    public static uint ProcessId
    {
        get
        {
            IntPtr manager = OpenSCManager(null, null, 1);
            if (manager == IntPtr.Zero) throw new Win32Exception();
            IntPtr service = OpenService(manager, ServiceName, 4);
            try
            {
                if (service == IntPtr.Zero || !QueryServiceStatusEx(service, 0, out var status, Marshal.SizeOf<ProcessStatus>(), out _)) throw new Win32Exception();
                return status.Pid;
            }
            finally { if (service != IntPtr.Zero) CloseServiceHandle(service); CloseServiceHandle(manager); }
        }
    }
    [DllImport("advapi32.dll", SetLastError = true)] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool QueryServiceStatusEx(IntPtr service, uint level, out ProcessStatus status, int size, out int needed);
    public static Guid CurrentId()
    {
        using var adapter = new WintunAdapter(AdapterName, RequestedId, openExisting: true);
        return adapter.AdapterId;
    }
    [DllImport("advapi32.dll", EntryPoint = "StartServiceCtrlDispatcherW", CharSet = CharSet.Unicode, SetLastError = true)] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool StartServiceCtrlDispatcher([In] Entry[] entries);
    [DllImport("advapi32.dll", EntryPoint = "RegisterServiceCtrlHandlerExW", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)] private static extern IntPtr RegisterServiceCtrlHandlerEx(string name, ControlCallback callback, nint context);
    [DllImport("advapi32.dll", EntryPoint = "ChangeServiceConfig2W", ExactSpelling = true, SetLastError = true)] private static extern bool ChangeServiceConfig2(nint service, uint level, ref FailureActions info);
    [DllImport("advapi32.dll", SetLastError = true)] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool SetServiceStatus(IntPtr handle, ref Status status);
    [DllImport("advapi32.dll", EntryPoint = "OpenSCManagerW", CharSet = CharSet.Unicode, SetLastError = true)] private static extern IntPtr OpenSCManager(string? machine, string? database, uint access);
    [DllImport("advapi32.dll", EntryPoint = "OpenServiceW", CharSet = CharSet.Unicode, SetLastError = true)] private static extern IntPtr OpenService(IntPtr manager, string name, uint access);
    [DllImport("advapi32.dll", EntryPoint = "CreateServiceW", CharSet = CharSet.Unicode, SetLastError = true)] private static extern IntPtr CreateService(IntPtr manager, string name, string display, uint access, uint type, uint start, uint error, string path, string? group, IntPtr tag, string? dependencies, string? account, string? password);
    [DllImport("advapi32.dll", EntryPoint = "ChangeServiceConfigW", CharSet = CharSet.Unicode, SetLastError = true)] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool ChangeServiceConfig(IntPtr service, uint type, uint start, uint error, string path, string? group, IntPtr tag, string? dependencies, string? account, string? password, string? display);
    [DllImport("advapi32.dll", EntryPoint = "StartServiceW", SetLastError = true)] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool StartService(IntPtr service, uint count, IntPtr arguments);
    [DllImport("advapi32.dll", SetLastError = true)] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool ControlService(IntPtr service, uint control, out Status status);
    [DllImport("advapi32.dll", SetLastError = true)] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool QueryServiceStatus(IntPtr service, out Status status);
    [DllImport("advapi32.dll", SetLastError = true)] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool DeleteService(IntPtr service);
    [DllImport("advapi32.dll")] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool CloseServiceHandle(IntPtr handle);
}
