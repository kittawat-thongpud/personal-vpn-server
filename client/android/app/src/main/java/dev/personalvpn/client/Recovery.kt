package dev.personalvpn.client

import kotlinx.coroutines.channels.ReceiveChannel
import kotlinx.coroutines.*
import kotlinx.coroutines.withTimeoutOrNull

// A queued callback from the old network must not consume the retry backoff.
// A genuine change may wake it immediately; cancellation always remains prompt.
internal suspend fun awaitNetworkChange(events: ReceiveChannel<Unit>, timeoutMs: Long, changed: () -> Boolean) {
    withTimeoutOrNull(timeoutMs) { while (!changed()) events.receive() }
}

internal fun restoredLink(previous:Underlay, current:Underlay) =
    (current==Underlay.Validated && previous!=Underlay.Validated) ||
        (previous in setOf(Underlay.Offline,Underlay.Portal) && current==Underlay.Unknown)

internal class SessionBlocked(val category: String, val networkGeneration: Long? = null) : Exception(category)
internal class StaleNetwork : CancellationException("Network generation changed")

// The owner cancels this supervisor on Disconnect/revoke. Unexpected worker
// failure or completion cannot silently leave a desired session without a worker.
internal suspend fun superviseRecovery(desired: () -> Boolean, run: suspend () -> Unit,
    failed: (Int, Exception) -> Unit, wait: suspend (Int) -> Unit) {
    var failures = 0
    while (currentCoroutineContext().isActive && desired()) {
        try {
            run()
            if (!desired()) return
            throw IllegalStateException("Recovery worker completed unexpectedly")
        } catch (cancel: CancellationException) {
            currentCoroutineContext().ensureActive()
            if (!desired()) return
            if (failures>=PeregrineSpec.RETRY_CAP) throw SessionBlocked("worker_unavailable")
            failures++; failed(failures, IllegalStateException("Recovery worker cancelled unexpectedly", cancel)); wait(failures)
        }
        catch (blocked: SessionBlocked) { throw blocked }
        catch (error: Exception) {
            currentCoroutineContext().ensureActive()
            if (!desired()) return
            if (failures>=PeregrineSpec.RETRY_CAP) throw SessionBlocked("worker_unavailable")
            failures++; failed(failures, error); wait(failures)
        }
    }
}

internal fun physicalBinding(network:String,iface:String) = network+"/"+iface

internal data class NetworkChoice(val id: String, val path: String, val validated: Boolean,
    val suspended: Boolean, val wifi: Boolean, val metered: Boolean) {
    // Android's internet validation can fluctuate without changing the route.
    val generationKey get() = "$path/$suspended"
    val score get() = (if (!suspended) 1000 else 0) + (if (validated) 100 else 0) + (if (wifi) 2 else 1)
}
internal fun chooseNetwork(values: List<NetworkChoice>, current: String?): NetworkChoice? =
    values.sortedWith(compareByDescending<NetworkChoice> { it.score }.thenByDescending { it.id == current }.thenBy { it.id }).firstOrNull()

internal data class NetworkSelection(val choice: NetworkChoice?, val reason: String)

// Android may retire mobile data after bringing up a new Wi-Fi Network.
// Only a newly usable link is a handover hint. A validation bit change on
// a link that was already present must never restart a verified tunnel.
internal fun preferNewWifi(current:NetworkChoice?, next:NetworkChoice?, alreadyRouted:Boolean,
                           hasRoute:Boolean, portal:Boolean):Boolean =
    current!=null && !current.wifi && !current.suspended && next!=null && next.wifi &&
        !next.suspended && !alreadyRouted && hasRoute && !portal &&
        (next.validated || !current.validated)

// Called under the service's control lock. Android validation describes its own
// probes, not whether our authenticated VPN transport works on this underlay.
// Retain a live/pending path until VPN health rejects it or Android removes it.
internal class UnderlaySelector(private val failedPathCooldownMs: Long = 30000) {
    private var verifiedPath: String? = null
    private var pendingWifi: String? = null
    private val failedUntil = mutableMapOf<String, Long>()

    fun reset() { verifiedPath = null; pendingWifi = null; failedUntil.clear() }

    // Routes can appear before Android classifies a captive network. Keep
    // the verified mobile transport alive while the login sockets use Wi-Fi.
    // Accept this particular arrival once, when it actually becomes ready.
    fun offerWifi(current:NetworkChoice?, next:NetworkChoice, alreadyRouted:Boolean,
                  hasRoute:Boolean, portal:Boolean):Boolean {
        if(current==null || current.wifi || current.suspended || !next.wifi || next.suspended || !hasRoute)
            return false
        if(!alreadyRouted && verifiedPath==current.generationKey && (!next.validated || portal))
            pendingWifi=next.generationKey
        if(pendingWifi==next.generationKey) {
            if(!next.validated || portal) return false
            pendingWifi=null
            return true
        }
        return preferNewWifi(current,next,alreadyRouted,hasRoute,portal)
    }

    fun verified(choice: NetworkChoice) {
        verifiedPath = choice.generationKey
        if(choice.wifi) pendingWifi=null
        failedUntil.remove(choice.generationKey)
    }

    fun failed(choice: NetworkChoice, now: Long) {
        if (verifiedPath == choice.generationKey) verifiedPath = null
        pendingWifi=null
        failedUntil[choice.generationKey] = now + failedPathCooldownMs
    }

    fun select(values: List<NetworkChoice>, previous: NetworkChoice?, now: Long, retainCurrent: Boolean = true): NetworkSelection {
        val present = values.map { it.generationKey }.toSet()
        if(pendingWifi !in present) pendingWifi=null
        failedUntil.entries.removeAll { it.value <= now || it.key !in present }
        val current = values.firstOrNull { it.id == previous?.id }
        val usable = values.filterNot { it.suspended }
        if (retainCurrent && current != null && !current.suspended && current.generationKey == previous?.generationKey &&
            current.generationKey !in failedUntil) {
            return NetworkSelection(current, if (verifiedPath == current.generationKey) "retain_verified" else "retain_pending")
        }
        val eligible = usable.filterNot { it.generationKey in failedUntil }
        // If all paths just failed, retain this one for the normal bounded
        // health/retry loop instead of bouncing between failing interfaces.
        val selected = chooseNetwork(eligible, previous?.id)
            ?: current?.takeUnless { it.suspended }
            ?: chooseNetwork(usable, previous?.id)
            ?: chooseNetwork(values, previous?.id)
        val reason = when {
            selected == null -> "no_underlay"
            previous == null -> "initial"
            current == null -> "underlay_lost"
            current.suspended -> "underlay_suspended"
            current.generationKey != previous.generationKey -> "path_changed"
            selected.generationKey != current.generationKey -> if (current.generationKey in failedUntil) "health_alternative" else "preferred"
            current.generationKey in failedUntil -> "failed_paths_cooldown"
            else -> "preferred"
        }
        return NetworkSelection(selected, reason)
    }
}

// Capture release must still run when native transport teardown fails.
internal fun releaseSessionResources(closeCore: () -> Unit, closeCapture: () -> Unit) {
    releaseResources(closeCore, closeCapture)
}

internal fun releaseCoreResources(cancelPending: () -> Unit, readCounters: () -> Unit, close: () -> Unit) {
    releaseResources(cancelPending, readCounters, close)
}

private fun releaseResources(vararg operations: () -> Unit) {
    var failure: Exception? = null
    for (operation in operations) try { operation() } catch (error: Exception) {
        if (failure == null) failure = error else if (failure !== error) failure.addSuppressed(error)
    }
    failure?.let { throw it }
}

internal class HealthFailures(private val limit: Int = 2) {
    var count = 0; private set
    fun success() { count = 0 }
    fun failed(): Boolean { count++; return count >= limit }
}

internal object BackendFailures {
    // A later unavailable observer cannot explain away a failed capture.
    fun healthReason(prior:ReasonCode, phase:String, cause:String):ReasonCode = when {
        phase=="exit_comparison" || cause=="exit_mismatch" || prior==ReasonCode.CaptureMismatch ->
            ReasonCode.CaptureMismatch
        phase=="capture" || cause=="dns" || prior==ReasonCode.ConnectivityUnknown ->
            ReasonCode.ConnectivityUnknown
        else -> ReasonCode.ProbeUnavailable
    }
    fun stage(phase:String, failed:String?, http:Int):String? = when {
        phase!="outbound" && phase!="capture" -> null
        failed in setOf("dns","dial","tls","ttfb","body") -> "$phase · $failed"
        http in 300..599 -> "$phase · HTTP $http"
        else -> null
    }
    fun reason(error: Throwable): String {
        val text = generateSequence(error) { it.cause?.takeIf { cause -> cause !== it } }.take(8)
            .joinToString(" ") { it.message.orEmpty().take(2048) }.lowercase()
        // Only return fixed categories. Native messages may contain URLs,
        // authentication material or user destinations and are never copied.
        return when {
            generateSequence(error) { it.cause }.take(8).any { it is java.net.UnknownHostException } -> "dns"
            "captured exit differs" in text -> "exit_mismatch"
            "health http status" in text -> "http_status"
            "health response invalid" in text -> "health_response"
            "reality verification failed" in text -> "reality_authentication"
            "pin mismatch" in text -> "certificate_pin"
            "certificate" in text || "x509" in text -> "certificate_validation"
            "timeout" in text || "timed out" in text || "deadline exceeded" in text -> "timeout"
            "no such host" in text || "unknownhost" in text || "name resolution" in text -> "dns"
            "connection reset" in text || "forcibly closed" in text -> "connection_reset"
            "connection refused" in text -> "connection_refused"
            "eof" in text || "unexpected end" in text -> "connection_closed"
            "authentication" in text || "unauthorized" in text || "invalid password" in text -> "authentication"
            "tls" in text || "handshake" in text -> "tls_handshake"
            "network" in text || "connect" in text -> "network"
            else -> "backend_error"
        }
    }
}
