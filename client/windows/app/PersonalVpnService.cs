using System;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Security.Principal;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Win32;

namespace PersonalVpn;

// Only SCM starts the privileged owner. The pipe never accepts executable
// names to run, file contents to install or arbitrary native configuration.
internal sealed class PersonalVpnService
{
    internal const string Key = @"HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Services\PersonalVpnService\Parameters";
    private readonly object gate = new();
    // Never hold the pipe lock across an ICS query. Disconnect waits for the
    // last writer; late notifications must recheck the session token inside.
    private readonly object links = new();
    private int leasedRows;
    private bool leaseFault;
    private bool PrepareLinks(CancellationToken stop)
    {
        try
        {
            lock (links)
            {
                stop.ThrowIfCancellationRequested();
                var lease = PhysicalNetworkLease.ForService();
                lease.Prepare(stop);
                Volatile.Write(ref leasedRows,lease.Count);
            }
            return true;
        }
        catch (Exception error)
        {
            lock (gate)
            {
                if (stop.IsCancellationRequested || state=="Disconnecting") return false;
                Unschedule();
                pendingProbe=false; paused=true; leaseFault=true; exit="";
                state="ActionRequired";
                reason=error is SharingConflictException ? "SharingActive" : "UnderlayBinding";
                AdapterService.Trace("physical lease failed: "+error.GetType().Name+" "+error.HResult);
                if (ready) Send("cancel");
            }
            return false;
        }
    }

    private void RestoreLinks()
    {
        lock (links)
        {
            PhysicalNetworkLease.ForService().Restore();
            Volatile.Write(ref leasedRows,0);
        }
    }

    private void RestoreReturnedLink(object? sender,EventArgs args)
    {
        // A USB adapter may have been absent when the user disconnected.
        lock (gate)
        {
            if (settings?.CaptureMode=="TUN" || shuttingDown || state=="Disconnecting") return;
            try { RestoreLinks(); }
            catch (Exception e) { AdapterService.Trace("pending restoration "+e.GetType().Name); }
        }
    }
    private RecoveryDecision recovery=new(()=>Environment.TickCount64);
    private PhysicalObservation uplink=new("",Underlay.Unknown,0);
    private string? trace;
    private string wakeReason="start";
    private string? diagnosis;
    private CancellationTokenSource? diagnosing;
    private void StopDiagnosis()
    {
        if(diagnosing==null) return;
        diagnosing.Cancel();
        diagnosing=null;
        diagnosis="Cancelled";
    }
    private void CheckOnce()
    {
        if(diagnosing!=null || lifetime==null) throw new InvalidOperationException("Check pending");
        string id=uplink.Identity;
        if(string.IsNullOrEmpty(id)) { diagnosis="No physical interface"; return; }
        AdapterService.Trace("diagnose.start trigger=explicit_user scope=physical_path,captive_portal");
        var active=CancellationTokenSource.CreateLinkedTokenSource(lifetime.Token);
        diagnosing=active;
        diagnosis="Checking";
        active.CancelAfter(PeregrineSpec.PROBE_STAGE_TIMEOUT_MS);
        _=Task.Run(async ()=>{
            string outcome;
            try { outcome=await PhysicalDiagnosis.Run(id,active.Token); }
            catch(Exception ex) { outcome="Unavailable "+ex.GetType().Name; }
            lock(gate)
            {
                if(diagnosing==active)
                {
                    diagnosis=active.IsCancellationRequested ? "Timed out" : outcome;
                    diagnosing=null;
                }
            }
            active.Dispose();
        });
    }
    private long decisionEpoch, round, checkpointRx, checkpointAt;
    private string verifiedExit="";
    private bool pendingProbe;
    private CancellationTokenSource? scheduled;
    private void Unschedule()
    {
        round++;
        scheduled?.Cancel();
        scheduled?.Dispose();
        scheduled=null;
    }
    private readonly ulong luid;
    private readonly SecurityIdentifier owner;
    private PhysicalGuard? protection;
    private Guid session;
    private Settings? settings;
    private string state = "Disconnected", reason = "", exit = "";
    private long generation, sent, received, ticket;
    private int attempts, locked;
    private bool paused, ready;
    private CancellationTokenSource? lifetime;
    private Task? worker;
    private Process? child;
    private string? bypass;
    private LinkPath[] excluded=Array.Empty<LinkPath>();
    private LocalPaths? paths;
    private int effectivePrefixes;
    private bool shuttingDown;
    private Task? teardown;
    internal PersonalVpnService(ulong luid)
    {
        using var identity = WindowsIdentity.GetCurrent();
        if (!identity.IsSystem) throw new UnauthorizedAccessException();
        this.luid = luid;
        owner = new SecurityIdentifier(Registry.GetValue(Key,"OwnerSid", null) as string ??
            throw new InvalidOperationException("Missing session owner"));
        try
        {
            var previous = RuntimeSession.Read(owner);
            if (previous == null)
            {
                RestoreLinks();
                PhysicalGuard.Clear();
                return;
            }
            AdapterService.Retain(true);
            settings = previous.Configuration;
            session = previous.Id;
            generation = previous.Generation;
            paused = previous.Paused;
            state = "Preparing";
            reason = "Checking retained protection";
            lifetime = new CancellationTokenSource();
            worker = Task.Run(() => Supervise(previous.Configuration,lifetime.Token));
        }
        catch (Exception error)
        {
            // Never remove a live filter set on a damaged or unreadable record.
            AdapterService.Trace("reconcile failed " + error.GetType().Name + " " + error.HResult);
            AdapterService.Retain(true);
            settings = new Settings { CaptureMode="TUN" };
            session = Guid.NewGuid();
            state = "ActionRequired";
            reason = "Recovery unavailable. Disconnect to clear retained protection.";
        }
        finally
        {
            // A startup notification must never race active-session adoption.
            System.Net.NetworkInformation.NetworkChange.NetworkAddressChanged += RestoreReturnedLink;
        }
    }
    private void Checkpoint()
    {
        if (settings is { CaptureMode:"TUN" } current)
            new RuntimeSession(owner.Value,session,current,generation,paused).Save();
    }
    private SessionReply Snapshot() => new(session,state,reason,exit,sent,received,locked,generation,bypass,child?.Id ?? 0,settings?.CaptureMode ?? "",effectivePrefixes,trace,recovery.Current.Retry,recovery.Current.Due,uplink.Notified,diagnosis,Volatile.Read(ref leasedRows),
        RecoveryTrigger:wakeReason, PhysicalSignal:uplink.Link.ToString(), Transport:uplink.Transport);

    internal async Task Listen(CancellationToken stop)
    {
        while (!stop.IsCancellationRequested)
        {
            NamedPipeServerStream? listener = null;
            try
            {
                listener = SessionChannel.Open(owner);
                await listener.WaitForConnectionAsync(stop);
                _ = Handle(listener,stop);
                listener = null;
            }
            catch (OperationCanceledException) when (stop.IsCancellationRequested) { break; }
            catch (IOException) { await Task.Delay(PeregrineSpec.SERVICE_POLL_MS,stop); }
            finally { listener?.Dispose(); }
        }
    }
    private async Task Handle(NamedPipeServerStream pipe, CancellationToken stop)
    {
        using (pipe)
        using (var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop))
        {
            deadline.CancelAfter(PeregrineSpec.PIPE_TIMEOUT_MS);
            try
            {
                var request = await SessionChannel.Read<SessionRequest>(pipe,deadline.Token);
                SessionReply result;
                try
                {
                    request.Validate();
                    deadline.Token.ThrowIfCancellationRequested();
                    result = Dispatch(request);
                }
                catch (Exception e)
                {
                    lock (gate) result = Snapshot() with {
                        Reason = e.Message == Policy.TunnelRequired ? Policy.TunnelRequired : "Request rejected",
                        RequiresDisconnect = e is ReconfigurationRequiredException
                    };
                }
#if PEREGRINE_LAB
                // Simulate an admitted request whose acknowledgement is in flight.
                if (request.Configuration?.Selected.Name=="Hold-pipe")
                    await Task.Delay(PeregrineSpec.SERVICE_POLL_MS,deadline.Token);
#endif
                await SessionChannel.Write(pipe,result,deadline.Token);
            }
            catch (Exception) { /* Framing, EOF and timeouts never change a session. */ }
        }
    }
    private SessionReply Dispatch(SessionRequest request)
    {
        lock (gate)
        {
            if (request.Operation == "status")
            {
                if (ready && !paused) Send("stats");
                if (ready && paths!=null) effectivePrefixes=excluded.Count(paths.Active);
                return Snapshot();
            }
            if (shuttingDown) throw new InvalidOperationException("Service stopping");
            if (request.Configuration is { } next)
            {
                Policy.EnsureProxySafety(next.CaptureMode,next,settings);
                if (settings != null) return Strengthen(request.Session,settings,next);
                AdapterService.Retain(next.CaptureMode=="TUN");
                settings = next;
                session = request.Session;
                teardown = null;
                attempts = 0; paused = ready = leaseFault = false; wakeReason="start";
                reason="";
                StopDiagnosis(); diagnosis=null; trace=null; pendingProbe=false; checkpointRx=0; uplink=new("",Underlay.Unknown,0);
                recovery.Start(++decisionEpoch,Underlay.Unknown,true);
                sent = received = 0; exit = ""; bypass = null;
                state = "Preparing"; reason = "Installing protection";
                lifetime = new CancellationTokenSource();
                worker = Task.Run(() => Supervise(next,lifetime.Token));
                return Snapshot();
            }
            if (request.Session != session || settings == null || state == "Disconnecting")
                throw new InvalidOperationException("Stale session");
#if PEREGRINE_LAB
            if(request.Operation.StartsWith("lab-",StringComparison.Ordinal) && ready && settings.Selected.Name=="Recovery-Faults")
            {
                var link=request.Operation switch {
                    "lab-link"=>Underlay.NoLink, "lab-wan"=>Underlay.Offline, "lab-portal"=>Underlay.Portal, "lab-up"=>Underlay.Validated,
                    _=>throw new InvalidOperationException()
                };
                ObservePath(new(request.Operation,link,Environment.TickCount64),lifetime!.Token);
                return Snapshot();
            }
#endif
            if(request.Operation!="diagnose") StopDiagnosis();
            switch (request.Operation)
            {
                case "diagnose":
                    CheckOnce();
                    break;
                case "disconnect":
                    state = "Disconnecting"; Unschedule();
                    teardown = Task.Run(Disconnect);
                    break;
                case "cancel":
                    if (paused) break;
                    paused = true;
                    recovery.Cancel(); Unschedule(); pendingProbe=false;
                    Checkpoint();
                    state = "Preparing";
                    reason = "UserCancelled";
                    exit = "";
                    if (ready) Send("cancel");
                    break;
                case "retry":
                    if (state == "Verifying" || pendingProbe) break;
                    if (!ready || (paused && state!="Paused")) throw new InvalidOperationException("Core unavailable");
                    Unschedule(); wakeReason="manual";
                    recovery.Start(++decisionEpoch,uplink.Link,true);
                    bool wasPaused=paused;
                    paused = false; attempts = 0; exit = ""; reason="";
                    Checkpoint();
                    if (wasPaused) { state="Connecting"; Send("resume"); }
                    else Verify();
                    break;
            }
            return Snapshot();
        }
    }
    // A live rule edit may only add restrictions. Never drop an active lock
    // or change a native route in place without an acknowledged handover.
    private SessionReply Strengthen(Guid id,Settings current,Settings next)
    {
        if (id!=session || !ready || protection==null || paths==null || lifetime==null ||
            current.CaptureMode!="TUN" || current.Apps.Mode=="Disabled" ||
            current.Apps.Entries.Count!=next.Apps.Entries.Count ||
            state is not ("Connected" or "Verifying" or "Paused" or "Degraded"))
            throw new ReconfigurationRequiredException();
        var projected=current.Snapshot();
        int added=0;
        for (int i=0; i<projected.Apps.Entries.Count; ++i)
        {
            var entry=projected.Apps.Entries[i];
            if (entry.Action=="Tunnel" && next.Apps.Entries[i].Action=="TunnelOnly")
            {
                entry.Action="TunnelOnly";
                added++;
            }
        }
        if (added==0 || JsonSerializer.Serialize(projected)!=JsonSerializer.Serialize(next) ||
            !System.Text.Json.Nodes.JsonNode.DeepEquals(
                PeregrinePlan.Compile(current,paths,out _,out _),
                PeregrinePlan.Compile(next,paths,out _,out _)))
            throw new ReconfigurationRequiredException();

        var targets=next.Apps.Entries.Where(e=>e.Action=="TunnelOnly").Select(e=>e.Value).ToArray();
        if (targets.Length!=locked+added) throw new InvalidOperationException("Unexpected protection count");
        // Prepare recovery first. A killed service may resume the stronger
        // policy, never a weaker one after acknowledging a committed change.
        new RuntimeSession(owner.Value,id,next,generation,paused).Save();
        try { protection=new PhysicalGuard(targets,luid,id,lifetime.Token,next.Apps); }
        catch
        {
            // The old WFP transaction remains effective on failure.
            Checkpoint();
            throw;
        }
        settings=next;
        locked=targets.Length;
        AdapterService.Trace($"protected policy committed generation={generation} locks={locked}");
        return Snapshot();
    }
    private LiveProcessDiscovery? ObserveFamilies(Settings config,CancellationToken stop)
    {
        var parents=config.Apps.Entries.Where(e=>e.IncludeFamily).ToArray();
        if(config.CaptureMode!="TUN" || config.Apps.Mode=="Disabled" || parents.Length==0) return null;
        void Follow(string path,string? parent,bool started)
        {
            if(parent==null) return;
            lock(gate)
            {
                if(stop.IsCancellationRequested || settings==null || protection==null || state=="Disconnecting") return;
                var rules=settings.Apps.Entries;
                var root=rules.FirstOrDefault(e=>e.IncludeFamily && AppFamilyMatcher.Paths.Equals(parent,e.Value));
                if(root==null || rules.Any(e=>e.Action==root.Action && AppFamilyMatcher.Paths.Equals(e.Value,path))) return;
                AdapterService.Trace(started ? "Family process observed outside image set" : "Family file notification");
                if(root.Action=="TunnelOnly")
                {
                    // Protect future direct connects even when the helper did
                    // not exist at admission. Never claim retrospective cover.
                    try
                    {
                        var next=settings.Snapshot();
                        next.Apps.Entries.Add(new TunnelException{Kind="App",Value=path,ParentImage=parent,Action=root.Action});
                        Policy.ValidateTunnel(next.Apps,true);
                        var targets=next.Apps.Entries.Where(e=>e.Action=="TunnelOnly").Select(e=>e.Value).ToArray();
                        new RuntimeSession(owner.Value,session,next,generation,started || paused).Save();
                        protection=new PhysicalGuard(targets,luid,session,stop,next.Apps);
                        settings=next;
                        locked=targets.Length;
                        AdapterService.Trace("Family WFP transaction committed. Locks="+locked);
                        if(!started) return;
                    }
                    catch(Exception err)
                    {
                        AdapterService.Trace("Family guard failed "+err.GetType().Name);
                    }
                }
                if(root.Action is "TunnelOnly" or "Block")
                {
                    paused=true;
                    state="ActionRequired";
                    reason="New helper detected. First socket unverified. Review the app family before reconnecting.";
                    try { Checkpoint(); } catch(Exception err) { AdapterService.Trace("Family checkpoint failed "+err.GetType().Name); }
                    if(ready) Send("cancel");
                }
            }
        }
        var feed=new LiveProcessDiscovery(parents.Select(p=>p.Value),(image,parent)=>Follow(image.Path,parent,true));
        try
        {
            foreach(var app in parents.Where(e=>e.Action=="TunnelOnly"))
                feed.ObserveInstall(app.Value,path=>Follow(path,app.Value,false),()=>
                {
                    lock(gate)
                    {
                        if(stop.IsCancellationRequested || settings==null || state=="Disconnecting") return;
                        paused=true;
                        state="ActionRequired";
                        reason="App folder changes could not be verified. Review protection.";
                        if(ready) Send("cancel");
                        try { Checkpoint(); } catch(Exception ex) { AdapterService.Trace("Family checkpoint failed "+ex.GetType().Name); }
                    }
                });
            feed.Repair();
            return feed;
        }
        catch { feed.Dispose(); throw; }
    }

    private void Verify()
    {
        // Supervise owns an exited process. Never spend a probe timeout on it.
        if(!ready || paused || pendingProbe || state=="Disconnecting" || child is not {HasExited:false}) return;
        if(recovery.ExpireIfDue(decisionEpoch)) { Result(recovery.Current); return; }
        Unschedule();
        if(state is not ("Connected" or "Degraded" or "CaptivePortal" or "WaitingForInternet")) state="Verifying";
#if !PEREGRINE_LAB
        pendingProbe=true;
        ticket++;
        Send("verify");
#else
        if(settings?.Selected.Name=="Recovery-Faults" && uplink.Link is Underlay.Validated or Underlay.Portal or Underlay.Offline)
        {
            pendingProbe=true;
            long id=++ticket, epoch=decisionEpoch;
            var token=lifetime!.Token;
            _=Task.Run(async ()=>{
                var verdict=await LabNetwork.Challenge(token);
                lock(gate)
                {
                    if(!pendingProbe || id!=ticket || epoch!=decisionEpoch || paused || !ready ||
                        token.IsCancellationRequested || state=="Disconnecting") return;
                    pendingProbe=false;
                    Result(recovery.Probe(epoch,uplink.Link,verdict));
                }
            });
        }
#endif
    }
    private void Schedule(int delay,bool checkPayload)
    {
        Unschedule();
        var seq=round;
        var timer=CancellationTokenSource.CreateLinkedTokenSource(lifetime!.Token);
        scheduled=timer;
        var token=timer.Token;
        _=Task.Run(async ()=>{
            try { await Task.Delay(delay,token); }
            catch(OperationCanceledException) { return; }
            lock(gate)
            {
                if(token.IsCancellationRequested || seq!=round || !ready || paused || state=="Disconnecting") return;
                if(child is not {HasExited:false}) return;
                if(recovery.ExpireIfDue(decisionEpoch)) { Result(recovery.Current); return; }
                if(state is "Reconnecting" or "CaptivePortal" or "WaitingForInternet") wakeReason="timer";
                if(checkPayload || (state=="Degraded" && checkpointAt!=0)) Send("sample");
                else if(state=="Reconnecting" && recovery.KeepForRetry(decisionEpoch,true))
                {
                    AdapterService.Trace("Recovery: fresh stream on verified core");
                    Verify();
                }
                else if(state=="Reconnecting")
                {
                    recovery.DiscardTransport();
                    // Cycle the protected transport only. The direct outbound,
                    // Wintun and the WFP transaction remain in service.
                    Send("cancel"); Send("resume");
                }
                else Verify();
            }
        },token);
    }
    private void Result(Decision d)
    {
        Unschedule();
        state=d.State.ToString();
        reason=d.Reason?.ToString()??"";
        if(d.State==VpnState.Connected)
        {
            attempts=0; checkpointRx=received;
            Schedule(PeregrineSpec.PASSIVE_VETO_WINDOW_MS,true);
            return;
        }
        if(d.State==VpnState.Degraded)
        {
            // Measure between probes. The capture request can itself increase
            // the tunnel counters, so anchor only after it has completed.
            checkpointAt=0;
            Send("sample");
        }
        exit="";
        if(d.State is VpnState.Paused or VpnState.ActionRequired)
        {
            paused=true; Checkpoint(); Send("cancel");
        }
        // A portal can grant access without changing the adapter or NLM flags.
        // Reuse the authenticated VPN check, never an off-tunnel diagnosis.
        else if(d.Due is long due) Schedule((int)Math.Max(0,due-Environment.TickCount64),false);
        else if(d.State is VpnState.CaptivePortal or VpnState.WaitingForInternet)
            Schedule(PeregrineSpec.PASSIVE_VETO_WINDOW_MS,false);
    }
    private void ObservePath(PhysicalObservation next,CancellationToken stop)
    {
        lock(gate)
        {
            if(leaseFault || stop.IsCancellationRequested || next.Notified<uplink.Notified || state=="Disconnecting") return;
            bool changed=next.Identity!=uplink.Identity;
            if(!changed && next.Link==uplink.Link) return;
            // Missing interface metadata alone must not invalidate an active session.
            if(next.Identity=="" && next.Link==Underlay.Unknown && uplink.Identity!="") return;
            bool restored=(next.Link==Underlay.Validated && uplink.Link!=Underlay.Validated) ||
                (next.Link==Underlay.Unknown && uplink.Link is Underlay.Portal or Underlay.Offline);
            StopDiagnosis(); uplink=next;
            if(!ready || (paused && (reason!="RetryExhausted" || !(changed || restored) || next.Link==Underlay.NoLink))) return;
            var before=recovery.Current;
            // A fresh validation on the same NIC can complete a browser login.
            // Do not interrupt a verified session or race a pending probe.
            if(!changed && restored && !paused && !pendingProbe && before.State==VpnState.Reconnecting)
            {
                wakeReason="validation_returned";
                Verify();
                return;
            }
            if(changed || paused)
            {
                Unschedule();
                if(pendingProbe) { Send("abort"); pendingProbe=false; }
                recovery.Start(++decisionEpoch,next.Link);
            }
            else recovery.Observe(decisionEpoch,next.Link);
            var result=recovery.Current;
            if(!changed && result==before) return;
            wakeReason=changed ? "path_changed" : restored ? "validation_returned" : "signal_changed";
            if(paused)
            {
                paused=false; state="Connecting"; reason=""; Checkpoint(); Send("resume");
            }
            else if(result.State==VpnState.Verifying) Verify();
            else if(!pendingProbe) Result(result);
        }
    }
    private void Send(string command)
    {
        try { if (child is { HasExited:false } p) p.StandardInput.WriteLine(command); }
        catch (Exception e) when (e is IOException or InvalidOperationException) { }
    }

#if PEREGRINE_LAB
    private bool failRelease;
    private async Task HoldForCancellation(Settings config, string stage, CancellationToken stop)
    {
        if (config.Selected.Name!="Hold-"+stage && config.Selected.Name!="Click-"+stage) return;
        var clock=Stopwatch.StartNew();
        while (clock.ElapsedMilliseconds<PeregrineSpec.ADAPTER_READY_TIMEOUT_MS)
        {
            lock (gate) { if (paused) return; }
            await Task.Delay(15,stop);
        }
        throw new TimeoutException("Fixture never received cancellation during "+stage);
    }
#endif

    private async Task Supervise(Settings config, CancellationToken stop)
    {
        try
        {
#if PEREGRINE_LAB
            failRelease=config.Selected.Name=="Hold-cleanup";
            if (config.Selected.Name=="Hold-Preparing") await HoldForCancellation(config,"Preparing",stop);
#endif
            if (config.CaptureMode == "TUN")
            {
                var paths = config.Apps.Entries.Where(e => e.Action == "TunnelOnly").Select(e => e.Value).ToArray();
                lock (gate) { stop.ThrowIfCancellationRequested(); Checkpoint(); }
                var guard = new PhysicalGuard(paths,luid,session,stop,config.Apps);
                lock (gate) { protection = guard; locked = paths.Length; }
                PhysicalGuard.FlushDns();
                if (!PrepareLinks(stop)) return;
                AdapterService.Trace($"guard installed count={guard.Count} generation={generation} luid={luid}");
#if PEREGRINE_LAB
                if (config.Selected.Name=="Click-Preparing") await HoldForCancellation(config,"Preparing",stop);
#endif
            }
            var local=LocalPaths.Read(config.AllowIpv6Dns);
            var json=PeregrinePlan.Build(config,local,out var selected,out var policyDirect).ToJsonString();
            if (Encoding.UTF8.GetByteCount(json) >= PeregrineSpec.CORE_MAX_COMMAND_BYTES) throw new InvalidDataException();
#if !PEREGRINE_LAB
            using var monitor=new PhysicalEvents(System.Net.IPAddress.Parse(LatencyTarget.From(config.Selected,config.Protocol)!.Host),eventData=>{
                if (config.CaptureMode!="TUN" || PrepareLinks(stop)) ObservePath(eventData,stop);
            });
            ObservePath(monitor.Read(Environment.TickCount64),stop);
#endif
            using var observer=ObserveFamilies(config,stop);
            using var job = new ProcessJob();
            while (!stop.IsCancellationRequested)
            {
                lock (gate)
                {
                    stop.ThrowIfCancellationRequested();
                    if (leaseFault) return;
                    generation++; ticket=0; ready = false; bypass = null;
                    verifiedExit=""; checkpointAt=checkpointRx=0;
                    Checkpoint();
                    state = paused ? "Preparing" : attempts == 0 ? "Connecting" : "Reconnecting";
                    reason = paused ? "UserCancelled" : "";
                }
#if PEREGRINE_LAB
                if (attempts==0) await HoldForCancellation(config,"Connecting",stop);
#endif
                using var process = new Process { StartInfo = new ProcessStartInfo(CoreIntegrity.Verify("sing-box.exe")) {
                    WorkingDirectory = Path.Combine(AppContext.BaseDirectory,"cores"),
                    UseShellExecute = false, RedirectStandardInput = true, RedirectStandardOutput = true,
                    RedirectStandardError = true, CreateNoWindow = true, StandardInputEncoding = new UTF8Encoding(false)
                }};
#if PEREGRINE_LAB
                process.StartInfo.ArgumentList.Add("--fixture-startup-diagnostics");
#endif
                lock (gate)
                {
                    stop.ThrowIfCancellationRequested();
                    if (paused) process.StartInfo.ArgumentList.Add("--paused");
                }
                if (!process.Start()) throw new InvalidOperationException();
                job.Add(process);
                process.ErrorDataReceived += (_,line) => {
#if PEREGRINE_LAB
                    if (line.Data != null) File.AppendAllText(Path.Combine(AppContext.BaseDirectory,"lab-errors.txt"), line.Data + Environment.NewLine);
#endif
                };
                process.BeginErrorReadLine();
                try
                {
                    await process.StandardInput.WriteLineAsync(json.AsMemory(),stop);
                    lock (gate) child = process;
                    using var boot = CancellationTokenSource.CreateLinkedTokenSource(stop);
                    boot.CancelAfter(PeregrineSpec.CORE_BOOT_TIMEOUT_MS);
                    while (await process.StandardOutput.ReadLineAsync(boot.Token) is { } line)
                    {
                        if (!line.StartsWith('{'))
                        {
#if PEREGRINE_LAB
                            if (line.Contains("search process") || line.Contains("found process path") ||
                                line.Contains("198.18.0.2:") || config.Selected.Name=="Uplink-Transport")
                                AdapterService.Trace($"generation={generation} {line}");
#endif
                            continue;
                        }
                        using var message = JsonDocument.Parse(line);
                        var data = message.RootElement;
                        lock (gate)
                        {
                            stop.ThrowIfCancellationRequested();
                            switch (data.GetProperty("event").GetString())
                            {
                                case "ready":
                                    boot.CancelAfter(Timeout.Infinite);
#if PEREGRINE_LAB
                                    if (config.Selected.Name=="Click-Reconnecting" && attempts==0)
                                    {
                                        process.Kill();
                                        break;
                                    }
#endif
                                    ready = true;
                                    paths=local;
                                    excluded=selected;
                                    effectivePrefixes=selected.Count(local.Active);
                                    if (policyDirect)
                                        bypass = nameof(BypassMode.policy_direct);
                                    if (paused) Send("cancel");
                                    else
                                    {
                                        var initial=recovery.Start(++decisionEpoch,uplink.Link);
                                        // An NLM-only WAN warning is not definitive before the
                                        // first protected probe has had a chance to prove itself.
                                        if(initial.State is VpnState.WaitingForNetwork or VpnState.CaptivePortal) Result(initial);
                                        else Verify();
                                    }
                                    break;
                                case "paused" when paused && state!="ActionRequired" && reason!="RetryExhausted" && state!="Disconnecting":
                                    state = "Paused";
                                    reason = "UserCancelled";
                                    break;
                                case "resumed" when !paused:
                                    Verify();
                                    break;
                                case "probe" when !paused && pendingProbe && data.GetProperty("ticket").GetInt64()==ticket:
                                    pendingProbe=false;
                                    if(state=="Disconnecting") break;
                                    var valid=data.GetProperty("ok").GetBoolean();
                                    trace=data.GetRawText();
                                    exit=valid ? data.GetProperty("exit").GetString()??"" : "";
                                    if(valid) verifiedExit=exit;
                                    var fault=Enum.TryParse<ReasonCode>(data.GetProperty("reason").GetString(),out var known) ? known : ReasonCode.ConnectivityUnknown;
                                    received=data.GetProperty("rx").GetInt64();
                                    Result(recovery.Probe(decisionEpoch,uplink.Link,valid ? null : fault));
                                    break;
                                case "sample" when !paused && !pendingProbe && state=="Degraded":
                                    var latest=data.GetProperty("rx").GetInt64();
                                    long now=Environment.TickCount64;
                                    if(checkpointAt==0)
                                    {
                                        checkpointAt=now;
                                        checkpointRx=latest;
                                    }
                                    else if(recovery.ResumeFromTraffic(decisionEpoch,uplink.Link,now-checkpointAt,latest-checkpointRx))
                                    {
                                        received=latest;
                                        exit=verifiedExit;
                                        Result(recovery.Current);
                                        reason="Tunnel traffic active · last check failed";
                                    }
                                    else Verify();
                                    break;
                                case "sample" when !paused && !pendingProbe && state=="Connected":
                                    var measured=data.GetProperty("rx").GetInt64();
                                    if(measured>checkpointRx)
                                    {
                                        checkpointRx=measured;
                                        recovery.Payload(decisionEpoch);
                                        Schedule(PeregrineSpec.PASSIVE_VETO_WINDOW_MS,true);
                                    }
                                    else Verify();
                                    break;
                                case "stats":
                                    sent = data.GetProperty("tx").GetInt64();
                                    received = data.GetProperty("rx").GetInt64();
                                    break;
                            }
                        }
                    }
                }
                catch (Exception e) when (e is OperationCanceledException or IOException) { }
                finally
                {
                    lock (gate) { Unschedule(); pendingProbe=false; Send("stop"); child = null; ready = false; bypass = null; exit = ""; effectivePrefixes=0; }
                    if (!process.HasExited && !process.WaitForExit(PeregrineSpec.CORE_CLOSE_MS)) { process.Kill(true); await process.WaitForExitAsync(); }
                    process.WaitForExit(); // drain redirected diagnostics before disposing the process
#if PEREGRINE_LAB
                    File.AppendAllText(Path.Combine(AppContext.BaseDirectory,"lab-errors.txt"),
                        $"generation={generation} pid={process.Id} exit={process.ExitCode} requested={stop.IsCancellationRequested}\n");
#endif
                }
                stop.ThrowIfCancellationRequested();
                lock (gate)
                {
                    if (++attempts > PeregrineSpec.RETRY_CAP) throw new InvalidOperationException("RetryExhausted");
                    state = paused ? "Preparing" : "Reconnecting";
                    reason = "Core exited " + process.ExitCode;
                }
#if PEREGRINE_LAB
                // Widen the crash gap to exercise both address families. This
                // delay counts against the same recovery deadline.
                if (config.Selected.Name is "Hold-Reconnecting" or "Click-Reconnecting") await HoldForCancellation(config,"Reconnecting",stop);
                else await Task.Delay(PeregrineSpec.PIPE_TIMEOUT_MS, stop);
#else
                await Task.Delay(PeregrineSpec.CORE_CRASH_BACKOFF_MS, stop);
#endif
            }
        }
        catch (OperationCanceledException) when (stop.IsCancellationRequested) { }
        catch (Exception e)
        {
            lock (gate)
            {
                if (stop.IsCancellationRequested) return;
                state = "ActionRequired"; reason = e.GetType().Name + " " + e.HResult;
#if PEREGRINE_LAB
                reason = e.ToString();
#endif
            }
        }
    }

    internal void Reset()
    {
        lock (gate)
        {
            if (shuttingDown || state=="Disconnecting") return;
            state="Disconnecting";
            teardown=Task.Run(Disconnect);
        }
    }
    internal async Task StopForScm()
    {
        Task? pending;
        lock (gate) { shuttingDown=true; pending=teardown; }
        System.Net.NetworkInformation.NetworkChange.NetworkAddressChanged -= RestoreReturnedLink;
        if (pending!=null) await pending;
        lifetime?.Cancel();
        if (worker!=null) await worker;
        // SCM shutdown is not consent to release an active protected session.
        if (pending!=null && state!="Disconnected") throw new InvalidOperationException("Cleanup incomplete");
    }
    private async Task Disconnect()
    {
        try
        {
            lifetime?.Cancel();
            if (worker != null) await worker;
            lock (gate)
            {
                if (settings?.CaptureMode=="TUN" || protection!=null || settings==null)
                {
#if PEREGRINE_LAB
                    if (failRelease) { failRelease=false; throw new IOException("Injected teardown failure"); }
#endif
                    // After the child exits, restore only owned flags while
                    // WFP is still armed. A failed rollback stays retryable.
                    RestoreLinks();
                    // A crash after Forget finishes the authorized release at startup.
                    RuntimeSession.Forget();
                    PhysicalGuard.Clear();
                    protection=null;
                }
                AdapterService.Retain(false);
                lifetime?.Dispose(); lifetime = null; worker = null; settings = null; session = Guid.Empty;
                state = "Disconnected"; locked = 0; reason = ""; exit = ""; bypass = null;
            }
        }
        catch { lock (gate) { state = "ActionRequired"; reason = "Cleanup incomplete"; } }
    }
}
