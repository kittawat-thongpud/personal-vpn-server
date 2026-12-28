using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json.Nodes;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace PersonalVpn;

// Only teardown failures may keep capture recovery blocked. A core exit racing
// with a cancelled connection attempt is an ordinary runtime result, not proof
// that routes / DNS / proxy failed to restore.
internal sealed class CaptureCleanupException : Exception
{
    internal CaptureCleanupException(string message, Exception error) : base(message, error) { }
}

// All children belong to a kill-on-close job: a GUI crash must not leave listeners behind.
public sealed class ProcessJob : IDisposable
{
    private readonly IntPtr handle;
    public ProcessJob()
    {
        handle = CreateJobObject(IntPtr.Zero, null);
        if (handle == IntPtr.Zero) throw new Win32Exception();
        var limits = new ExtendedLimits();
        limits.BasicLimitInformation.LimitFlags = 0x2000; // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        int size = Marshal.SizeOf<ExtendedLimits>();
        IntPtr pointer = Marshal.AllocHGlobal(size);
        try
        {
            Marshal.StructureToPtr(limits, pointer, false);
            if (!SetInformationJobObject(handle, 9, pointer, (uint)size)) throw new Win32Exception();
        }
        finally { Marshal.FreeHGlobal(pointer); }
    }
    public void Add(Process process)
    {
        if (!AssignProcessToJobObject(handle, process.Handle))
        {
            try { process.Kill(true); } catch (InvalidOperationException) { }
            throw new InvalidOperationException("Could not supervise the VPN core safely.");
        }
    }
    public void Dispose() { CloseHandle(handle); }
    [StructLayout(LayoutKind.Sequential)] private struct BasicLimits
    {
        public long PerProcessUserTimeLimit, PerJobUserTimeLimit;
        public uint LimitFlags;
        public UIntPtr MinimumWorkingSetSize, MaximumWorkingSetSize;
        public uint ActiveProcessLimit;
        public UIntPtr Affinity;
        public uint PriorityClass, SchedulingClass;
    }
    [StructLayout(LayoutKind.Sequential)] private struct IoCounters { public ulong A, B, C, D, E, F; }
    [StructLayout(LayoutKind.Sequential)] private struct ExtendedLimits
    {
        public BasicLimits BasicLimitInformation;
        public IoCounters IoInfo;
        public UIntPtr ProcessMemoryLimit, JobMemoryLimit, PeakProcessMemoryUsed, PeakJobMemoryUsed;
    }
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern IntPtr CreateJobObject(IntPtr security, string? name);
    [DllImport("kernel32.dll", SetLastError = true)] private static extern bool SetInformationJobObject(IntPtr job, int info, IntPtr data, uint length);
    [DllImport("kernel32.dll", SetLastError = true)] private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll")] private static extern bool CloseHandle(IntPtr handle);
}

public sealed class OwnedCore : IDisposable
{
    public Process Process { get; }
    public string Name { get; }
    private string startupDiagnostic = "";
    public string StartupDiagnostic => startupDiagnostic;
    private readonly Task reader;
    private readonly Task errorReader;
    private readonly SessionLog log;
    private readonly string? hysteriaContext;
    private readonly Dictionary<string, long> hysteriaResults = new();
    private volatile bool stopping;
    private int errorCount;
    public OwnedCore(ProcessJob job, string binary, string[] arguments, SessionLog log, string? hysteriaContext = null)
    {
        this.log = log; Name = Path.GetFileNameWithoutExtension(binary);
        this.hysteriaContext = hysteriaContext;
        var info = new ProcessStartInfo(binary) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true, WorkingDirectory = AppContext.BaseDirectory };
        if (Name == "sing-box") { info.CreateNoWindow = false; info.WindowStyle = ProcessWindowStyle.Hidden; }
        foreach (string arg in arguments) info.ArgumentList.Add(arg);
        foreach (string variable in info.Environment.Keys.Where(x => x.StartsWith("HYSTERIA_", StringComparison.OrdinalIgnoreCase) || x.StartsWith("XRAY_", StringComparison.OrdinalIgnoreCase)).ToArray())
            info.Environment.Remove(variable);
        info.Environment["HYSTERIA_DISABLE_UPDATE_CHECK"] = "1";
        if (hysteriaContext != null) info.ArgumentList.Add("--log-format=json");
        Process = Process.Start(info) ?? throw new InvalidOperationException("VPN core failed to launch.");
        job.Add(Process);
        reader = Drain(Process.StandardOutput);
        errorReader = Drain(Process.StandardError);
        log.Add("INFO", "backend.core_started", Name + " started (owned child).");
    }
    private async Task Drain(StreamReader stream)
    {
        // Fixed-size reads also bound a malicious or broken core's unterminated line.
        char[] buffer = new char[1024];
        var jsonLine = hysteriaContext != null ? new StringBuilder() : null;
        bool oversized = false;
        try
        {
            int count;
            while ((count = await stream.ReadAsync(buffer, 0, buffer.Length)) > 0)
            {
                if (jsonLine != null)
                {
                    for (int index = 0; index < count; index++)
                    {
                        char value = buffer[index];
                        if (value == '\n')
                        {
                            if (!oversized && !stopping && jsonLine.Length != 0) ReportHysteria(jsonLine.ToString());
                            jsonLine.Clear();
                            oversized = false;
                        }
                        else if (jsonLine.Length < 4096 && !oversized) jsonLine.Append(value);
                        else oversized = true;
                    }
                    continue;
                }
                var line = new string(buffer, 0, count).ToLowerInvariant();
                if (Name == "sing-box" && Environment.GetEnvironmentVariable("CI") == "true") startupDiagnostic = (startupDiagnostic + line)[^Math.Min(4096, startupDiagnostic.Length + line.Length)..];
                if (Name == "sing-box" && (line.Contains("forwarding") || line.Contains("weak host") || line.Contains("unsafe interface binding")))
                {
                    if (Interlocked.Increment(ref errorCount) <= 20) log.Add("WARN", "backend.interface_binding", "Physical interface binding conflict; capture cannot safely bypass this interface. Inspect network sharing and reconnect.");
                    continue;
                }
                if (!(line.Contains("error") || line.Contains("fatal") || line.Contains("failed"))) continue;
                if (Interlocked.Increment(ref errorCount) > 20) continue;
                string category = line.Contains("certificate") || line.Contains("pinsha") ? "TLS / certificate verification failed."
                    : line.Contains("auth") ? "Authentication failed."
                    : line.Contains("timeout") ? "Network / handshake timed out." : "Core reported an error; health verification will decide connection state.";
                // No raw core output, credentials, URLs or configuration text enter session logs.
                log.Add("WARN", "backend.core_result", Name + ": " + category);
            }
        }
        catch (IOException) { }
        catch (ObjectDisposedException) { }
    }
    private void ReportHysteria(string line)
    {
        string? result = HysteriaDiagnostics.Classify(line);
        if (result == null || stopping) return;
        lock (hysteriaResults)
        {
            if (hysteriaResults.TryGetValue(result, out long previous) && Stopwatch.GetElapsedTime(previous) < TimeSpan.FromSeconds(15)) return;
            hysteriaResults[result] = Stopwatch.GetTimestamp();
        }
        log.Add(result == "authenticated" ? "INFO" : "WARN", "backend.hysteria_transport", $"{hysteriaContext}; result={result}");
    }
    internal void MarkStopping() => stopping = true;
    public bool Exited => Process.HasExited;
    public void Dispose()
    {
        MarkStopping();
        try { if (!Process.HasExited && Name == "sing-box") ConsoleStop.Try(Process);
            if (!Process.HasExited) { Process.Kill(true); Process.WaitForExit(3000); } }
        catch (InvalidOperationException) { }
        try { Task.WaitAll(new[] { reader, errorReader }, 1000); } catch (AggregateException) { }
        Process.Dispose();
        log.Add("INFO", "backend.core_stopped", Name + " stopped.");
    }
}

// The desktop controls a service session. Only WinINet and UI state live here.
public sealed class Backend : IAsyncDisposable
{
    private readonly SemaphoreSlim lifecycle = new(1);
    private CancellationTokenSource? monitor;
    private SystemProxyLease? proxy;
    private Guid session;
    private long generation, commandRevision;
    private string? previousDiagnosis;
    internal async Task DiagnoseOnce()
    {
        if(!Running) return;
        var id=session;
        Log.Add("INFO","backend.diagnose.start","trigger=explicit_user scope=physical_path,captive_portal");
        var result=await SessionChannel.Call(new("diagnose",id),CancellationToken.None);
        if(id!=session || result.Session!=session || result.Diagnosis==null)
            throw new InvalidOperationException("Check unavailable. Verify the active network.");
        previousDiagnosis=null;
        ObserveDiagnosis(result);
    }
    private void ObserveDiagnosis(SessionReply reply)
    {
        if(reply.Diagnosis is not {} result || previousDiagnosis==result) return;
        previousDiagnosis=result;
        if(result!="Checking") Log.Add("INFO","backend.diagnose.result","trigger=explicit_user "+result);
    }
    private string? lastMode, previousHealth;
    private string? lastPhase;
    internal static string? HealthStage(string scope,string? failed,int status)
    {
        if(scope is not ("outbound" or "capture")) return null;
        if(failed is "dns" or "dial" or "tls" or "ttfb" or "body") return scope+" · "+failed;
        if(status is >= 300 and <= 599) return scope+" · HTTP "+status;
        return null;
    }
    private int previousLeasedRows;
    private long previousSignal;
    private int lastPrefixes;
    private Settings? active;
    private int corePid;
    public SessionLog Log { get; } = new();
    public TrafficMeter Traffic { get; } = new();
    public string State { get; private set; } = "Disconnected";
    public long? RetryDue { get; private set; }
    private string? proxyStatus;
    public string Caption
    {
        get
        {
            if (State=="Connected" && proxyStatus=="ProxyListenerMissing")
                return "Check Windows proxy · local proxy unavailable";
            string cause = Detail switch
            {
                "EndpointTls" => "Server TLS check failed",
                "EndpointDial" => "Server connection failed",
                "PinRejected" => "Server identity mismatch",
                "AuthRejected" => "Authentication rejected",
                "ServerIpRequired" => "Enter a server IP in Profiles",
                "PolicyUnavailable" => "Tunnel protection unavailable",
                "ConfigInvalid" => "Check the selected profile",
                "LinkDown" => "Network disconnected",
                "WanUnavailable" => "Internet unavailable",
                "UserCancelled" => "Cancelled",
                "ConnectivityUnknown" => "Checking Internet access",
                "Revoked" => "VPN permission revoked",
                "" or "Ready" => State switch
                {
                    "Verifying" => "Confirming the VPN exit",
                    "Connecting" => "Opening the tunnel",
                    "Connected" => "VPN exit verified",
                    "Disconnected" => "Ready to connect",
                    _ => "Waiting for service status"
                },
                _ => Detail
            };
            return State == "Reconnecting" && RetryDue is long due
                ? $"{cause} · retry in {Math.Max(0, (due - Environment.TickCount64 + 999) / 1000)}s" : cause;
        }
    }
    public string Detail { get; private set; } = "Ready";
    public string ExitIp { get; private set; } = "—";
    public Settings? Active => active?.Snapshot();
    internal ServerProfile? AppliedProfile => active?.Profiles.FirstOrDefault(x=>x.Id==active.SelectedId);
    internal string? AppliedProtocol => active?.Protocol;
    public bool Running => session != Guid.Empty;
    public string NativeTunDiagnostic => Detail;
    public string CaptureStatus { get; private set; } = "Not captured";
    public static string VerifyCore(string name) => CoreIntegrity.Verify(name);

    private void Observe(SessionReply reply)
    {
        if (reply.Session!=session || reply.Generation < generation) return;
        ObserveDiagnosis(reply);
        if (reply.Generation!=generation)
        {
            if (generation!=0) Log.Add("WARN","backend.retry","Core generation changed");
            generation=reply.Generation;
            Traffic.BeginCore();
        }
        corePid=reply.CorePid;
        if (reply.LeasedRows!=previousLeasedRows)
        {
            previousLeasedRows=reply.LeasedRows;
            Log.Add("INFO","backend.underlay",$"generation={reply.Generation} leased_rows={reply.LeasedRows}");
        }
        if(reply.NetworkEventMs>0 && previousSignal!=reply.NetworkEventMs)
        {
            previousSignal=reply.NetworkEventMs;
            Log.Add("INFO","backend.underlay",$"generation={reply.Generation} os_event_to_observer_ms={Environment.TickCount64-previousSignal} ncsi_detection_ms=unknown transport={reply.Transport} signal={reply.PhysicalSignal}");
        }
        if(reply.HealthTrace!=null && reply.HealthTrace!=previousHealth)
        {
            previousHealth=reply.HealthTrace;
            lastPhase=null;
            using var trace=JsonDocument.Parse(previousHealth);
            foreach(string part in new[]{"outbound","capture"})
            {
                if(!trace.RootElement.TryGetProperty(part,out var value)) continue;
                var failed=value.TryGetProperty("failed_stage",out var stage)?stage.GetString():"";
                if(!Enum.TryParse<ProbeStage>(failed,out _)) failed=string.IsNullOrEmpty(failed)?"none":"connectivity_unknown";
                int status=value.TryGetProperty("http_status",out var code)?code.GetInt32():0;
                lastPhase=HealthStage(part,failed,status);
                var observed=new JsonObject();
                if(value.TryGetProperty("stages_ms",out var times))
                    foreach(var timing in times.EnumerateObject())
                        if(Enum.TryParse<ProbeStage>(timing.Name,out _) && timing.Value.TryGetInt64(out long ms)) observed[timing.Name]=ms;
                Log.Add("INFO","backend.health.trace",$"probe_scope={part} endpoint_dns=skipped generation={reply.Generation} failed_stage={failed} http_status={status} stages_ms={observed.ToJsonString()} retries={reply.Retries}");
            }
        }
        if (lastPrefixes!=reply.ExcludedPrefixes)
        {
            string current=reply.ExcludedPrefixes>0 ? "os_excluded" : "unavailable";
            Log.Add("INFO","backend.inspector.routing",$"bypass_mode={current} reason=verified_link_route generation={reply.Generation} prefixes={reply.ExcludedPrefixes} previous_count={lastPrefixes}");
            lastPrefixes=reply.ExcludedPrefixes;
        }
        if (reply.Bypass!=lastMode)
        {
            Log.Add("INFO","backend.inspector.routing",$"bypass_mode={reply.Bypass ?? "unavailable"} reason=policy_rules generation={reply.Generation} previous={lastMode ?? "none"}");
            lastMode=reply.Bypass;
        }
        if (reply.State=="Connected" && active is { SystemProxy:true, CaptureMode:"Proxy" })
            proxy ??= new SystemProxyLease(active.HttpPort,Log);
        string state = proxy is { IsCurrent:false } ? "Proxy conflict" : reply.State;
        string message=state switch {
            "CaptivePortal"=>"Sign in to Wi-Fi",
            "WaitingForNetwork"=>"No physical network available",
            "WaitingForInternet"=>"Network connected, waiting for Internet",
            "Paused" when reply.Reason=="UserCancelled"=>"Cancelled · protection retained",
            "ActionRequired" when reply.Reason=="SharingActive"=>"Internet sharing is active. Disconnect and stop sharing before using TUN.",
            "ActionRequired" when reply.Reason=="UnderlayBinding"=>"Cannot prepare the network adapter. Disconnect and check sharing settings.",
            "Paused" when reply.Reason=="RetryExhausted"=>"Retry stopped after 30 min · protection retained",
            "Degraded" or "Reconnecting" when reply.Reason=="CaptureMismatch"=>"Capture and VPN exit addresses differ",
            "Degraded" or "Reconnecting" when lastPhase!=null=>"Last check failed · "+lastPhase,
            "Degraded" or "Reconnecting"=>"VPN check failed · cause unknown",
            _=>reply.Reason
        };
        if (state!=State || message!=Detail)
            Log.Add("INFO","state."+state.ToLowerInvariant(),$"generation={reply.Generation} locks={reply.Locks} reason={reply.Reason}");
        if(reply.Due!=RetryDue && reply.Due is long next)
            Log.Add("INFO","recovery.scheduled",$"attempt={reply.Retries} delay_ms={Math.Max(0,next-Environment.TickCount64)} signal={reply.PhysicalSignal}");
        if(state!=State && state is "Verifying" or "Connected" or "Paused")
            Log.Add("INFO","recovery.status",$"trigger={reply.RecoveryTrigger} signal={reply.PhysicalSignal} transport={reply.Transport} attempt={reply.Retries}");
        RetryDue=reply.Due;
        State=state;
        Detail=message;
        ExitIp=reply.ExitIp.Length==0 ? "—" : reply.ExitIp;
        CaptureStatus = active?.CaptureMode=="TUN" ? $"TUN · {reply.Locks} locked apps" : "System proxy";
        Traffic.Update(reply.Sent,reply.Received);
    }

    private async Task ObserveSystemProxy(Guid id,CancellationToken token)
    {
        // A healthy service path does not prove that an app can reach a
        // configured local proxy. Inspect OS state only, never edit or dial it.
        try
        {
            while (!token.IsCancellationRequested && id==session)
            {
                string result=await Task.Run(TunProxyCheck.Read,token);
                if(token.IsCancellationRequested || session!=id) break;
                if(proxyStatus!=result)
                {
                    proxyStatus=result;
                    Log.Add(result=="ProxyListenerMissing" ? "WARN" : "INFO",
                        "backend.inspector.proxy","reason="+result);
                }
                await Task.Delay(TimeSpan.FromSeconds(20),token);
            }
        }
        catch(OperationCanceledException) when(token.IsCancellationRequested) { }
    }

    private async Task Monitor(Guid id,CancellationToken token)
    {
        proxyStatus=null;
        if(active?.CaptureMode=="TUN") _=ObserveSystemProxy(id,token);
        while (!token.IsCancellationRequested && id==session)
        {
            try
            {
                await Task.Delay(PeregrineSpec.SERVICE_POLL_MS,token);
                long before=Interlocked.Read(ref commandRevision);
                var reply=await SessionChannel.Call(new("status",id),token);
                if (before!=Interlocked.Read(ref commandRevision)) continue;
                if (token.IsCancellationRequested || session!=id) break;
                if (reply.Session!=id) throw new IOException("Lost service session");
                Observe(reply);
            }
            catch (OperationCanceledException) when (token.IsCancellationRequested) { break; }
            catch (Exception e)
            {
                if (token.IsCancellationRequested || session!=id) break;
                State="ActionRequired"; Detail="Cannot verify service protection";
                CaptureStatus="Unverified"; Traffic.Unavailable();
                Log.Add("WARN","service.status",e.GetType().Name);
            }
        }
    }

    public async Task AttachAsync(Settings saved)
    {
        using var deadline = new CancellationTokenSource(PeregrineSpec.PIPE_TIMEOUT_MS);
        try
        {
            var current=await SessionChannel.Call(new("status",Guid.Empty),deadline.Token);
            if (current.Session==Guid.Empty || Running) return;
            var snapshot=saved.Snapshot();
            snapshot.CaptureMode=current.Mode;
            snapshot.SystemProxy=current.Mode=="Proxy";
            session=current.Session; active=snapshot;
            monitor=new CancellationTokenSource();
            _=Monitor(session,monitor.Token);
            Observe(current);
        }
        catch (Exception e) when (e is OperationCanceledException or IOException or TimeoutException)
        {
            Log.Add("WARN","backend.service_unavailable",e.GetType().Name);
        }
    }
    private async Task Begin(Settings source,CancellationToken token)
    {
        var next=source.Snapshot();
        next.Validate();
        next.Profiles=[next.Selected];
        if(next.CaptureMode=="TUN" && next.Apps.Mode!="Disabled")
        {
            try
            {
                int changed=await Task.Run(()=>{
                    int count=AppFamilyMatcher.RefreshInstalledPaths(next.Apps,token);
                    AppFamilyMatcher.Prepare(next.Apps,token);
                    return count;
                },token);
                if(changed>0) Log.Add("INFO","backend.inspector.policy",$"reason=PackageUpdated updated={changed}");
            }
            catch(InvalidOperationException)
            {
                Log.Add("WARN","backend.inspector.policy","reason=AppPreflightFailed");
                throw;
            }
        }
        await lifecycle.WaitAsync(token);
        try
        {
            Policy.EnsureProxySafety(next.CaptureMode,next,active);
            token.ThrowIfCancellationRequested();
            var id=Running ? session : Guid.NewGuid();
            string previousState=State;
            State="Connecting";
            // Never abandon an admitted request because a UI token changed.
            // Cancel is a separate, acknowledged operation on the same id.
            var request=Running && JsonSerializer.Serialize(active)==JsonSerializer.Serialize(next)
                ? new SessionRequest("retry",id) : new SessionRequest("connect",id,next);
            SessionReply reply;
            try { reply=await SessionChannel.Call(request,CancellationToken.None); }
            catch { State=previousState; throw; }
            if (reply.Session!=id || reply.Reason is "Request rejected" or Policy.TunnelRequired)
            {
                State=previousState;
                if (Running && reply.Session==id && request.Configuration!=null && reply.RequiresDisconnect && reply.Reason=="Request rejected")
                {
                    Log.Add("INFO","backend.inspector.policy",$"reason=DisconnectRequired locks={reply.Locks}");
                    throw new ReconfigurationRequiredException();
                }
                Log.Add("WARN","backend.inspector.policy","reason=PolicyRejected");
                throw new InvalidOperationException(reply.Reason==Policy.TunnelRequired ? Policy.TunnelRequired :
                    "The service could not apply the rules. Check App Tunnel and Inspector. Existing protection has not been released.");
            }
            if (Running && request.Configuration!=null)
                Log.Add("INFO","backend.inspector.policy",$"strengthened locks={reply.Locks} generation={reply.Generation}");
            if (!Running) { generation=0; previousHealth=null; lastPhase=null; Traffic.Reset(); }
            monitor?.Cancel(); monitor?.Dispose();
            session=id; active=next;
            monitor=new CancellationTokenSource();
            _=Monitor(id,monitor.Token);
            Observe(reply);
        }
        finally { lifecycle.Release(); }
    }

    public Task StartAsync(Settings input, CancellationToken cancellation=default) => Begin(input,cancellation);
    public async Task ConnectAsync(Settings input,CancellationToken cancellation=default)
    {
        await Begin(input,cancellation);
        while (Running && State is "Connecting" or "Preparing" or "Verifying")
        {
            await Task.Delay(PeregrineSpec.SERVICE_POLL_MS,cancellation);
            var reply=await SessionChannel.Call(new("status",session),cancellation);
            cancellation.ThrowIfCancellationRequested();
            Observe(reply);
        }
        if (State=="ActionRequired") throw new InvalidOperationException(Detail);
    }
    public Task ConnectProxyAsync(Settings input,CancellationToken cancellation=default)
    {
        if (input.CaptureMode!="Proxy") throw new InvalidOperationException("Proxy profile required");
        input.SystemProxy=true;
        return ConnectAsync(input,cancellation);
    }
    public async Task ReclaimProxyAsync(CancellationToken cancellation=default)
    {
        cancellation.ThrowIfCancellationRequested();
        (proxy ?? throw new InvalidOperationException("No proxy lease")).Reclaim();
        Observe(await SessionChannel.Call(new("status",session),cancellation));
    }
    public async Task<ProtocolProbeResult> TestProtocolAsync(Settings input,string protocol)
    {
        if (Running) throw new InvalidOperationException("A session already owns the service.");
        var request=input.Snapshot();
        request.Protocol=protocol; request.SystemProxy=false;
        var clock=Stopwatch.StartNew();
        try
        {
            await ConnectAsync(request);
            return new(protocol,State=="Connected",ExitIp,Detail,clock.ElapsedMilliseconds);
        }
        finally { await StopAsync(); }
    }
    public async Task RetryAsync()
    {
        await lifecycle.WaitAsync();
        try
        {
            if (!Running || (State!="Paused" && !(State=="Reconnecting" && RetryDue.HasValue))) return;
            var reply=await SessionChannel.Call(new("retry",session),CancellationToken.None);
            if (reply.Session!=session || reply.Reason=="Request rejected")
                throw new InvalidOperationException("The protected session could not resume.");
            Interlocked.Increment(ref commandRevision);
            Observe(reply);
        }
        finally { lifecycle.Release(); }
    }
    public Task CancelAsync() => End(false);
    public Task StopAsync() => End(true);
    private async Task End(bool disconnect)
    {
        using var limit=new CancellationTokenSource(disconnect ? PeregrineSpec.ADAPTER_READY_TIMEOUT_MS : PeregrineSpec.CANCEL_LIMIT_MS);
        await lifecycle.WaitAsync(limit.Token);
        try
        {
            if (!Running) return;
            if (disconnect)
            {
                proxy?.Dispose(); proxy=null;
                monitor?.Cancel();
            }

            var reply=await SessionChannel.Call(new(disconnect?"disconnect":"cancel",session),limit.Token);
            while (reply.State=="Disconnecting" || (!disconnect && reply.State=="Preparing"))
            {
                await Task.Delay(50,limit.Token);
                reply=await SessionChannel.Call(new("status",session),limit.Token);
            }
            if (!disconnect && reply.State=="Paused" && reply.Session==session)
            {
                Interlocked.Increment(ref commandRevision);
                Observe(reply);
                return;
            }
            if (disconnect && reply.State=="Disconnected")
            {
                session=Guid.Empty; active=null; generation=0;
                Traffic.Unavailable(); State="Disconnected"; CaptureStatus="Not captured"; Detail=""; ExitIp="—";
                return;
            }
            Observe(reply);
            throw new InvalidOperationException("Service did not confirm the requested state.");
        }
        finally { lifecycle.Release(); }
    }
    internal int RouterPidForTest => corePid;
    internal void KillOwnedCoreForTest()
    {
        if (Environment.GetEnvironmentVariable("RUNNER_ENVIRONMENT")!="github-hosted") throw new UnauthorizedAccessException();
        using var p=Process.GetProcessById(corePid);
        if (p.MainModule?.FileName!=VerifyCore("sing-box.exe")) throw new InvalidOperationException("Unexpected core");
        p.Kill();
    }
    internal void SignalNetworkChangeForTest() => _=SessionChannel.Call(new("retry",session),CancellationToken.None);
    public async ValueTask DisposeAsync()
    {
        await StopAsync();
        monitor?.Dispose();
    }
}

public sealed record ProtocolProbeResult(string Protocol, bool Success, string ExitIp, string Reason, long ElapsedMs);
