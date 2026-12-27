package dev.personalvpn.client

internal enum class Underlay { NoLink, Offline, Portal, Unknown, Validated }
internal data class Decision(val state:VpnState,val reason:ReasonCode?=null,val retry:Int=0,val due:Long?=null)

internal class RecoveryDecision(val clock:()->Long,val jitter:()->Int) {
    var current=Decision(VpnState.Disconnected)
        private set
    var epoch=0L
        private set
    private var lastRx:Long?=null
    private var confirmed=false
    private var retries=0
    private var soft=0
    private val fresh get()=confirmed && lastRx?.let { clock()-it in 0L until PeregrineSpec.PASSIVE_VETO_WINDOW_MS.toLong() }==true
    private val dormant get()=current.state==VpnState.Paused || current.state==VpnState.ActionRequired
    private fun set(state:VpnState,reason:ReasonCode?=null,after:Int?=null):Decision {
        current=Decision(state,reason,retries,after?.let { clock()+it })
        return current
    }
    private fun reset() { retries=0; soft=0; confirmed=false; lastRx=null }
    fun start(next:Long,link:Underlay,user:Boolean=false):Decision {
        if(!user && (next<=epoch || current.state==VpnState.ActionRequired || current.reason==ReasonCode.UserCancelled)) return current
        if(user || current.reason==ReasonCode.RetryExhausted) reset()
        epoch=next; confirmed=false; lastRx=null
        return path(link)
    }
    fun cancel():Decision { reset(); return set(VpnState.Paused,ReasonCode.UserCancelled) }
    private fun path(link:Underlay)=when(link) {
        Underlay.NoLink->set(VpnState.WaitingForNetwork,ReasonCode.LinkDown)
        Underlay.Portal->set(VpnState.CaptivePortal,ReasonCode.SignInRequired)
        Underlay.Offline->set(VpnState.WaitingForInternet,ReasonCode.WanUnavailable)
        else->set(VpnState.Verifying)
    }
    fun observe(generation:Long,link:Underlay):Decision {
        if(generation!=epoch || dormant) return current
        if(link==Underlay.NoLink) { confirmed=false; lastRx=null; return path(link) }
        if(fresh || current.state==VpnState.Connected) return current
        return if(link==Underlay.Offline || link==Underlay.Portal ||
            current.state in setOf(VpnState.WaitingForInternet,VpnState.WaitingForNetwork,VpnState.CaptivePortal))
            path(link) else current
    }
    // Only recent protected RX measured outside verification can rescue an
    // observer failure. No new generation or unverified session may inherit it.
    fun resumeFromTraffic(generation:Long,link:Underlay,elapsed:Long,delta:Long):Boolean {
        if(generation!=epoch || !confirmed || current.state!=VpnState.Degraded ||
            current.reason!=ReasonCode.ProbeUnavailable || link==Underlay.NoLink ||
            elapsed !in 0L..PeregrineSpec.PASSIVE_VETO_WINDOW_MS.toLong() || delta<=0L) return false
        payload(generation)
        return probe(generation,link,ReasonCode.ProbeUnavailable).state==VpnState.Connected
    }
    fun keepForRetry(generation:Long,running:Boolean)=running && generation==epoch && confirmed &&
        current.state==VpnState.Reconnecting && current.retry==1 && current.reason==ReasonCode.ProbeUnavailable
    // Only an unvalidated path with an explicit sign-in route gets the separate
    // paused-policy retry. A fresh stream never resets the global retry budget.
    fun reserveSignInRetry(generation:Long,link:Underlay,liveBypass:Boolean) =
        link==Underlay.Unknown && keepForRetry(generation,liveBypass)
    fun discardTransport() { lastRx=null; confirmed=false }
    fun payload(generation:Long) {
        if(generation==epoch && confirmed && !dormant) lastRx=clock()
    }
    fun shouldProbe(generation:Long)=generation==epoch && !fresh &&
        current.state in setOf(VpnState.Connected,VpnState.Verifying,VpnState.Degraded,VpnState.Reconnecting) &&
        (current.due ?: 0L)<=clock()
    fun probe(generation:Long,link:Underlay,failure:ReasonCode?):Decision {
        if(generation!=epoch || dormant) return current
        if(failure in setOf(ReasonCode.AuthRejected,ReasonCode.PinRejected,ReasonCode.Revoked,ReasonCode.ConfigInvalid,
            ReasonCode.ServerIpRequired,ReasonCode.PolicyUnavailable)) {
            reset(); return set(VpnState.ActionRequired,failure)
        }
        if(link==Underlay.NoLink) return observe(generation,link)
        if(failure==null || (fresh && failure!=ReasonCode.CaptureMismatch)) {
            retries=0; soft=0; confirmed=true
            return set(VpnState.Connected)
        }
        if(failure==ReasonCode.CaptureMismatch) { confirmed=false; lastRx=null }
        if(link==Underlay.Offline || link==Underlay.Portal) return path(link)
        if(soft<PeregrineSpec.SOFT_VERIFY_ROUNDS) { soft++; return set(VpnState.Degraded,failure,PeregrineSpec.BACKOFF_BASE_MS) }
        if(retries>=PeregrineSpec.RETRY_CAP) return set(VpnState.Paused,ReasonCode.RetryExhausted)
        val pct=jitter().coerceIn(-PeregrineSpec.JITTER_PERCENT,PeregrineSpec.JITTER_PERCENT)
        val ms=minOf(PeregrineSpec.BACKOFF_MAX_MS,(PeregrineSpec.BACKOFF_BASE_MS shl retries)*(100+pct)/100)
        retries++
        return set(VpnState.Reconnecting,failure,ms)
    }
}
