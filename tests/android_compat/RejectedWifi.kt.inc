// Both radios stay validated. Reject real health requests on Wi-Fi only.
// Re-apply once to start the failure without waiting for idle payload RX.
// No command, radio change or re-association may help the recovery.
val begin = Repository.logs.value.last().sequence
fun verifiedAfter(mark: Long, transport: String): Boolean {
    val log=Repository.logs.value
    val route=log.lastOrNull { it.code=="network.changed" } ?: return false
    return current.status=="Connected" && route.sequence>mark && "transport=$transport;" in route.detail &&
        log.any { it.sequence>route.sequence && it.code=="health.verified" &&
            it.detail.substringBefore(';')==route.detail.substringBefore(';') }
}
fun stablePair()=wifi==initial && valid && !portal && cell==mobile && cm.activeNetwork==vpn
Repository.instrumentedWifiReject=true
try {
    TunnelService.command(context,TunnelService.RECONNECT)
    requireState("controlled Wi-Fi failure and verified cellular fallback",60) {
        stablePair() && verifiedAfter(begin,"cellular")
    }
    val fallback=Repository.logs.value.last { it.code=="network.changed" }.sequence
    requireState("failed Wi-Fi trial without displacing cellular",65) {
        stablePair() && verifiedAfter(begin,"cellular") && Repository.logs.value.any {
            it.sequence>fallback && it.code=="network.wifi_check" && "reason=failed" in it.safe().detail
        }
    }
    val rejected=Repository.logs.value.last { it.code=="network.wifi_check" }.sequence
    check(Repository.logs.value.none { it.sequence>fallback && it.code in setOf("network.changed","core.stopped","state.degraded") })
    probe("rejected")
    probe("rejected-guard",shared)
    check(stablePair())
    Repository.instrumentedWifiReject=false
    requireState("second trial must succeed before moving the TUN to Wi-Fi",110) {
        stablePair() && verifiedAfter(rejected,"wifi")
    }
    val route=Repository.logs.value.last { it.code=="network.changed" }
    check(Repository.logs.value.any { it.sequence>rejected && it.sequence<route.sequence &&
        it.code=="network.wifi_check" && "reason=passed" in it.safe().detail })
    check(Repository.logs.value.none { it.sequence>fallback && it.sequence<route.sequence &&
        it.code in setOf("network.changed","core.stopped") })
    println("Verified automatic second Wi-Fi trial $proto " + Repository.logs.value.filter {
        it.sequence>begin && it.code in setOf("network.changed","network.selection","network.wifi_check","health.verified")
    }.joinToString { it.code+" "+it.safe().detail })
    probe("returned-retry")
    probe("returned-retry-guard",shared)
    check(stablePair())
} finally { Repository.instrumentedWifiReject=false }
