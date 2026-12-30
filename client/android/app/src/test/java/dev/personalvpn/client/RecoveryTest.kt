package dev.personalvpn.client

import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import org.junit.Assert.*
import org.junit.Test

class RecoveryTest {
    @Test fun validationDuringHealthySessionCannotWakeLaterFailure() = runBlocking {
        val events = Channel<Unit>(Channel.CONFLATED)
        val initial = RetryObservation(7, 0)
        val failedAt = initial.copy(restoration = 1)
        var current = failedAt
        events.trySend(Unit)
        val waiting = async(start = CoroutineStart.UNDISPATCHED) {
            awaitNetworkChange(events, 30_000) { failedAt.trigger(current) != null }
        }
        assertNull(failedAt.trigger(current))
        assertTrue(waiting.isActive)
        current = current.copy(restoration = 2)
        events.trySend(Unit)
        withTimeout(1_000) { waiting.await() }
        assertEquals("validation_returned", failedAt.trigger(current))
        assertEquals("generation_changed", failedAt.trigger(current.copy(generation = 8)))
    }

    @Test fun bindingIncludesBothNetworkAndInterface() {
        val initial=physicalBinding("101","wlan0")
        assertNotEquals(initial,physicalBinding("101","rmnet0"))
        assertNotEquals(initial,physicalBinding("102","wlan0"))
        val link=NetworkChoice("101",initial,true,false,true,false)
        assertEquals(link.generationKey,link.copy(validated=false,metered=true).generationKey)
        assertNotEquals(link.generationKey,link.copy(suspended=true).generationKey)
    }
    @Test fun supervisorRecoversFailureUnexpectedCompletionAndChildCancellation() = runBlocking {
        var desired = true; var runs = 0; val failed = mutableListOf<Int>()
        superviseRecovery({ desired }, {
            when (++runs) { 1 -> error("worker failure"); 2 -> Unit; 3 -> throw CancellationException("child ended"); else -> desired = false }
        }, { attempt, _ -> failed += attempt }, { yield() })
        assertEquals(4, runs); assertEquals(listOf(1, 2, 3), failed)
    }
    @Test fun explicitStopDoesNotRestartAndBlockedConfigDoesNotSpin() = runBlocking {
        var runs = 0
        val worker = launch { superviseRecovery({ true }, { runs++; awaitCancellation() }, { _, _ -> error("restart after stop") }, {}) }
        yield(); worker.cancelAndJoin(); assertEquals(1, runs)
        try { superviseRecovery({ true }, { throw SessionBlocked("configuration") }, { _, _ -> error("blocked retry") }, {}); fail("Expected blocked session") }
        catch (blocked: SessionBlocked) { assertEquals("configuration", blocked.category) }
    }
    @Test fun transportFailureAfterStopDoesNotReportRetry() = runBlocking {
        var desired = true
        superviseRecovery({ desired }, {
            desired = false
            throw java.io.IOException("Socket closed when VPN permission was revoked")
        }, { _, _ -> fail("The stopped session reported a retry") }, { fail("The stopped session entered backoff") })
    }
    @Test fun validatedCellularWinsOverStaleWifiAndMetadataDoesNotResetTransport() {
        val wifi = NetworkChoice("wifi", "wifi/path", false, false, true, false)
        val mobile = NetworkChoice("mobile", "mobile/path", true, false, false, true)
        assertEquals(mobile, chooseNetwork(listOf(wifi, mobile), wifi.id))
        assertEquals(wifi, chooseNetwork(listOf(wifi, mobile.copy(suspended = true)), mobile.id))
        assertEquals(wifi.generationKey, wifi.copy(metered = true).generationKey)
        assertNotEquals(wifi.generationKey, wifi.copy(path = "wifi/new-address").generationKey)
        assertEquals(wifi.generationKey, wifi.copy(validated = true).generationKey)
        assertNotEquals(wifi.generationKey, wifi.copy(suspended = true).generationKey)
        assertEquals(null, chooseNetwork(emptyList(), wifi.id))
    }
    @Test fun oneFailedVerificationDoesNotRestartAndSuccessClearsMisses() {
        val failures = HealthFailures()
        assertFalse(failures.failed()); failures.success(); assertFalse(failures.failed()); assertTrue(failures.failed())
    }
    private val cell=NetworkChoice("m","m/data",true,false,false,true)
    private val ready=NetworkChoice("w","w/wifi",true,false,true,false)
    private val waiting=ready.copy(validated=false)
    private fun UnderlaySelector.update(prev:NetworkChoice,now:Long,vararg links:NetworkChoice) =
        select(links.toList(),prev,now,returnFromCellular=true)

    @Test fun portalBeforeOrAfterMobileVerificationReturnsOnTheSameWifi() {
        for (before in listOf(false,true)) {
            val selector=UnderlaySelector()
            if (!before) selector.verified(cell)
            val initial=selector.update(cell,1526,cell,waiting)
            assertEquals(cell,initial.choice)
            assertEquals(if(before) "retain_pending" else "retain_verified",initial.reason)
            selector.verified(cell)
            assertEquals(cell,selector.update(cell,4422,cell,waiting.copy(portal=true)).choice)
            assertEquals(cell,selector.update(cell,190000,cell,ready.copy(portal=true)).choice)
            val restored=selector.update(cell,194250,cell,ready)
            assertEquals(ready,restored.choice)
            assertEquals("wifi_ready",restored.reason)
            selector.verified(ready)
            assertEquals("retain_verified",selector.update(ready,195000,cell,ready).reason)
        }
    }
    @Test fun routeAndValidationCanArriveInEitherOrderWithoutDroppingTheLiveRadio() {
        for (mobile in listOf(cell,cell.copy(validated=false))) {
            val selector=UnderlaySelector()
            selector.verified(mobile)
            for (incomplete in listOf(ready.copy(routed=false),ready.copy(suspended=true),
                ready.copy(portal=true),waiting,waiting.copy(portal=true))) {
                assertEquals(mobile,selector.update(mobile,1,mobile,incomplete).choice)
            }
            assertEquals(ready,selector.update(mobile,2,mobile,ready).choice)
            assertEquals(ready,selector.update(ready,3,ready,mobile).choice)
            assertEquals(waiting,selector.update(mobile,4,waiting).choice)
        }
    }
    @Test fun verifiedCellularSurvivesUnvalidatedWifiUntilReadyOrLinkLoss() {
        val mobile=cell.copy(validated=false)
        val selector=UnderlaySelector()
        selector.verified(mobile)
        for(i in 0..5) {
            val result=selector.update(mobile,i*30000L,mobile,waiting)
            assertEquals(mobile,result.choice)
            assertEquals("retain_verified",result.reason)
        }
        selector.failed(mobile,160000)
        assertEquals(waiting,selector.update(mobile,160001,mobile,waiting).choice)
        assertEquals(waiting,selector.update(mobile,160002,waiting).choice)
    }
    @Test fun repeatedFailureRechecksWithoutSwitchingOffWorkingMobile() {
        val selector=UnderlaySelector()
        selector.verified(ready)
        selector.failed(ready,10)
        val fallback=selector.update(ready,10,cell,ready)
        assertEquals(cell,fallback.choice)
        assertEquals(30010L,fallback.reconsiderAt)
        selector.verified(cell)
        assertEquals(cell,selector.update(cell,30009,cell,ready).choice)
        assertNull(selector.update(cell,30009,cell,waiting).reconsiderAt)
        assertEquals(30010L,selector.update(cell,30009,cell,ready).reconsiderAt)
        val links=listOf(cell,ready)
        val trial=selector.update(cell,30010,cell,ready)
        assertEquals(cell,trial.choice)
        assertEquals(ready,trial.checkWifi)
        assertEquals(ready,selector.select(links,cell,30050,true,true,ready).choice)
        // Even after an outbound succeeds, TUN verification can still fail.
        selector.failed(ready,31000)
        assertEquals(91000L,selector.update(ready,31000,cell,ready).reconsiderAt)
        selector.verified(cell)
        assertEquals(cell,selector.update(cell,61001,cell,ready).choice)
        assertEquals(cell,selector.update(cell,62000,waiting,cell).choice)
        assertEquals(91000L,selector.update(cell,63000,cell,ready).reconsiderAt)
        var due=91000L
        for (next in listOf(120000L,300000L,300000L,300000L)) {
            assertNull(selector.update(cell,due-1,cell,ready).checkWifi)
            val expired=selector.update(cell,due,cell,ready)
            assertEquals(cell,expired.choice)
            assertEquals(ready,expired.checkWifi)
            selector.wifiCheckFailed(ready,due)
            assertEquals(due+next,selector.update(cell,due,cell,ready).reconsiderAt)
            due+=next
        }
        assertEquals(ready,selector.select(links,cell,due,true,true,ready).choice)
        selector.verified(ready)
        selector.failed(ready,due+1)
        assertEquals(due+30001,selector.update(ready,due+1,cell,ready).reconsiderAt)
    }
    @Test fun candidateGrantIsNotPortableAndNoMobileLossIsDelayed() {
        val selector=UnderlaySelector()
        selector.failed(ready,0)
        selector.verified(cell)
        val links=listOf(cell,ready)
        val stale=ready.copy(path="old")
        assertEquals(cell,selector.select(links,cell,35000,true,true,stale).choice)
        for (bad in listOf(waiting,ready.copy(portal=true),ready.copy(routed=false),ready.copy(suspended=true))) {
            val invalid=selector.select(listOf(cell,bad),cell,35001,true,true,ready)
            assertEquals(cell,invalid.choice)
            assertNull(invalid.checkWifi)
        }
        assertNull(selector.select(links,cell,35002,true,false,ready).checkWifi)
        assertEquals(cell,selector.select(links,cell,35002,true,false,ready).choice)
        assertNull(selector.update(cell,35003,cell,ready,ready.copy(id="z",path="z")).checkWifi)
        selector.wifiCheckFailed(ready,35100)
        assertEquals(ready,selector.update(cell,35101,ready).choice)
        selector.reset()
        assertEquals(ready,selector.update(cell,35102,cell,ready).choice)
    }
    @Test fun lateWakeDoesNotReplayMissedTrialsOrScanOnMobileAlone() {
        val selector=UnderlaySelector()
        selector.failed(ready,0)
        selector.verified(cell)
        val afterSleep=selector.update(cell,900000,cell,ready)
        assertEquals(ready,afterSleep.checkWifi)
        selector.wifiCheckFailed(ready,900000)
        assertEquals(960000L,selector.update(cell,900001,cell,ready).reconsiderAt)
        repeat(30) {
            val only=selector.update(cell,930000L+it*30000L,cell)
            assertEquals(cell,only.choice)
            assertNull(only.checkWifi)
            assertNull(only.reconsiderAt)
        }
    }
    @Test fun ambiguousRadiosDelayReturnWithoutLosingTheReadyCandidate() {
        val selector=UnderlaySelector()
        val other=cell.copy(id="ethernet",path="lan",cellular=false)
        selector.verified(cell)
        assertEquals(cell,selector.update(cell,1,cell,ready,other).choice)
        assertEquals(cell,selector.update(cell,2,cell,ready,ready.copy(id="second",path="other")).choice)
        assertEquals(ready,selector.update(cell,3,cell,ready).choice)
        assertEquals(other,selector.update(other,4,ready,other).choice)
        assertEquals(cell,selector.select(listOf(cell,ready),cell,5).choice)
    }
    @Test fun validationFluctuationsDoNotMoveAnActiveWifiToMobile() {
        val selector=UnderlaySelector()
        selector.verified(ready)
        assertEquals(waiting,selector.update(ready,1,waiting,cell).choice)
        assertEquals("retain_verified",selector.update(waiting,2,ready,cell).reason)
    }
    @Test fun healthyAndPendingPathsSurviveValidationOscillation() {
        val wifi = NetworkChoice("wifi", "wifi/path", true, false, true, false)
        val mobile = NetworkChoice("mobile", "mobile/path", true, false, false, true)
        val selector = UnderlaySelector()
        selector.verified(wifi)
        var selected = wifi
        repeat(8) { round ->
            val updated = wifi.copy(validated = round % 2 == 0)
            val decision = selector.select(listOf(updated, mobile), selected, round.toLong())
            assertEquals(updated, decision.choice)
            assertEquals("retain_verified", decision.reason)
            selected = decision.choice!!
        }
        selector.reset()
        val pending = selector.select(listOf(wifi.copy(validated = false), mobile), wifi, 10)
        assertEquals(wifi.id, pending.choice?.id)
        assertEquals("retain_pending", pending.reason)
        val inactive = selector.select(listOf(wifi.copy(validated = false), mobile), wifi, 11, retainCurrent = false)
        assertEquals("Before a session starts, prefer the validated network", mobile, inactive.choice)
    }
    @Test fun rejectedPathMovesToAlternativeWithoutBouncingBetweenFailedPaths() {
        val wifi = NetworkChoice("wifi", "wifi/path", true, false, true, false)
        val mobile = NetworkChoice("mobile", "mobile/path", true, false, false, true)
        val selector = UnderlaySelector()
        selector.verified(wifi)
        selector.failed(wifi, 100)
        val replacement = selector.select(listOf(wifi, mobile), wifi, 100)
        assertEquals(mobile, replacement.choice)
        assertEquals("health_alternative", replacement.reason)
        selector.failed(mobile, 200)
        val retained = selector.select(listOf(wifi, mobile), mobile, 200)
        assertEquals(mobile, retained.choice)
        assertEquals("failed_paths_cooldown", retained.reason)
        val eligibleAgain = selector.select(listOf(wifi, mobile), mobile, 30101)
        assertEquals(wifi, eligibleAgain.choice)
        selector.verified(wifi)
        assertEquals("retain_verified", selector.select(listOf(wifi, mobile), wifi, 30102).reason)
    }
    @Test fun trueLossSuspensionAndPathChangesRemainImmediate() {
        val wifi = NetworkChoice("wifi", "wifi/path", true, false, true, false)
        val mobile = NetworkChoice("mobile", "mobile/path", true, false, false, true)
        val selector = UnderlaySelector()
        selector.verified(wifi)
        assertEquals("underlay_lost", selector.select(listOf(mobile), wifi, 1).reason)
        val suspended = selector.select(listOf(wifi.copy(suspended = true), mobile), wifi, 2)
        assertEquals(mobile, suspended.choice)
        assertEquals("underlay_suspended", suspended.reason)
        val changed = wifi.copy(path = "wifi/new-address")
        assertEquals("path_changed", selector.select(listOf(changed), wifi, 3).reason)
        assertEquals("retain_pending", selector.select(listOf(changed), changed, 4).reason)
        assertEquals("no_underlay", selector.select(emptyList(), changed, 5).reason)
    }
    @Test fun freshVerifiedHealthClearsThePathPenaltyAndLossIgnoresCooldown() {
        val wifi = NetworkChoice("wifi", "wifi/path", true, false, true, false)
        val mobile = NetworkChoice("mobile", "mobile/path", true, false, false, true)
        val selector = UnderlaySelector()
        selector.failed(wifi, 0)
        selector.verified(wifi)
        assertEquals("retain_verified", selector.select(listOf(wifi, mobile), wifi, 1).reason)
        selector.failed(mobile, 2)
        val lost = selector.select(listOf(mobile), wifi, 3)
        assertEquals(mobile, lost.choice)
        assertEquals("underlay_lost", lost.reason)
    }
    @Test fun captureIsReleasedWhenNativeTeardownThrows() {
        val calls = mutableListOf<String>()
        val failure = IllegalStateException("native teardown failed")
        try {
            releaseSessionResources({ calls += "core"; throw failure }, { calls += "capture" })
            fail("Teardown error must still be reported")
        } catch (error: IllegalStateException) { assertSame(failure, error) }
        assertEquals(listOf("core", "capture"), calls)
    }
    @Test fun nativeCloseStillRunsAfterCancellationAndCounterErrors() {
        val calls = mutableListOf<String>()
        val cancellationFailure = IllegalStateException("cancel failed")
        val counterFailure = IllegalStateException("counter failed")
        try {
            releaseCoreResources(
                { calls += "cancel"; throw cancellationFailure },
                { calls += "counters"; throw counterFailure },
                { calls += "close" })
            fail("Cleanup errors must remain visible")
        } catch (error: IllegalStateException) {
            assertSame(cancellationFailure, error)
            assertArrayEquals(arrayOf(counterFailure), error.suppressed)
        }
        assertEquals(listOf("cancel", "counters", "close"), calls)
    }
    @Test fun destructionWaitsForWorkerCleanupBeforeReleasingCaptureAndCancellingScope() = runBlocking {
        val lifecycle = kotlinx.coroutines.sync.Mutex()
        val service = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val entered = CompletableDeferred<Unit>()
        val workerReleased = CompletableDeferred<Unit>()
        val calls = mutableListOf<String>()
        val worker = service.launch {
            lifecycle.lock()
            try { entered.complete(Unit); awaitCancellation() }
            finally {
                withContext(NonCancellable) { workerReleased.await(); calls += "worker" }
                lifecycle.unlock()
            }
        }
        entered.await(); worker.cancel()
        val cleanup = service.launch(start = CoroutineStart.UNDISPATCHED) {
            try {
                lifecycle.lock()
                try { releaseSessionResources({ calls += "core" }, { calls += "capture" }) }
                finally { lifecycle.unlock() }
            } finally { service.cancel() }
        }
        assertTrue("Pending cleanup must not cancel its own scope", service.isActive)
        assertFalse(cleanup.isCompleted)
        workerReleased.complete(Unit)
        cleanup.join()
        assertEquals(listOf("worker", "core", "capture"), calls)
        assertFalse(service.isActive)
    }
    @Test fun nativeFailureIsCategorizedWithoutCredentials() {
        assertEquals("dns",BackendFailures.reason(Exception("outer",java.net.UnknownHostException("example.test"))))
        val secret = "private-profile-credential"
        assertEquals("reality_authentication", BackendFailures.reason(Exception("Get https://$secret/: reality verification failed")))
        assertEquals("connection_closed", BackendFailures.reason(Exception("Get https://$secret/: EOF")))
        assertEquals("certificate_validation", BackendFailures.reason(Exception("wrapped", Exception("x509: certificate signed by unknown authority"))))
        assertEquals("backend_error", BackendFailures.reason(Exception(secret)))
        assertEquals("exit_mismatch", BackendFailures.reason(Exception("Captured exit differs from authenticated outbound")))
        assertEquals("http_status", BackendFailures.reason(Exception("health HTTP status 503")))
    }
    @Test fun staleCallbackDoesNotSkipBackoff() = runBlocking {
        val events = Channel<Unit>(Channel.CONFLATED)
        events.trySend(Unit)
        val waiting = async { awaitNetworkChange(events, 200) { false } }
        delay(50)
        assertFalse("The old callback must not finish the wait", waiting.isCompleted)
        waiting.await()
    }
    @Test fun newNetworkWakesBackoffAndCancellationIsPrompt() = runBlocking {
        val events = Channel<Unit>(Channel.CONFLATED)
        var changed = false
        val waiting = async { awaitNetworkChange(events, 30000) { changed } }
        yield(); changed = true; events.trySend(Unit)
        withTimeout(1000) { waiting.await() }
        val cancelled = launch { awaitNetworkChange(events, 30000) { false } }
        yield(); cancelled.cancelAndJoin()
        assertTrue(cancelled.isCancelled)
    }
}
