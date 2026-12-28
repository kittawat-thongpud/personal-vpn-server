using System;
using static PersonalVpn.PeregrineSpec;

namespace PersonalVpn;

internal enum Underlay { NoLink, Offline, Portal, Unknown, Validated }
internal sealed record Decision(VpnState State,ReasonCode? Reason=null,int Retry=0,long? Due=null);

// Single writer, monotonic times. A generation is one underlay + core pair.
// The UI, diagnostics and retries consume this decision, never latency samples.
internal sealed class RecoveryDecision(Func<long> clock)
{
    internal Decision Current { get; private set; } = new(VpnState.Disconnected);
    internal long Epoch { get; private set; }
    private long? lastRx;
    private bool confirmed;
    private int retries, soft;
    private bool fresh => confirmed && lastRx is long last && clock()-last>=0 && clock()-last<PASSIVE_VETO_WINDOW_MS;
    private bool dormant => Current.State is VpnState.Paused or VpnState.ActionRequired;
    private Decision Set(VpnState state,ReasonCode? reason=null,int? after=null) =>
        Current=new(state,reason,retries,after is int ms ? clock()+ms : null);
    // Use the same monotonic slots as Android, including time spent probing.
    private long? deadline;
    private void Reset() { deadline=null; retries=soft=0; confirmed=false; lastRx=null; }
    private bool Expired => deadline is long end && clock()>=end;
    internal bool ExpireIfDue(long epoch)
    {
        if(epoch!=Epoch || dormant || !Expired) return false;
        Set(VpnState.Paused,ReasonCode.RetryExhausted);
        return true;
    }
    private Decision Schedule(VpnState state,ReasonCode reason)
    {
        long now=clock(), end=deadline!.Value;
        long elapsed=now-(end-RECOVERY_WINDOW_MS);
        long next=Math.Min(end,now+RECOVERY_INTERVAL_MS-elapsed%RECOVERY_INTERVAL_MS);
        return Current=new(state,reason,retries,next);
    }
    internal Decision Start(long epoch,Underlay link,bool user=false)
    {
        if(!user && (epoch<=Epoch || Current.State==VpnState.ActionRequired || Current.Reason==ReasonCode.UserCancelled)) return Current;
        // A link may have been absent, with no timer running at the deadline.
        if(user || Current.Reason==ReasonCode.RetryExhausted ||
           (Current.State==VpnState.WaitingForNetwork && link!=Underlay.NoLink && Expired)) Reset();
        Epoch=epoch; confirmed=false; lastRx=null;
        return Link(link);
    }
    internal Decision Cancel() { Reset(); return Set(VpnState.Paused,ReasonCode.UserCancelled); }
    private Decision Link(Underlay link) => link switch {
        Underlay.NoLink=>Set(VpnState.WaitingForNetwork,ReasonCode.LinkDown),
        Underlay.Portal=>Set(VpnState.CaptivePortal,ReasonCode.SignInRequired),
        Underlay.Offline=>Set(VpnState.WaitingForInternet,ReasonCode.WanUnavailable),
        _=>Set(VpnState.Verifying)
    };
    internal Decision Observe(long epoch,Underlay link)
    {
        if(epoch!=Epoch || dormant) return Current;
        if(link==Underlay.NoLink) { confirmed=false; lastRx=null; return Link(link); }
        if(fresh || Current.State==VpnState.Connected) return Current;
        if(link is Underlay.Offline or Underlay.Portal ||
           Current.State is VpnState.WaitingForInternet or VpnState.WaitingForNetwork or VpnState.CaptivePortal)
            return Link(link);
        return Current;
    }
    // Probe traffic and policy_direct data cannot qualify as payload.
    internal bool ResumeFromTraffic(long epoch,Underlay link,long elapsed,long delta)
    {
        if(epoch!=Epoch || !confirmed || Current.State!=VpnState.Degraded ||
           Current.Reason!=ReasonCode.ProbeUnavailable || link==Underlay.NoLink ||
           elapsed<0 || elapsed>PASSIVE_VETO_WINDOW_MS || delta<=0) return false;
        Payload(epoch);
        return Probe(epoch,link,ReasonCode.ProbeUnavailable).State==VpnState.Connected;
    }
    internal bool KeepForRetry(long epoch,bool running) => running && epoch==Epoch && confirmed &&
        Current.State==VpnState.Reconnecting && Current.Retry==1 && Current.Reason==ReasonCode.ProbeUnavailable;
    internal void DiscardTransport() { lastRx=null; confirmed=false; }
    internal void Payload(long epoch)
    {
        if(epoch==Epoch && confirmed && !dormant) lastRx=clock();
    }
    internal bool ShouldProbe(long epoch) => epoch==Epoch && !fresh && !Expired &&
        Current.State is VpnState.Connected or VpnState.Verifying or VpnState.Degraded or VpnState.Reconnecting &&
        (Current.Due==null || Current.Due<=clock());
    internal Decision Probe(long epoch,Underlay link,ReasonCode? failure)
    {
        if(epoch!=Epoch || dormant) return Current;
        if(failure is ReasonCode.AuthRejected or ReasonCode.PinRejected or ReasonCode.Revoked or ReasonCode.ConfigInvalid
            or ReasonCode.ServerIpRequired or ReasonCode.PolicyUnavailable)
        {
            Reset();return Set(VpnState.ActionRequired,failure);
        }
        if(link==Underlay.NoLink) return Observe(epoch,link);
        if(failure==null || (fresh && failure!=ReasonCode.CaptureMismatch))
        {
            deadline=null; retries=soft=0; confirmed=true;
            return Set(VpnState.Connected);
        }
        if(failure==ReasonCode.CaptureMismatch) { confirmed=false; lastRx=null; }
        deadline??=clock()+RECOVERY_WINDOW_MS;
        if(ExpireIfDue(epoch)) return Current;
        if(link is Underlay.Offline or Underlay.Portal)
        {
            var wait=Link(link);
            return Schedule(wait.State,wait.Reason!.Value);
        }
        if(soft<SOFT_VERIFY_ROUNDS) { soft++; return Set(VpnState.Degraded,failure,BACKOFF_BASE_MS); }
        retries++;
        return Schedule(VpnState.Reconnecting,failure.Value);
    }
}
