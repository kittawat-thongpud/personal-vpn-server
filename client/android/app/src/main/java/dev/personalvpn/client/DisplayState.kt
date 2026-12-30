package dev.personalvpn.client

internal fun Config.lockCount() = if(apps.mode==Action.Disabled) 0 else apps.rules.count { it.action==Action.TunnelOnly }

internal val TunnelState.key get()=if(status=="Waiting for network") "WaitingForNetwork" else status.replace(" ","")
internal val TunnelState.live get()=active && key=="Connected"
internal val TunnelState.tileActive get()=active && key in setOf("Connected","Connecting","Verifying")
internal val TunnelState.canRetry get()=active && key in setOf("Degraded","Paused","Reconnecting","WaitingForInternet","WaitingForNetwork","CaptivePortal")
internal val TunnelState.cause:String get()=when(key) {
    "Connected" -> "VPN exit verified"
    "Disconnected" -> detail.ifBlank { "Ready to connect" }
    "Connecting" -> "Starting secure connection"
    "Verifying" -> "Checking the VPN exit"
    "WaitingForNetwork" -> "Waiting for a network link"
    "WaitingForInternet" -> "Waiting for internet access"
    "Reconnecting" -> detail.ifBlank { "Retrying the connection" }
    "Disconnecting" -> "Releasing VPN resources"
    "CaptivePortal" -> "Sign in to Wi-Fi"
    "Paused" -> if(detail.contains("limit")) "Retry stopped after 30 min" else "VPN paused"
    else -> detail.ifBlank { "Check the connection in Inspector" }
}.replace('\n',' ')

internal fun TunnelState.profile(config:Config) =
    profileName.takeIf { active && it.isNotBlank() } ?: config.profiles.firstOrNull { it.id==config.selected }?.name ?: "Add a server profile"
internal fun TunnelState.appliedProtocol(config:Config) = protocol.takeIf { active && it.isNotBlank() } ?: config.protocol
internal fun TunnelState.rateCaption(now:Long):String = when {
    live -> "↑ "+bytes(uploadRate)+"/s    ↓ "+bytes(downloadRate)+"/s"
    status=="Reconnecting" && retryAt>now -> cause+" · retry in "+((retryAt-now+999L)/1000L)+"s"
    else -> cause
}

// State transitions are immediate. Only identical-state traffic and countdown
// samples are throttled. Compare what will actually be rendered.
internal class NotificationCadence {
    private var previous=""
    private var status=""
    private var at=0L
    @Synchronized fun accept(s:TunnelState,now:Long):Boolean {
        if(!s.active || s.key=="Error") {
            previous=""; status=""
            return false
        }
        val text=s.profileName+" "+s.protocol+" "+s.rateCaption(now)
        if(status==s.status && (previous==text || now-at<2000)) return false
        status=s.status;previous=text;at=now
        return true
    }
}

private val stagePattern=Regex("""(?:^|[,{\s])"?(dns|dial|tls|ttfb|body)"?\s*:\s*(\d{1,8})(?=[,}\s]|$)""")
internal fun stageTimes(text:String):Map<String,Long> =
    stagePattern.findAll(text).associate { it.groupValues[1] to it.groupValues[2].toLong() }

private val fieldPattern=Regex("""(?:^|[;\s])(probe_scope|failed_stage|http_status|reason|elapsed_ms|duration_ms|bypass_mode|trigger|attempt|stage|phase|scope|protocol|retry_ms|target|endpoint_dns|generation|transport|validated|change|wifi_state|mobile_state|private_transport|link_dns)=([a-zA-Z0-9_]+)(?=$|[,;\s])""")
private val safeValues=setOf("wifi","cellular","other","true","false","lost","available","handover","suspended",
    "no_route","portal","validated","unvalidated","absent","multiple","bind_failed","no_link","stale_link",
    "initial","retain_pending","retain_verified","underlay_lost","underlay_suspended","no_underlay",
    "path_changed","health_alternative","preferred","failed_paths_cooldown","wifi_cooldown","wifi_ready","wifi_check","hysteria2","reality","primary","secondary","candidate","passed","failed",
    "resumed","resolvers","path","timer","generation_changed","validation_returned","physical_update","health_threshold",
    "outbound","capture","endpoint_dns","skipped","dns","dial","tls","ttfb","body","none","connectivity_unknown",
    "policy_direct","os_excluded","explicit_user","physical_path","captive_portal","timeout","authentication","certificate_pin",
    "reality_authentication","configuration","core","verification","capture_unavailable","rejected","transport","network","cancelled")
internal fun BackendEvent.safe():BackendEvent {
    val fields=fieldPattern.findAll(detail).mapNotNull { match ->
        val (k,v)=match.destructured
        if(v in safeValues || (k in setOf("http_status","elapsed_ms","duration_ms","attempt","generation","retry_ms") && (v.toIntOrNull() ?: -1) in 0..PeregrineSpec.RECOVERY_WINDOW_MS)) "$k=$v" else null
    }.toMutableList()
    val times=stageTimes(detail)
    if(times.isNotEmpty()) fields.add("stages_ms="+times.entries.joinToString(",","{","}") { it.key+":"+it.value })
    val event=code.takeIf { it in setOf("policy.owner_unresolved","policy.shared_uid","policy.bypass") || it.matches(Regex("""(state|health|core|capture|backend|recovery|network|vpn|diagnose|inspector)\.[a-z_]{1,48}""")) } ?: "event"
    return copy(level=level.takeIf { it in setOf("INFO","WARN","ERROR") } ?: "INFO",code=event,detail=fields.joinToString(" "))
}
