package dev.personalvpn.client

import kotlinx.coroutines.channels.ReceiveChannel
import kotlinx.coroutines.*
import kotlinx.coroutines.withTimeoutOrNull

// Compare against the failed probe, not the start of a possibly long-lived
// verified session. A queued validation from that session is already consumed.
internal data class RetryObservation(val generation: Long, val restoration: Long) {
    fun trigger(latest: RetryObservation): String? = when {
        generation != latest.generation -> "generation_changed"
        restoration != latest.restoration -> "validation_returned"
        else -> null
    }
}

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
    val suspended: Boolean, val wifi: Boolean, val metered: Boolean,
    val routed: Boolean = true, val portal: Boolean = false, val cellular: Boolean = !wifi) {
    val transport get() = when { wifi -> "wifi"; cellular -> "cellular"; else -> "other" }
    val radioStatus get() = when {
        suspended -> "suspended"
        !routed -> "no_route"
        portal -> "portal"
        validated -> "validated"
        else -> "unvalidated"
    }
    val readyWifi get() = wifi && routed && !suspended && validated && !portal
    // Android's internet validation can fluctuate without changing the route.
    val generationKey get() = "$path/$suspended"
    val score get() = (if (!suspended) 1000 else 0) + (if (validated) 100 else 0) + (if (wifi) 2 else 1)
}
internal fun List<NetworkChoice>.radioStatus(wifi: Boolean): String {
    val radios = filter { if (wifi) it.wifi else it.cellular }
    return when (radios.size) {
        0 -> "absent"
        1 -> radios.single().radioStatus
        else -> "multiple"
    }
}

internal fun chooseNetwork(values: List<NetworkChoice>, current: String?): NetworkChoice? =
    values.sortedWith(compareByDescending<NetworkChoice> { it.score }.thenByDescending { it.id == current }.thenBy { it.id }).firstOrNull()

internal data class NetworkSelection(val choice: NetworkChoice?, val reason: String,
    val reconsiderAt: Long? = null, val checkWifi: NetworkChoice? = null)

// Validation of the current path never tears down a working VPN. When on
// cellular, evaluate the complete Wi-Fi snapshot on every callback. Route,
// portal clearance and mobile verification may arrive in any order.
internal class UnderlaySelector(private val failedPathCooldownMs: Long = 30000) {
    private var verifiedPath: String? = null
    private val failedUntil = mutableMapOf<String, Long>()
    // A bad candidate must not strand a healthy cellular session on mobile,
    // nor interrupt it every 30s. Keep this separate from active outage retry.
    private data class Penalty(val failures: Int, val due: Long)
    private val wifiPenalty = mutableMapOf<String,Penalty>()

    fun reset() {
        verifiedPath = null
        failedUntil.clear()
        wifiPenalty.clear()
    }

    fun verified(choice: NetworkChoice) {
        verifiedPath = choice.generationKey
        failedUntil.remove(choice.generationKey)
        wifiPenalty.remove(choice.generationKey)
    }

    fun wifiCheckFailed(choice: NetworkChoice, now: Long) {
        require(choice.wifi)
        val key = choice.generationKey
        val failures = minOf(4, (wifiPenalty[key]?.failures ?: 0) + 1)
        val multiplier = when(failures) { 1 -> 1; 2 -> 2; 3 -> 4; else -> 10 }
        wifiPenalty[key] = Penalty(failures, now + failedPathCooldownMs * multiplier)
    }

    fun failed(choice: NetworkChoice, now: Long) {
        if (verifiedPath == choice.generationKey) verifiedPath = null
        if (choice.wifi) wifiCheckFailed(choice, now)
        failedUntil[choice.generationKey] = now + failedPathCooldownMs
    }

    fun select(values: List<NetworkChoice>, previous: NetworkChoice?, now: Long, retainCurrent: Boolean = true,
               returnFromCellular: Boolean = false, checkedWifi: NetworkChoice? = null): NetworkSelection {
        val present = values.map { it.generationKey }.toSet()
        wifiPenalty.keys.retainAll(present)
        failedUntil.entries.removeAll { it.value <= now || it.key !in present }
        val current = values.firstOrNull { it.id == previous?.id }
        val usable = values.filterNot { it.suspended }
        // Keep the hint through a third link, a mobile handover or a
        // cooldown. Never override a missing, suspended or rejected primary.
        val wifi = usable.singleOrNull { it.wifi }?.takeIf { it.readyWifi }
        val canReturn = returnFromCellular && wifi != null && current != null && current.cellular && !current.wifi &&
            usable.all { it.id == current.id || it.id == wifi.id }
        val deadline = wifi?.let { wifiPenalty[it.generationKey]?.due }
        if (retainCurrent && current != null && !current.suspended && current.generationKey == previous?.generationKey &&
            current.generationKey !in failedUntil) {
            if (canReturn) {
                if (deadline != null && deadline > now) return NetworkSelection(current, "wifi_cooldown", deadline)
                if (deadline != null && verifiedPath == current.generationKey && checkedWifi != wifi)
                    return NetworkSelection(current, "wifi_check", checkWifi = wifi)
                return NetworkSelection(wifi, "wifi_ready")
            }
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
        // A health rejection can select mobile in this same call. No
        // further callbacks are guaranteed before the penalty expires.
        val retry = if (returnFromCellular && selected != null && selected.cellular && !selected.wifi &&
            wifi != null && usable.size == 2) deadline?.takeIf { it > now } else null
        return NetworkSelection(selected, reason, retry)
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
