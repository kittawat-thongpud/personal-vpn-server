package dev.personalvpn.client

import android.content.Context
import android.content.Intent
import android.net.VpnService
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import androidx.test.core.app.ApplicationProvider
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Until
import dev.personalvpn.personalvpn.Personalvpn
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.Before
import org.junit.After
import org.junit.runner.RunWith
import java.net.NetworkInterface
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout

@RunWith(AndroidJUnit4::class)
class TunnelInstrumentedTest {
    @Before fun enableFixtureDiagnostics() { Repository.instrumentedDiagnostics = true; Repository.instrumentedCertificate = fixture().getString("ca") }
    @After fun disableFixtureDiagnostics() { Repository.instrumentedCaptureDelay=false; Repository.instrumentedCancelPhase=""; Repository.instrumentedBackgroundReview=null;Repository.instrumentedConnectHold=false;Repository.instrumentedSlowHealth=false;Repository.instrumentedHealthFailure = 0; Repository.instrumentedDiagnostics = false; Repository.instrumentedCertificate = null }
    private fun fixture() = JSONObject(String(java.util.Base64.getDecoder().decode(InstrumentationRegistry.getArguments().getString("fixture")!!)))
    private val context: Context get() = ApplicationProvider.getApplicationContext()
    private fun launchHome(): ActivityScenario<MainActivity> {
        val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        device.wakeUp(); device.pressHome()
        // Network tests launch a separate-UID companion and widget capability.
        // A UI case must start with its own fresh Activity task, irrespective of
        // which task those integration checks left in the foreground.
        val activity=ActivityScenario.launch<MainActivity>(Intent(context, MainActivity::class.java).setAction("dev.personalvpn.TEST_HOME").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
        // Removing a task returns focus to Launcher asynchronously. Confirm the
        // actual foreground after a fresh test Activity launch; the shell start
        // models reopening the launcher, without bypassing any VPN assertion.
        waitFor("Test app is foreground",15) {
            refreshAccessibility()
            if(device.hasObject(By.pkg(EngineConfig.APP)))true
            else { device.executeShellCommand("am start -W -n dev.personalvpn.client/.MainActivity -a dev.personalvpn.TEST_HOME --activity-single-top");false }
        }
        return activity
    }
    private fun uiHierarchy(): String = runCatching {
        val output = java.io.ByteArrayOutputStream()
        UiDevice.getInstance(InstrumentationRegistry.getInstrumentation()).dumpWindowHierarchy(output)
        output.toString("UTF-8")
    }.getOrDefault("UI hierarchy unavailable")
    private fun waitFor(reason: String, seconds: Int = 90, check: () -> Boolean) {
        val until = System.currentTimeMillis() + seconds * 1000L
        while (System.currentTimeMillis() < until) { if (check()) return; Thread.sleep(300) }
        error("$reason: ${Repository.state.value.status}; events=" + Repository.logs.value.takeLast(8).joinToString { "${it.code}:${it.detail}" })
    }
    private fun refreshAccessibility() {
        // Compose filtering can leave removed lazy-list nodes in the Android
        // accessibility cache without throwing StaleObjectException. API 34's
        // public cache invalidation fetches the current tree before input.
        // https://developer.android.com/reference/android/app/UiAutomation#clearCache()
        if (android.os.Build.VERSION.SDK_INT >= 34) {
            InstrumentationRegistry.getInstrumentation().uiAutomation.clearCache()
        }
    }
    // Re-query the current tree after filtering; retain every policy assertion.
    private fun clickFresh(selector: androidx.test.uiautomator.BySelector) {
        val device=UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        try { waitFor("Click $selector",20) {
            refreshAccessibility()
            try { device.findObject(selector)?.let { it.click();true }?:false }
            catch(_: androidx.test.uiautomator.StaleObjectException) { false }
        } } catch(error: IllegalStateException) { throw IllegalStateException("Input target $selector unavailable; ${uiHierarchy()}",error) }
        device.waitForIdle()
    }
    private fun openSettingsDestination(label: String) {
        val device=UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        try {
            // A fresh Activity can replace the previous accessibility window
            // between lookup and tap without a StaleObjectException. Confirm
            // the navigation outcome before selecting a destination card.
            waitFor("Open Settings",20) {
                if(device.hasObject(By.text("CONNECTION & ROUTING")))true
                else { try { device.findObject(By.text("Settings"))?.click() } catch(_:androidx.test.uiautomator.StaleObjectException) { };false }
            }
            clickFresh(By.text(label))
        } catch(error: IllegalStateException) { throw IllegalStateException("Navigation to $label failed; ${uiHierarchy()}",error) }
    }
    private fun searchApps(text: String) {
        val device=UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        waitFor("Set app search",20) {
            refreshAccessibility()
            try { device.findObject(By.clazz("android.widget.EditText"))?.let { it.text=text;true }?:false }
            catch(_: androidx.test.uiautomator.StaleObjectException) { false }
        }
        device.waitForIdle()
    }
    private fun captureName() = NetworkInterface.getNetworkInterfaces().toList().firstOrNull { nic -> nic.inetAddresses.toList().any { it.hostAddress == "172.29.255.1" } }?.let { "${it.name}/${it.index}" }
    private fun verifiedGeneration(transport: String): String? {
        val events=Repository.logs.value
        val latest=events.lastOrNull { it.code=="network.changed" }?:return null
        if(!latest.detail.contains("transport=$transport;"))return null
        val generation=Regex("generation=([0-9]+);").find(latest.detail)?.groupValues?.get(1)?:return null
        assertFalse("A new path cannot inherit Connected before verification",
            latest.detail.contains("state=Connected;"))
        // Also require proof of authenticated health for this exact generation.
        return generation.takeIf { Repository.state.value.status=="Connected" &&
            events.any { it.code=="health.verified" && it.detail.startsWith("generation=$generation;") } }
    }
    private fun verifyRecoveryTraffic(protocol: String, transport: String, started: Long) {
        fun record(phase: String, generation: String, attempt: Int, reached: Boolean): Boolean {
            val current = verifiedGeneration(transport) == generation
            val outcome = if (!current) "superseded" else if (reached) "ok" else "failed"
            println("Recovery sample: protocol=$protocol transport=$transport generation=$generation phase=$phase attempt=$attempt elapsed_ms=${android.os.SystemClock.elapsedRealtime()-started} result=$outcome")
            return current
        }

        // Android can publish multiple physical-network generations during
        // one switch. Discard in-flight samples from a superseded generation,
        // then verify both paths again against the new authenticated epoch.
        recovery@ for (round in 1..4) {
            var candidate: String? = null
            waitFor("Verified $transport generation for traffic probe", 25) {
                candidate = verifiedGeneration(transport)
                candidate != null
            }
            val generation = checkNotNull(candidate)
            val https = probe()
            if (!record("https", generation, round, https)) continue
            assertTrue("Companion HTTPS after $transport recovery", https)
            if (protocol != "Hysteria 2") return
            for (attempt in 1..3) {
                if (generation != verifiedGeneration(transport)) continue@recovery
                val udp = probe(udp = true)
                if (!record("udp", generation, attempt, udp)) continue@recovery
                if (udp) return
            }
            error("Companion UDP remained unavailable after $transport recovery (generation $generation)")
        }
        error("Physical network kept changing during $transport recovery probes")
    }
    private fun probe(udp: Boolean = false,direct: Boolean = false, expectCapture: Boolean? = null, sample: String? = null): Boolean {
        val pkg=if (expectCapture==null) "dev.personalvpn.probe" else "dev.personalvpn.probe.solo"
        val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        device.executeShellCommand("am force-stop $pkg")
        device.executeShellCommand("run-as $pkg rm -f files/result.json")
        val ca = java.util.Base64.getEncoder().encodeToString(fixture().getString("ca").toByteArray())
        device.executeShellCommand("am start -W -n $pkg/dev.personalvpn.probe.ProbeActivity --ez udp $udp --ez direct $direct --ez sampling ${sample!=null} --es ca $ca")
        var result: JSONObject? = null
        waitFor("Companion network probe", 20) { val text = device.executeShellCommand("run-as $pkg cat files/result.json"); result = runCatching { JSONObject(text) }.getOrNull(); result != null }
        if (expectCapture!=null) assertEquals("OS capture for $pkg",expectCapture,result!!.getBoolean("captured"))
        if (sample!=null) {
            val values=checkNotNull(result)
            check(values.getBoolean("success")) { "Probe failed $sample "+values.optString("error") }
            val paths=values.getJSONArray("paths")
            val samples=values.getJSONArray("us")
            assertEquals(20, paths.length())
            assertEquals(20, samples.length())
            val expected=if (direct) "local" else "tunnel"
            val us=List(20) { index ->
                assertEquals("$sample socket destination",expected,paths.getString(index))
                samples.getLong(index)
            }.sorted()
            println("Android benchmark=$sample n=20 capture=$expectCapture endpoint=$expected success=20/20 median_us="+
                (us[9]+us[10])/2+" p95_us="+us[18])
        }
        if(!result!!.getBoolean("success")) {
            val r=checkNotNull(result)
            println("Companion delivery failed captured="+r.optBoolean("captured")+" status="+r.optInt("status")+" error="+r.optString("error")+" VPN="+Repository.state.value.status)
        }
        return result!!.getBoolean("success")
    }
    @Suppress("DEPRECATION")
    private fun stoppedCompletely(): Boolean {
        val cm=context.getSystemService(android.net.ConnectivityManager::class.java)
        val services=context.getSystemService(android.app.ActivityManager::class.java).getRunningServices(Int.MAX_VALUE)
        return !Repository.state.value.active && captureName()==null &&
            cm.allNetworks.none { cm.getNetworkCapabilities(it)?.hasTransport(android.net.NetworkCapabilities.TRANSPORT_VPN)==true } &&
            context.getSystemService(android.app.NotificationManager::class.java).activeNotifications.none { it.id==1 } &&
            services.none { it.service.className==TunnelService::class.java.name }
    }
    private fun slowRequests(): Int = runCatching {
        // Read the server's actual outstanding request count through adb
        // reverse. It must remain observable while a radio or the VPN stalls.
        val request=java.net.URL("https://127.0.0.1:18446/slow-count").openConnection(java.net.Proxy.NO_PROXY) as javax.net.ssl.HttpsURLConnection
        request.sslSocketFactory=fixtureTrust(fixture().getString("ca"));request.connectTimeout=1000;request.readTimeout=1000;request.useCaches=false
        try { request.inputStream.bufferedReader().use { it.readText().trim().toInt() } } finally { request.disconnect() }
    }.onFailure { println("Lab counter unavailable "+it.javaClass.simpleName) }.getOrDefault(-1)
    private fun diagnosisCount():String {
        val request=java.net.URL("https://127.0.0.1:18446/diagnosis-count").openConnection(java.net.Proxy.NO_PROXY) as javax.net.ssl.HttpsURLConnection
        request.sslSocketFactory=fixtureTrust(fixture().getString("ca"))
        request.connectTimeout=3000;request.readTimeout=3000;request.useCaches=false
        try { return request.inputStream.bufferedReader().use { it.readText().trim() } } finally { request.disconnect() }
    }

    @Test fun diagnoseOnlyOnConsentAndNoRedirect() {
        val original=Repository.config.value
        val p=Profile(name="Health fixture",hysteria=fixture().getJSONObject("hysteria").toString())
        Repository.save(Config(listOf(p),p.id))
        try {
            launchHome().use {
                clickFresh(By.text("Connect"))
                waitFor("Diagnosis setup") { Repository.state.value.status=="Connected" }
                assertEquals("0,0,0",diagnosisCount())
                openSettingsDestination("Inspector")
                clickFresh(By.text("Diagnose"))
                waitFor("Warning before any request",10) { UiDevice.getInstance(InstrumentationRegistry.getInstrumentation()).hasObject(By.textContains("real IP")) }
                assertEquals("0,0,0",diagnosisCount())
                clickFresh(By.text("Check once"))
                waitFor("Exactly one pair",10) { Repository.diagnosis.value=="HTTPS 204 · HTTP 302" }
                assertEquals("1,1,0",diagnosisCount())
                assertEquals("Connected",Repository.state.value.status)
                assertTrue(Repository.logs.value.any { it.code=="diagnose.start" && it.detail.contains("explicit_user") })
                assertTrue(Repository.logs.value.any { it.code=="diagnose.result" && it.detail.contains("captive_portal") })
                TunnelService.command(context,TunnelService.DISCONNECT)
                waitFor("Stop after diagnose") { stoppedCompletely() }
                assertEquals("1,1,0",diagnosisCount())
            }
        } finally {
            if(Repository.state.value.active) TunnelService.command(context,TunnelService.DISCONNECT)
            Repository.save(original)
        }
    }
    @Test fun protocolAlignmentAndLauncherBackgroundGuidance() {
        val original=Repository.config.value
        val preferences=BackgroundPreferences(context);val previousShown=preferences.manualShown()
        assertTrue(preferences.saveManualShown(false))
        val f=fixture();val p=Profile(name="UI fixture",reality=f.getJSONObject("reality").toString(),hysteria=f.getJSONObject("hysteria").toString())
        val config=Config(listOf(p),p.id)
        val review=BackgroundReview(BackgroundChecks.checks(BackgroundFacts(true,false,false,false,true,true,androidx.core.content.UnusedAppRestrictionsConstants.DISABLED,false,samsung=true)),androidx.core.content.UnusedAppRestrictionsConstants.DISABLED,null)
        Repository.instrumentedBackgroundReview=review
        Repository.save(config)
        try {
            val device=UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
            launchHome().use {
                assertFalse("Non-launcher entry must not show guidance",device.hasObject(By.text("Only detected issues are shown automatically.")))
                clickFresh(By.desc("Choose VPN protocol"))
                waitFor("Protocol options",10) { device.hasObject(By.text("VPN protocol")) }
                val header=device.findObject(By.text("VPN protocol")).visibleBounds
                val names=listOf("REALITY","Hysteria 2").map { name -> device.findObjects(By.text(name)).first { it.visibleBounds.top>header.bottom }.visibleBounds }
                val details=listOf("TLS over TCP · streams reconnect on handover","QUIC over UDP · requires working UDP").map { device.findObject(By.text(it)).visibleBounds }
                assertEquals(names[0].left,names[1].left);assertEquals(details[0].left,details[1].left);assertEquals(names[0].left,details[0].left)
                device.takeScreenshot(java.io.File(context.filesDir,"protocol-options.png"))
                device.pressBack()
                openSettingsDestination("Background reliability")
                waitFor("Explicit settings review",15) { device.hasObject(By.text("No detected issues.")) }
                assertFalse("Manual device rows stay collapsed",device.hasObject(By.text("Samsung sleeping apps")))
                clickFresh(By.text("Device checklist (4)"))
                waitFor("Numbered Samsung instructions",10) { device.hasObject(By.text("Samsung sleeping apps")) && device.hasObject(By.text("1.")) }
                device.takeScreenshot(java.io.File(context.filesDir,"background-guidance.png"))
                assertFalse("Manual hints need no confirmation",device.hasObject(By.text("I've set this")))
                waitFor("Viewing manual tips is remembered automatically",10) { BackgroundPreferences(context).manualShown() }
                assertEquals(config,Repository.config.value);assertFalse(Repository.state.value.active);assertNull(captureName())
            }
            fun launcher()=ActivityScenario.launch<MainActivity>(Intent(context,MainActivity::class.java).setAction(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
            fun awaitReview(activity: ActivityScenario<MainActivity>) {
                waitFor("Launcher checks completed",15) { var ready=false;activity.onActivity { ready=it.backgroundReviewReadyForTest() };ready }
                device.waitForIdle();refreshAccessibility()
            }
            launcher().use { activity ->
                awaitReview(activity)
                assertFalse("Configured + manual settings must not open a popup",device.hasObject(By.text("Only detected issues are shown automatically.")))
                openSettingsDestination("Background reliability")
                waitFor("Manual tips stay available only on request",10) { device.hasObject(By.text("Device checklist (4)")) }
            }
            assertTrue(preferences.saveManualShown(false))
            launcher().use { activity ->
                awaitReview(activity)
                waitFor("First Launcher shows one-time device tips",10) { device.hasObject(By.text("One-time device tips. You won't be asked to confirm them.")) && device.hasObject(By.text("Samsung sleeping apps")) }
                waitFor("One-time display saved without confirmation",10) { BackgroundPreferences(context).manualShown() }
                assertFalse(device.hasObject(By.text("I've set this")))
                device.takeScreenshot(java.io.File(context.filesDir,"background-once.png"))
            }
            launcher().use { activity ->
                awaitReview(activity)
                assertFalse("One-time manual tips never repeat on Launcher",device.hasObject(By.text("One-time device tips. You won't be asked to confirm them.")))
                assertFalse(device.hasObject(By.text("Only detected issues are shown automatically.")))
            }
            val issues=BackgroundChecks.checks(BackgroundFacts(true,false,true,false,true,true,androidx.core.content.UnusedAppRestrictionsConstants.DISABLED,false,samsung=true)).map { if(it.id=="notifications")it.copy(state=CheckState.Unknown)else it }
            Repository.instrumentedBackgroundReview=review.copy(checks=issues)
            launcher().use { activity ->
                awaitReview(activity)
                waitFor("Only detected Battery saver issue opens guidance",10) { device.hasObject(By.text("Only detected issues are shown automatically.")) && device.hasObject(By.text("Battery saver")) }
                assertTrue(device.hasObject(By.text("1.")));assertTrue(device.hasObject(By.text("2.")))
                assertFalse(device.hasObject(By.text("Battery optimization")))
                assertFalse(device.hasObject(By.text("Samsung sleeping apps")))
                assertFalse(device.hasObject(By.text("Could not check (1)")))
                device.takeScreenshot(java.io.File(context.filesDir,"background-issues.png"))
                Repository.instrumentedBackgroundReview=review
                clickFresh(By.text("Check again"))
                waitFor("Fixed settings dismiss automatic guidance",10) { refreshAccessibility();!device.hasObject(By.text("Only detected issues are shown automatically.")) }
            }
            launcher().use { activity ->
                awaitReview(activity)
                assertFalse("Fixed settings do not reopen guidance",device.hasObject(By.text("Only detected issues are shown automatically.")))
            }
            val actual=kotlinx.coroutines.runBlocking { BackgroundChecks.read(context) }
            for(target in SettingsTarget.entries) {
                val candidates=BackgroundChecks.intents(context,target,actual.unusedStatus)
                assertTrue("Every settings action has a supported fallback",candidates.any { it.resolveActivity(context.packageManager)!=null })
                assertTrue(candidates.none { it.action==android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS })
            }
            assertFalse(Repository.state.value.active);assertNull(captureName())
        } finally { Repository.instrumentedBackgroundReview=null;assertTrue(preferences.saveManualShown(previousShown));Repository.save(original) }
    }
    // Keep radio handover separate from experiments that require an unchanged
    // transport. The emulator can retire a cellular path well after Wi-Fi comes up.
    // The lifecycle test still requires physical loss, cellular and Wi-Fi recovery.
    private fun establishWifiBaseline(device: UiDevice) {
        check(!Repository.state.value.active && captureName() == null)
        val manager = requireNotNull(context.getSystemService(ConnectivityManager::class.java))
        val target = java.net.InetSocketAddress(java.net.InetAddress.getByAddress(byteArrayOf(10,0,2,2)),18445)
        fun awaitRadio(transport: Int, label: String) {
            var previous: android.net.Network? = null
            var since = 0L
            var cause = "no usable network"
            // Only the emulator's private test listener, before the measured
            // interval. OS capabilities can precede a usable NAT path.
            try {
                waitFor("Reachable $label fixture underlay", 40) {
                    val now = android.os.SystemClock.elapsedRealtime()
                    val link = manager.activeNetwork?.takeIf { n ->
                        manager.getNetworkCapabilities(n)?.let {
                            it.hasTransport(transport) &&
                                it.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
                                it.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)
                        } == true && manager.getLinkProperties(n)?.linkAddresses?.isNotEmpty() == true
                    }
                    if (link != previous) { previous = link; since = now }
                    if (link == null) return@waitFor false
                    try {
                        link.socketFactory.createSocket().use { it.connect(target, 1000) }
                        java.net.Socket(java.net.Proxy.NO_PROXY).use { it.connect(target, 1000) }
                        now - since >= 2000 && manager.activeNetwork == link
                    } catch (e: java.io.IOException) {
                        since = now
                        cause = e.javaClass.simpleName + " " + e.message
                        false
                    }
                }
            } catch (e: IllegalStateException) {
                error("Fixture precondition failed on $label network=$previous cause=$cause " + e.message)
            }
            println("Transport ready before measurement: $label network=$previous bound+default sockets")
        }
        // Retire the boot-time Wi-Fi association and recreate it via the
        // same physical handover as the live recovery test.
        device.executeShellCommand("svc wifi disable")
        device.executeShellCommand("svc data enable")
        awaitRadio(NetworkCapabilities.TRANSPORT_CELLULAR, "cellular")
        device.executeShellCommand("svc wifi enable")
        device.executeShellCommand("svc data disable")
        awaitRadio(NetworkCapabilities.TRANSPORT_WIFI, "wifi")
        println("Same-core baseline verified on Wi-Fi with cellular disabled")
    }
    @Test fun uniqueUidExclusionAndStricterHandover() {
        val original=Repository.config.value
        val f=fixture()
        val p=Profile(name="Isolated UID",hysteria=f.getJSONObject("hysteria").toString())
        val pkg="dev.personalvpn.probe.solo"
        val apps=Policy(Action.Tunnel,listOf(Rule(pkg,Action.Bypass,"App")))
        val safe=Config(listOf(p),p.id,apps=apps,sites=Policy(Action.Disabled),ipv6Dns=true)
        fun apply(c: Config) {
            val action=if(Repository.state.value.active) TunnelService.RECONNECT else TunnelService.CONNECT
            Repository.save(c)
            TunnelService.command(context,action)
            waitFor("Effective generation of Android capture",30) {
                val state=Repository.state.value
                state.status=="Connected" && state.appliedConfig==c.fingerprint()
            }
        }
        fun checkPath(label:String,viaTunnel:Boolean,expectedCapture:Boolean,success:Boolean) {
            val start=android.os.SystemClock.elapsedRealtime()
            val result=probe(direct=!viaTunnel,expectCapture=expectedCapture)
            assertEquals(label,success,result)
            if (label in setOf("baseline","policy_direct","os_excluded","tunnel")) {
                assertTrue(probe(direct=!viaTunnel,expectCapture=expectedCapture,sample=label))
            }
            println("Android path=$label captured=$expectedCapture elapsed_ms=" + (android.os.SystemClock.elapsedRealtime()-start))
        }
        try {
            establishWifiBaseline(UiDevice.getInstance(InstrumentationRegistry.getInstrumentation()))
            checkPath("baseline",false,false,true)
            apply(safe)
            checkPath("os_excluded",false,false,true)
            assertTrue(Repository.logs.value.any { it.code=="policy.bypass" && it.detail.contains("bypass_mode=os_excluded") })
            val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
            val beforeChange=captureName()
            try {
                val changed=device.executeShellCommand("pm disable-user --user current $pkg")
                check("disabled-user" in changed) { "Companion package not disabled" }
                waitFor("Removed stale Android UID exception",30) {
                    beforeChange!=captureName() && captureName()!=null &&
                        Repository.logs.value.any { it.code=="capture.uid_invalidated" } &&
                        Repository.state.value.status=="Connected"
                }
            } finally {
                device.executeShellCommand("pm enable --user current $pkg")
            }
            checkPath("uid_invalidated",false,true,true)
            val beforeReapply=captureName()
            apply(safe)
            waitFor("Re-evaluate verified package after explicit reconnect",30) {
                beforeReapply!=captureName() && captureName()!=null && Repository.state.value.status=="Connected"
            }
            checkPath("revalidated",false,false,true)
            val excluded=captureName()
            apply(safe.copy(sites=Policy(Action.Bypass,listOf(Rule("10.0.2.2",Action.Block,"IP")))))
            assertNotEquals(excluded,captureName())
            checkPath("block",false,true,false)
            assertTrue(Repository.logs.value.any { it.code=="policy.bypass" && it.detail.contains("bypass_mode=policy_direct previous=os_excluded") })
            val direct=safe.copy(sites=Policy(Action.Tunnel))
            val sibling="dev.personalvpn.probe"
            fun policy(a:Action)=direct.copy(apps=apps.copy(rules=listOf(Rule(sibling,a,"App"))+apps.rules))
            apply(policy(Action.Tunnel))
            checkPath("policy_direct",false,true,true)
            val captured=captureName()
            val stopped=Repository.logs.value.count { it.code=="core.stopped" }
            Repository.instrumentedSlowHealth=true
            try {
                TunnelService.command(context,TunnelService.RECONNECT)
                waitFor("Reconnect reached live health request",15) { slowRequests()>0 }
                checkPath("reconnecting",false,true,true)
                TunnelService.command(context,TunnelService.CANCEL)
                waitFor("Retain policy_direct on cancel",3) { Repository.state.value.status=="Paused" }
                checkPath("paused",false,true,true)
            } finally { Repository.instrumentedSlowHealth=false }
            TunnelService.command(context,TunnelService.RECONNECT)
            waitFor("Resume after retained pause",30) { Repository.state.value.status=="Connected" }
            checkPath("resumed",false,true,true)
            println("Retention events " + Repository.logs.value.takeLast(60).filter {
                it.code.startsWith("network.") || it.code.startsWith("core.") || it.code=="backend.retry"
            }.joinToString { it.code+" "+it.detail })
            assertEquals(captured,captureName())
            assertEquals(stopped,Repository.logs.value.count { it.code=="core.stopped" })
            apply(policy(Action.TunnelOnly))
            val applied=Repository.state.value.appliedConfig
            checkPath("strengthened",false,true,true)
            assertTrue("TunnelOnly sibling must reach the tunnel endpoint",probe())
            assertFalse("TunnelOnly sibling cannot reach the direct-only address",probe(direct=true))
            assertEquals(captured,captureName())
            assertEquals(stopped,Repository.logs.value.count { it.code=="core.stopped" })
            assertTrue(Repository.logs.value.count { it.code=="core.reused" }>=3)
            Repository.instrumentedRejectHandover=true
            try {
                Repository.save(safe)
                TunnelService.command(context,TunnelService.RECONNECT)
                waitFor("Reject failed exclusion replacement",15) { Repository.state.value.status=="ActionRequired" }
                assertEquals(captured,captureName())
                assertEquals(applied,Repository.state.value.appliedConfig)
                checkPath("failed_establish",false,true,false)
            } finally { Repository.instrumentedRejectHandover=false }
            apply(safe.copy(apps=Policy(Action.Tunnel,listOf(Rule(pkg,Action.TunnelOnly,"App")))))
            checkPath("tunnel",true,true,true)
        } finally {
            TunnelService.command(context,TunnelService.DISCONNECT)
            UiDevice.getInstance(InstrumentationRegistry.getInstrumentation()).executeShellCommand("svc data enable")
            waitFor("Release isolated UID test",20) { stoppedCompletely() }
            Repository.save(original)
        }
    }
    @Test fun cancelPendingConnectionAndTaskRemovalReleaseCapture() {
        assertNull(VpnService.prepare(context))
        val original=Repository.config.value
        val f=fixture();val profile=Profile(name="Cancellation fixture",reality=f.getJSONObject("reality").toString(),hysteria=f.getJSONObject("hysteria").toString())
        try {
            for(protocol in listOf("Hysteria 2","REALITY")) {
                val config=Config(listOf(profile),profile.id,protocol=protocol,
                    apps=Policy(Action.Tunnel,listOf(Rule("dev.personalvpn.probe",Action.TunnelOnly,"App"))))
                for(phase in listOf("Preparing","Connecting","Verifying","Reconnecting")) {
                    Repository.save(config)
                    Repository.instrumentedCancelPhase=phase
                    Repository.instrumentedHealthFailure=if(phase=="Reconnecting") 2 else 0
                    val expectedStatus=if(phase=="Preparing") "Connecting" else phase
                    val readyBefore=Repository.logs.value.count { it.code=="fixture.capture_ready" }
                    Repository.instrumentedConnectHold=phase=="Connecting";Repository.instrumentedSlowHealth=phase=="Verifying"
                    launchHome().use {
                        clickFresh(By.text("Connect"))
                        waitFor("Reach cancellable $protocol $phase",45) {
                            Repository.state.value.status==expectedStatus && Repository.state.value.active &&
                                (phase!="Preparing" || Repository.logs.value.count { it.code=="fixture.capture_ready" }>readyBefore)
                        }
                        if(phase=="Verifying")waitFor("Actual HTTPS request is stalled",15) { slowRequests()>0 }
                        // Dirty settings must never turn a pending Cancel into
                        // Apply & reconnect, including before appliedConfig exists.
                        Repository.save(config.copy(ipv6Dns=true))
                        refreshAccessibility()
                        val device=UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
                        waitFor("Cancel stays enabled",10) { refreshAccessibility();device.findObject(By.text("Cancel"))?.isEnabled==true }
                        if(protocol=="Hysteria 2" && phase=="Verifying")device.takeScreenshot(java.io.File(context.filesDir,"home-pending.png"))
                        waitFor("TUN held before cancel",3) { captureName()!=null }
                        val held=captureName()
                        val started=android.os.SystemClock.elapsedRealtime()
                        clickFresh(By.text("Cancel"))
                        waitFor("Pause acknowledged under protection",3) { Repository.state.value.status=="Paused" }
                        val elapsed=android.os.SystemClock.elapsedRealtime()-started
                        assertTrue("Cancel exceeded its deadline",elapsed<PeregrineSpec.CANCEL_LIMIT_MS)
                        waitFor("Cancelled UI reaches Paused",3) { refreshAccessibility();device.hasObject(By.text("Paused")) }
                        assertTrue(device.takeScreenshot(java.io.File(context.filesDir,"click-"+protocol.replace(" ","")+"-"+phase+".png")))
                        assertEquals(held,captureName())
                        assertTrue(Repository.state.value.active)
                        if(phase=="Verifying")waitFor("Cancelled native request left the server",5) { slowRequests()==0 }
                        assertFalse("Paused traffic left via an external path",probe(direct=true))
                        assertEquals("Paused",Repository.state.value.status)
                        clickFresh(By.text("Disconnect"))
                        waitFor("Disconnect releases core/TUN/notification/service",5) { stoppedCompletely() }
                        assertTrue("Ordinary app HTTPS works after Disconnect",probe(direct=true))
                        println("Cancellation verified $protocol $phase under retained protection, explicit release verified input_to_paused_ms=$elapsed")

                    }
                    Repository.instrumentedCancelPhase=""
                    Repository.instrumentedHealthFailure=0
                    Repository.instrumentedConnectHold=false;Repository.instrumentedSlowHealth=false
                }
                for(phase in listOf("Connecting","Verifying","Connected")) {
                    Repository.save(config)
                    Repository.instrumentedConnectHold=phase=="Connecting";Repository.instrumentedSlowHealth=phase=="Verifying"
                    launchHome().use { activity ->
                        clickFresh(By.text("Connect"))
                        waitFor("Task removal fixture $phase",30) { Repository.state.value.status==phase }
                        if(phase=="Verifying")waitFor("Stalled request before removing task",15) { slowRequests()>0 }
                        if(phase=="Connected") {
                            val before=captureName()
                            UiDevice.getInstance(InstrumentationRegistry.getInstrumentation()).pressHome()
                            assertTrue("Home must retain a usable VPN for other apps",probe())
                            assertEquals(before,captureName())
                        }
                        // Exercise framework task removal, not a direct call to
                        // onTaskRemoved. The physical swipe is OEM acceptance.
                        activity.onActivity { it.finishAndRemoveTask() }
                        waitFor("Removing task stops $protocol $phase",5) { stoppedCompletely() }
                        if(phase=="Verifying")waitFor("Task removal cancelled native HTTPS",5) { slowRequests()==0 }
                        assertTrue("Physical HTTPS after task removal",probe(direct=true))
                        println("Task removal verified: $protocol $phase; foreground service/capture/notification gone")
                    }
                    Repository.instrumentedConnectHold=false;Repository.instrumentedSlowHealth=false
                }
                Repository.save(config)
                launchHome().use {
                    TunnelService.command(context,TunnelService.CONNECT)
                    TunnelService.command(context,TunnelService.DISCONNECT)
                    TunnelService.command(context,TunnelService.CONNECT)
                    waitFor("Latest command wins rapid Connect/Cancel/Connect",45) { Repository.state.value.status=="Connected" }
                    assertTrue(probe())
                    TunnelService.command(context,TunnelService.DISCONNECT)
                    waitFor("Rapid sequence cleanup",5) { stoppedCompletely() }
                }
            }
        } finally {
            Repository.instrumentedConnectHold=false;Repository.instrumentedSlowHealth=false
            if(Repository.state.value.active) {
                TunnelService.command(context,TunnelService.DISCONNECT)
                waitFor("Cancellation test cleanup",15) { stoppedCompletely() }
            }
            Repository.save(original)
        }
    }
    @Test fun bulkInstalledAppSelectionAndExceptionEditing() {
        val original = Repository.config.value
        val ids = listOf("dev.personalvpn.probe", "dev.personalvpn.client.test")
        val expected=(ids+"dev.personalvpn.probe.alias").toSet()
        fun savedAll(action:Action):Boolean {
            val rules=Repository.config.value.apps.rules
            return rules.size==expected.size && rules.map { it.target }.toSet()==expected &&
                rules.all { it.action==action }
        }
        Repository.save(original.copy(apps = Policy(Action.Tunnel)))
        try {
            launchHome().use { activity ->
                val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
                openSettingsDestination("App Tunnel")
                waitFor("Installed apps open directly") { device.hasObject(By.desc("Refresh installed apps")) && device.hasObject(By.clazz("android.widget.EditText")) }
                assertFalse("Recent process picker is Windows only",device.hasObject(By.text("Open apps")))
                assertFalse("Redundant Android picker",device.hasObject(By.text("+ Choose apps")))
                val filters=By.desc("Filter exceptions by action")
                assertFalse("Filters before first exception",device.hasObject(filters))
                fun filterApps(text: String) {
                    searchApps(text)
                    // ACTION_SET_TEXT can leave the IME covering the lazy app
                    // list. Dismiss it like a user before selecting result rows;
                    // keep every selection/action/persistence assertion below.
                    activity.onActivity { it.window.insetsController?.hide(android.view.WindowInsets.Type.ime()) }
                    device.waitForIdle()
                    waitFor("App search committed: $text",10) {
                        refreshAccessibility()
                        try { device.findObject(By.clazz("android.widget.EditText"))?.text==text }
                        catch(_:androidx.test.uiautomator.StaleObjectException) { false }
                    }
                }
                filterApps("dev.personalvpn")
                fun selectBoth() {
                    ids.forEachIndexed { index, id ->
                        filterApps(id)
                        clickFresh(By.desc("Select app $id"))
                        waitFor("App selection applied: $id",10) {
                            refreshAccessibility()
                            device.hasObject(By.text("${index + 1} selected"))
                        }
                    }
                    filterApps("dev.personalvpn")
                }
                assertNull("No action bar before selection",device.findObject(By.text("Choose action")))
                selectBoth()
                clickFresh(By.text("Choose action"))
                clickFresh(By.text("Block"))
                clickFresh(By.text("Apply to 2 apps"))
                waitFor("Bulk App Block saved", 10) { savedAll(Action.Block) }
                waitFor("Show filters after adding exceptions") { refreshAccessibility(); device.hasObject(filters) }
                device.takeScreenshot(java.io.File(context.filesDir, "app-tunnel.png"))
                selectBoth()
                clickFresh(By.text("Choose action"))
                clickFresh(By.text("Bypass"))
                clickFresh(By.text("Apply to 2 apps"))
                waitFor("Bulk App Bypass replaces rules", 10) { savedAll(Action.Bypass) }
                selectBoth()
                clickFresh(By.text("Choose action"))
                clickFresh(By.text("Use default"))
                waitFor("Bulk exceptions removed", 10) { Repository.config.value.apps.rules.isEmpty() }
                waitFor("Hide filters after last removal") { refreshAccessibility(); !device.hasObject(filters) }
                assertEquals(Action.Tunnel, Repository.config.value.apps.mode)
                val missing="dev.personalvpn.removed"
                val stale=Policy(Action.Tunnel,listOf(Rule(missing,Action.Bypass,"App")))
                Repository.save(original.copy(apps=stale))
                val review=By.desc("Review app issues")
                waitFor("Missing package can be reviewed") { refreshAccessibility();device.hasObject(review) }
                clickFresh(review)
                waitFor("Only the unavailable rule is shown") { refreshAccessibility();device.hasObject(By.text("App unavailable")) && !device.hasObject(By.desc("Select app dev.personalvpn.probe")) }
                assertEquals(stale,Repository.config.value.apps)
                clickFresh(By.desc("App details $missing"))
                clickFresh(By.text("Review rule"))
                waitFor("Remove-only action sheet") { refreshAccessibility();device.hasObject(By.text("Use default")) }
                assertFalse("Missing package cannot be applied",device.hasObject(By.text("Apply to 1 apps")))
                clickFresh(By.text("Use default"))
                waitFor("Resolved the unavailable rule") { refreshAccessibility();Repository.config.value.apps.rules.isEmpty() && !device.hasObject(review) }
                println("Android direct installed picker, batch edits and missing rule review passed")
            }
        } finally { Repository.save(original) }
    }
    @Test fun nativeCaptureProtocolsPoliciesAndLifecycle() {
        assertNull("The isolated emulator must have VPN permission before instrumentation.", VpnService.prepare(context))
        val fixture = fixture()
        val profile = Profile(name = "CI fixture", reality = fixture.getJSONObject("reality").toString(), hysteria = fixture.getJSONObject("hysteria").toString())
        var config = Config(listOf(profile), profile.id)
        val probeUid=context.packageManager.getApplicationInfo("dev.personalvpn.probe",0).uid
        assertEquals("The real companion apps must share an Android UID",probeUid,context.packageManager.getApplicationInfo("dev.personalvpn.probe.alias",0).uid)
        assertTrue(context.packageManager.getPackagesForUid(probeUid)!!.toSet().containsAll(listOf("dev.personalvpn.probe","dev.personalvpn.probe.alias")))
        var firstName: String? = null
        val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        try {
            establishWifiBaseline(device)
            for (protocol in listOf("Hysteria 2", "REALITY")) {
                // Reproduce the reported policy: Tunnel by default, an unrelated
                // App Bypass, and only two IP Bypass exceptions. A genuine shared
                // UID must use the tunnel instead of becoming __unresolved__.
                config = config.copy(protocol = protocol,
                    apps = Policy(Action.Tunnel,listOf(Rule("dev.personalvpn.client.test",Action.Bypass,"App"))),
                    sites = Policy(Action.Tunnel,listOf(Rule("2.2.2.2,10.184.6.32",Action.Bypass,"IP"))))
                Personalvpn.check(EngineConfig.compile(config, "10.0.2.2", true))
                Repository.save(config)
                val coldStart = protocol == "Hysteria 2"
                val healthEvents = Repository.logs.value.size
                val previousEvent=Repository.logs.value.lastOrNull()?.sequence ?: 0L
                Repository.instrumentedCaptureDelay=true
                if (coldStart) Repository.instrumentedHealthFailure = 2
                TunnelService.command(context, if (Repository.state.value.active) TunnelService.RECONNECT else TunnelService.CONNECT)
                if (coldStart) {
                    waitFor("Initial HTTPS failure degrades the session") { Repository.state.value.status == "Degraded" }
                    Repository.instrumentedHealthFailure = 0
                }
                try {
                    waitFor("Authenticated and captured HTTPS: $protocol") {
                        Repository.state.value.status == "Connected" && Repository.state.value.detail == protocol &&
                            Repository.logs.value.any { it.sequence>previousEvent && it.code=="health.verified" }
                    }
                    val capture=Repository.logs.value.last { it.sequence>previousEvent && it.code=="health.trace" &&
                        "probe_scope=capture " in it.detail }
                    val elapsed=stageTimes(capture.detail)["tls"] ?: error("Missing captured TLS stage")
                    assertTrue("The controlled delayed handshake must finish over TUN: "+capture.safe().detail,
                        elapsed > PeregrineSpec.PROBE_STAGE_TIMEOUT_MS && elapsed < PeregrineSpec.HEALTH_TIMEOUT_MS &&
                        "http_status=200" in capture.detail && "failed_stage=none" in capture.detail)
                    println("Captured TLS after 5s verified: $protocol "+capture.safe().detail)
                } finally { Repository.instrumentedCaptureDelay=false }
                if (coldStart) {
                    val events = Repository.logs.value.drop(healthEvents)
                    val degraded = events.indexOfFirst { it.code == "state.degraded" }
                    assertTrue("Initial failure should record the failing phase",
                        events.any { it.code == "health.target_failed" &&
                            it.detail.contains("target=primary") && it.detail.contains("phase=outbound") &&
                            Regex("elapsed=[0-9]+ms").containsMatchIn(it.detail) })
                    assertTrue("A retained core should stay Degraded until verified",
                        degraded >= 0 && events.drop(degraded + 1).none { it.code == "state.verifying" || it.code == "core.stopped" })
                    assertTrue("Recovery on the same core needs its own event",
                        events.drop(degraded + 1).any { it.code == "health.recovered" && it.detail.contains("core retained") })
                    println("Recovery verified: initial health outage stayed Degraded until verified without core restart")
                }
                assertNotEquals("—", Repository.state.value.exitIp)
                val name = captureName(); assertNotNull(name)
                if (firstName == null) firstName = name else assertEquals("Transport changes must retain TUN", firstName, name)
                assertTrue("External application HTTPS capture", probe())
                assertTrue("Real shared UID must be recognized",Repository.logs.value.any { it.code=="policy.shared_uid" })
                println("Policy verified: $protocol shared UID uses default Tunnel with unrelated App/Site Bypass")
                // Make only the first real HTTPS target fail. Fallback must
                // preserve the same core and independently prove OS capture.
                val stopped = Repository.logs.value.count { it.code == "core.stopped" }
                val fallbacks = Repository.logs.value.count { it.code == "health.fallback_verified" }
                Repository.instrumentedHealthFailure = 1
                waitFor("Fallback health target", 40) { Repository.logs.value.count { it.code == "health.fallback_verified" } > fallbacks && Repository.state.value.status == "Connected" }
                assertEquals("An endpoint outage must not restart the core", stopped, Repository.logs.value.count { it.code == "core.stopped" })
                println("Recovery verified: $protocol primary-target outage retained the core")
                Repository.instrumentedHealthFailure = 0
                if (protocol == "Hysteria 2") {
                    val outageStart = Repository.logs.value.last().sequence
                    Repository.instrumentedHealthFailure = 2
                    waitFor("P5 observer interrupted",40) { Repository.state.value.status=="Degraded" }
                    val marker=Repository.logs.value.last().sequence
                    assertTrue("P5 external app can use the retained tunnel",probe())
                    waitFor("P5 user traffic restores the same session",10) {
                        Repository.state.value.status=="Connected" &&
                            Repository.logs.value.any { it.sequence>marker && it.code=="health.passive" }
                    }
                    assertEquals(stopped,Repository.logs.value.count { it.code=="core.stopped" })
                    assertEquals(firstName,captureName())
                    println("P5 protected RX resumed after failed monitors on the same TUN")
                    waitFor("Repeated failure enters degraded before restarting", 40) { Repository.state.value.status == "Degraded" }
                    println("Recovery sequence "+Repository.logs.value.takeLast(36).filter {
                        it.code.startsWith("network.") || it.code.startsWith("core.") || it.code.startsWith("health.") || it.code=="backend.retry"
                    }.joinToString { it.code+" "+it.detail })
                    assertEquals("First complete health failure retains core", stopped, Repository.logs.value.count { it.code == "core.stopped" })
                    // First live stream, an optional sign-in check and a bounded
                    // paused-policy recheck must precede full transport replacement.
                    // Polling every 300 ms can leave the fixture returning 503
                    // to the replacement core. End the outage on the actual stop
                    // event, before the service can start the next verification.
                    runBlocking(Dispatchers.Unconfined) {
                        withTimeout(3L * PeregrineSpec.RECOVERY_INTERVAL_MS + 10_000L) {
                            Repository.logs.first { events ->
                                events.count { it.code == "core.stopped" } > stopped
                            }
                            Repository.instrumentedHealthFailure = 0
                        }
                    }
                    assertTrue("P5 bounded fresh stream first",Repository.logs.value.any {
                        it.sequence>marker && it.code=="recovery.fresh_stream"
                    })
                    waitFor("Automatic recovery without a user command") { Repository.state.value.status == "Connected" }
                    val events = Repository.logs.value.filter { it.sequence > outageStart }
                    val outage = events.map { it.code }
                    println("Recovery order " + events.filter {
                        it.code.startsWith("core.") || it.code.startsWith("recovery.") ||
                            it.code=="health.verified" || it.code=="capture.released"
                    }.joinToString { event ->
                        val mode = if (event.code == "recovery.direct_retained") event.detail.substringAfter("policy=") else ""
                        "${event.sequence} ${event.code} $mode"
                    })
                    assertTrue("Both live and paused Bypass were retained before restarting",
                        events.takeWhile { it.code != "recovery.transport_restart" }
                            .filter { it.code == "recovery.direct_retained" }
                            .map { it.detail.substringAfter("policy=") }.distinct() == listOf("live", "paused"))
                    val retained = outage.indexOf("recovery.direct_retained")
                    val paused = outage.lastIndexOf("recovery.direct_retained")
                    assertTrue("Bypass stays available on both the first live retry and subsequent paused backoff",
                        retained >= 0 && paused > retained)
                    val restart = outage.indexOf("recovery.transport_restart")
                    val closed = outage.indexOf("core.stopped")
                    assertTrue("Retry in place first, then replace a persistently failing transport",
                        retained >= 0 && restart > paused && closed > restart && outage.indexOf("core.started") > closed)
                    assertFalse("Transport recovery must retain TUN", "capture.released" in outage)
                    assertEquals(firstName, captureName())
                    println("Recovery verified: consecutive health failures recovered without a user command")
                }
                // Actual emulator connectivity loss/restoration, no user
                // Reconnect command, with the capture descriptor retained.
                device.executeShellCommand("svc wifi disable")
                device.executeShellCommand("svc data disable")
                waitFor("Physical network loss", 25) { Repository.state.value.status == "Waiting for network" }
                assertEquals("Capture must remain during upstream loss", firstName, captureName())
                println("F1 both radios down, WaitingForNetwork, TUN retained")
                val cellularStarted = android.os.SystemClock.elapsedRealtime()
                device.executeShellCommand("svc data enable")
                waitFor("Automatic recovery after physical network restoration") { verifiedGeneration("cellular") != null && Repository.state.value.detail == protocol }
                assertEquals("Network recovery must reuse capture", firstName, captureName())
                verifyRecoveryTraffic(protocol, "cellular", cellularStarted)
                println("Recovery verified: $protocol network loss to cellular restored separate-UID HTTPS and retained TUN")
                val transitions = Repository.logs.value.count { it.code == "network.changed" }
                val wifiStarted = android.os.SystemClock.elapsedRealtime()
                device.executeShellCommand("svc wifi enable")
                device.executeShellCommand("svc data disable")
                waitFor("Automatic recovery back to Wi-Fi") { Repository.logs.value.count { it.code == "network.changed" } > transitions && verifiedGeneration("wifi") != null }
                assertEquals(firstName, captureName())
                verifyRecoveryTraffic(protocol, "wifi", wifiStarted)
                println("Recovery verified: $protocol return to Wi-Fi retained TUN")
                waitFor("Live tunnel counters", 10) { Repository.state.value.uploaded > 0 && Repository.state.value.downloaded > 0 }
                if (protocol == "Hysteria 2") {
                    UiDevice.getInstance(InstrumentationRegistry.getInstrumentation()).executeShellCommand("am start -W -n dev.personalvpn.client/.MainActivity -a dev.personalvpn.DISCONNECT")
                    Thread.sleep(500)
                    assertTrue("Untrusted exported Activity command must not disconnect VPN", Repository.state.value.active)
                }
            }
            // A different UID is necessary: the VPN application's own control
            // traffic is deliberately reserved and cannot test application Block.
            config = config.copy(protocol = "Hysteria 2", apps = Policy(Action.Tunnel, listOf(Rule("dev.personalvpn.probe", Action.Block, "App"))))
            Repository.save(config); TunnelService.command(context, TunnelService.RECONNECT)
            waitFor("Apply app Block") { Repository.state.value.status == "Connected" && Repository.state.value.appliedConfig == config.fingerprint() }
            assertFalse("App Block must not be an OS Bypass exclusion", probe())
            config = config.copy(apps = Policy(Action.Block, listOf(Rule("dev.personalvpn.probe", Action.Tunnel, "App"))), sites = Policy(Action.Block, listOf(Rule("unrelated.example,fixture.local", Action.Bypass, "Domain", "Fixture group"),Rule("10.0.2.2",Action.Block,"IP"))))
            Repository.save(config); TunnelService.command(context, TunnelService.RECONNECT)
            waitFor("Apply App-over-Site policy") { Repository.state.value.status == "Connected" && Repository.state.value.appliedConfig == config.fingerprint() }
            assertTrue("Explicit App Tunnel wins over ordinary site exceptions", probe())
            assertFalse("Hard Site Block must defeat an App Tunnel exception",probe(direct=true))
            config = config.copy(apps = Policy(Action.Block, listOf(Rule("dev.personalvpn.probe", Action.Bypass, "App"))))
            Repository.save(config); TunnelService.command(context, TunnelService.RECONNECT)
            waitFor("Apply App Bypass") { Repository.state.value.status == "Connected" && Repository.state.value.appliedConfig == config.fingerprint() }
            assertTrue("Explicit App Bypass must use a working protected Direct socket", probe())
            assertFalse("Hard Site Block must defeat an App Bypass exception",probe(direct=true))
            assertTrue(Repository.logs.value.any { it.code=="policy.bypass" && it.detail.contains("bypass_mode=policy_direct") })
            for (reverse in listOf(false,true)) {
                val exceptions=listOf(Rule("dev.personalvpn.probe",Action.Bypass,"App"),Rule("dev.personalvpn.probe.alias",Action.Block,"App"))
                config=config.copy(apps=Policy(Action.Tunnel,if(reverse)exceptions.reversed() else exceptions))
                Repository.save(config);TunnelService.command(context,TunnelService.RECONNECT)
                waitFor("Apply shared-UID conflict") { Repository.state.value.status=="Connected" && Repository.state.value.appliedConfig==config.fingerprint() }
                assertFalse("A Block exception on a shared UID beats Bypass regardless of edit order",probe())
            }
            config=config.copy(apps=Policy(Action.Block,listOf(Rule("dev.personalvpn.probe.alias",Action.Tunnel,"App"))))
            Repository.save(config);TunnelService.command(context,TunnelService.RECONNECT)
            waitFor("Apply shared package exception") { Repository.state.value.status=="Connected" && Repository.state.value.appliedConfig==config.fingerprint() }
            assertTrue("Exception on the other package of the same UID must match",probe())
            println("Policy verified: real shared UID retains App priority and Block wins in either edit order")
            assertEquals(firstName, captureName())
        } finally {
            device.executeShellCommand("svc data enable"); device.executeShellCommand("svc wifi enable")
            // Bring the app foreground before sending our widget capability:
            // a test process in background has no user-tap BAL privilege.
            UiDevice.getInstance(InstrumentationRegistry.getInstrumentation()).executeShellCommand("am start -W -n dev.personalvpn.client/.MainActivity")
            Surfaces.activity(context, TunnelService.DISCONNECT, 99).send()
            waitFor("Disconnect capture cleanup", 40) { !Repository.state.value.active && captureName() == null }
            assertEquals("—", Repository.state.value.exitIp)
            assertEquals(0L, Repository.state.value.uploadRate)
            assertEquals(0L, Repository.state.value.downloadRate)
        }
    }
    @Test fun recoveryLiveMatrix() {
        val old=Repository.config.value
        val hy=fixture().getJSONObject("hysteria")
        val p=Profile(name="Recovery fixture",hysteria=hy.toString())
        val config=Config(listOf(p),p.id)
        fun start(profile:Config=config) {
            Repository.clearLogs()
            Repository.save(profile)
            TunnelService.command(context,TunnelService.CONNECT)
        }
        fun stop() {
            TunnelService.command(context,TunnelService.DISCONNECT)
            waitFor("Matrix teardown",20) { stoppedCompletely() }
            Repository.instrumentedUnderlay=null
            Repository.instrumentedHealthFailure=0
        }
        val radio=UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        try {
            // An alternative radio can cause an immediate handover instead of
            // a timer wake. F4 measures the single, unchanged Wi-Fi case.
            establishWifiBaseline(radio)
            // Feed the production monitor OS observations in isolation. A
            // second test also removes both real emulator radios for F1.
            for((signal,expected) in listOf(Underlay.Offline to "WaitingForInternet", Underlay.Portal to "CaptivePortal")) {
                Repository.instrumentedUnderlay=signal
                Repository.instrumentedHealthFailure=2
                start()
                waitFor("F2/F3 "+expected,25) { Repository.state.value.status==expected }
                assertTrue(Repository.logs.value.none { it.code=="state.degraded" || it.code=="backend.retry" })
                assertNotNull(captureName())
                println("F2/F3 emulator "+expected+" with no degradation or retry")
                stop()
            }
            // Send a real Hysteria handshake to the fixture with a bad pin.
            val rejected=p.copy(hysteria=JSONObject(p.hysteria!!).put("pin","ab".repeat(32)).toString())
            start(config.copy(profiles=listOf(rejected)))
            waitFor("F5 pin rejection",25) { Repository.state.value.status=="ActionRequired" }
            assertTrue(Repository.logs.value.any { it.code=="backend.action_required" && it.detail.contains("certificate_pin") })
            assertTrue(Repository.logs.value.none { it.code=="backend.retry" })
            println("F5 real pin rejection with capture retained and no retry")
            stop()
            start()
            waitFor("F6 initial session",30) { Repository.state.value.status=="Connected" }
            val initial=captureName()
            assertNotNull(initial)
            val last=Repository.logs.value.last().sequence
            Repository.instrumentedHealthFailure=2
            val begin=android.os.SystemClock.elapsedRealtime()
            while(android.os.SystemClock.elapsedRealtime()-begin < PeregrineSpec.PASSIVE_VETO_WINDOW_MS+3500L) {
                assertTrue("F6 companion UID still receives actual traffic",probe())
                Thread.sleep(1600)
                assertEquals("Connected",Repository.state.value.status)
            }
            assertTrue("No active probes in the veto window",Repository.logs.value.none {
                it.sequence>last && it.code in setOf("health.trace","health.target_failed","core.stopped")
            })
            println("F6 authenticated RX suppressed unhealthy echo checks")
            waitFor("F4 after RX stopped",50) { Repository.state.value.status=="Degraded" }
            waitFor("F4 beyond the former five-retry cutoff",190) {
                Repository.logs.value.any { it.sequence>last && it.code=="recovery.attempt" && it.detail.startsWith("attempt=6 ") }
            }
            val history=Repository.logs.value.filter { it.sequence>last }
            assertEquals(1,history.count { it.code=="health.degraded" })
            val attempts=history.filter { it.code=="recovery.attempt" }
            assertEquals((1..6).toList(),attempts.map { it.detail.substringAfter("attempt=").substringBefore(" ").toInt() })
            val wakes=history.filter { it.code=="recovery.wake" }
            assertFalse(history.any { it.code=="network.changed" })
            assertEquals(wakes.toString(),5,wakes.count { it.detail.contains("trigger=timer") })
            assertFalse(history.any { it.code=="state.paused" })
            assertEquals(initial,captureName())
            waitFor("F4 timed retry scheduled",5) { Repository.state.value.status=="Reconnecting" }
            val checkpoint=Repository.logs.value.last().sequence
            Thread.sleep(3500)
            assertEquals("Reconnecting",Repository.state.value.status)
            assertFalse(Repository.logs.value.any { it.sequence>checkpoint && it.code in setOf("backend.retry","health.trace","core.started") })
            Repository.instrumentedHealthFailure=0
            waitFor("F4 restored without a network change",40) { Repository.state.value.status=="Connected" }
            assertEquals(initial,captureName())
            assertTrue(probe())
            println("F4 same network recovered after six 30-second slots with same capture")
            stop()
        } finally {
            Repository.instrumentedUnderlay=null
            Repository.instrumentedHealthFailure=0
            if(Repository.state.value.active) stop()
            radio.executeShellCommand("svc data enable")
            Repository.save(old)
        }
    }

    @Test fun encryptedStorageAndNativePinConfiguration() {
        val store = SecureStore(context)
        val original = Repository.config.value
        val profile = Profile(hysteria = """{"server":"192.0.2.1","port":443,"auth":"fixture-secret","sni":"fixture.local","pin":"${"ab".repeat(32)}"}""")
        val config = Config(listOf(profile), profile.id,sites=Policy(Action.Tunnel,listOf(Rule("2.2.2.*,10.46.136.6,2.2.2.2",Action.Bypass,"IP","Private lab"),Rule("www.google.com,www.youtube.com",Action.Block,"Domain","Web services"))))
        try {
            store.save(config); assertEquals(config, store.load())
            val bytes = java.io.File(context.noBackupFilesDir, "profiles.enc").readBytes()
            assertFalse(String(bytes, Charsets.ISO_8859_1).contains("fixture-secret"))
            Personalvpn.check(EngineConfig.compile(config, "192.0.2.1"))
        } finally { store.save(original) }
    }
    @Test fun groupedSitesCanBeAddedEditedAndDeletedWithoutLosingMembers() {
        val original=Repository.config.value
        Repository.save(original.copy(sites=Policy(Action.Tunnel)))
        try { launchHome().use { activity ->
            val device=UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
            openSettingsDestination("Site Tunnel")
            assertFalse("Site filters before first group",device.hasObject(By.desc("Filter exceptions by action")))
            clickFresh(By.text("Add site group"))
            fun hideKeyboard() { activity.onActivity { it.window.insetsController?.hide(android.view.WindowInsets.Type.ime()) };device.waitForIdle() }
            fun field(index: Int,value: String) {
                waitFor("Edit site field",20) { try { device.findObjects(By.clazz("android.widget.EditText")).getOrNull(index)?.let { node->node.text=value;true }?:false } catch(_:androidx.test.uiautomator.StaleObjectException) { false } }
                device.waitForIdle()
            }
            field(0,"Private lab");clickFresh(By.text("IP"));field(1,"2.2.2.*,10.46.136.6,2.2.2.2")
            hideKeyboard();clickFresh(By.text("Bypass"));clickFresh(By.text("Save group"))
            waitFor("Save multiple IPs") { Repository.config.value.sites.rules.singleOrNull()?.name=="Private lab" }
            assertEquals(3,SiteTargets.parse("IP",Repository.config.value.sites.rules.single().target).size)
            clickFresh(By.desc("Edit Private lab"));field(0,"Local machines");hideKeyboard();clickFresh(By.text("Save group"))
            waitFor("Rename preserves members") { Repository.config.value.sites.rules.singleOrNull()?.name=="Local machines" }
            clickFresh(By.text("Add site group"));field(1,"www.google.com,www.youtube.com");hideKeyboard();clickFresh(By.text("Save group"))
            waitFor("Save multiple domains") { Repository.config.value.sites.rules.size==2 }
            assertEquals(2,SiteTargets.parse("Domain",Repository.config.value.sites.rules.last().target).size)
            waitFor("Site filters after save") { refreshAccessibility();device.hasObject(By.desc("Filter exceptions by action")) }
            device.takeScreenshot(java.io.File(context.filesDir,"site-tunnel.png"))
            clickFresh(By.desc("Delete Local machines"))
            waitFor("Delete only selected group") { Repository.config.value.sites.rules.size==1 }
            assertEquals("www.google.com, www.youtube.com",Repository.config.value.sites.rules.single().displayName)
        } } finally { Repository.save(original) }
    }
    @Test fun backendLogsOpenAtLatestAndSupportHistoryAndClear() {
        val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        Repository.clearLogs()
        repeat(100) { Repository.log("INFO", "backend.retry", "Fixture retry ${it + 1}") }
        try {
            launchHome().use {
                openSettingsDestination("Inspector")
                waitFor("Newest logs on page entry", 15) {
                    refreshAccessibility()
                    device.hasObject(By.text("Fixture retry 100"))
                }
                val latest = device.findObject(By.text("Fixture retry 100")).visibleBounds
                val previous = device.findObject(By.text("Fixture retry 99")).visibleBounds
                assertTrue("Newer logs belong at the bottom", latest.centerY() > previous.centerY())
                assertFalse("Old entries must be offscreen on entry", device.hasObject(By.text("Fixture retry 1")))
                repeat(25) { Repository.log("INFO", "backend.retry", "Fixture retry ${it + 101}") }
                device.waitForIdle()
                refreshAccessibility()
                assertEquals("Live updates moved the log reader", latest.top, device.findObject(By.text("Fixture retry 100")).visibleBounds.top)
                assertFalse("Live updates followed the tail", device.hasObject(By.text("Fixture retry 125")))
                val x = device.displayWidth / 2
                assertTrue(device.swipe(x, device.displayHeight / 3, x, device.displayHeight * 4 / 5, 18))
                waitFor("Scrollable log history", 15) {
                    refreshAccessibility()
                    !device.hasObject(By.text("Fixture retry 100"))
                }
                clickFresh(By.desc("Back"))
                openSettingsDestination("Inspector")
                waitFor("Newest logs on reopening", 15) {
                    refreshAccessibility()
                    device.hasObject(By.text("Fixture retry 125"))
                }
                clickFresh(By.text("Clear"))
                waitFor("Cleared log view", 15) {
                    refreshAccessibility()
                    !device.hasObject(By.text("Fixture retry 125")) && Repository.logs.value.none { e -> e.detail.startsWith("Fixture retry ") }
                }
                println("Backend logs verified: open at latest, stay in place during updates, reopen at new tail, clear all")
            }
        } finally {
            Repository.clearLogs()
        }
    }

    @Test fun homeControlsFitInsideTheScreen() {
        val original=Repository.config.value
        val originalState=Repository.state.value
        val profile=Profile(name="Japan · preview",reality=fixture().getJSONObject("reality").toString())
        Repository.save(Config(listOf(profile),profile.id,"REALITY"))
        val captureBefore=captureName()
        val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        val originalFont = device.executeShellCommand("settings get system font_scale").trim()
        val applied = Repository.config.value.fingerprint()

        fun measure(label: String, scale: Float): PowerTextLayout {
            waitFor("$label uses OS font scale $scale", 25) {
                refreshAccessibility()
                val layout = Repository.instrumentedPowerText
                layout != null && layout.label == label && kotlin.math.abs(layout.scale - scale) < .01f &&
                    device.hasObject(By.text(label))
            }
            val result = checkNotNull(Repository.instrumentedPowerText)
            assertFalse("$label overflows at $scale", result.overflow)
            assertEquals("Power label wrapped at $scale", 1, result.lines)
            val dirty = Repository.state.value.let { it.active && it.appliedConfig != applied }
            val allowed = if (dirty) setOf("Applied · changes pending", "Changes pending") else setOf("Server profiles")
            waitFor("Settled profile at $scale with $label", 10) {
                val line = instrumentedProfileText
                line != null && kotlin.math.abs(line.scale - scale) < .01f && line.text in allowed
            }
            val profileLine = checkNotNull(instrumentedProfileText)
            assertEquals("Profile caption wrapped at $scale", 1, profileLine.lines)
            assertFalse("Profile caption clipped at $scale", profileLine.overflow)
            println("Home lines scale=$scale caption=${profileLine.text} power=$label overflow=false")
            val bounds = device.findObject(By.text(label)).visibleBounds
            assertTrue("Caption outside viewport: $label", bounds.left >= 0 && bounds.right <= device.displayWidth &&
                bounds.top >= 0 && bounds.bottom <= device.displayHeight && bounds.height() > 0)
            val cause=device.findObject(By.desc("Connection cause")) ?: error("Missing cause for $label")
            val area=cause.visibleBounds
            assertTrue("Cause not visible for $label at $scale",area.height()>0 && area.top>=0 && area.bottom<=device.displayHeight)
            // Tablet mode exposes additional system windows, and a density change
            // can temporarily leave both Activity trees visible. Require a single
            // settled in-app navigation row before comparing actual label bounds.
            fun labels(text:String)=device.findObjects(By.pkg(EngineConfig.APP).text(text))
            try {
                waitFor("Single Home and Settings row at $scale", 10) {
                    refreshAccessibility()
                    labels("Settings").size==1 && labels("Home").size==2
                }
            } catch(error: IllegalStateException) {
                throw IllegalStateException("Unexpected tabs at $scale for $label · "+uiHierarchy(),error)
            }
            val settingsTab=labels("Settings").single().visibleBounds
            val chart = device.findObject(By.desc("Traffic over 60 seconds; shared upload and download scale"))
                ?: error("Traffic chart left the viewport for $label at $scale")
            val chartBounds = chart.visibleBounds
            val chartDp = chartBounds.height() / context.resources.displayMetrics.density
            assertTrue("Chart clipped at $scale for $label ($chartBounds, $chartDp dp)",
                chartDp >= 80f && chartBounds.bottom <= settingsTab.top && chartBounds.top >= bounds.bottom)
            val homeLabels=labels("Home").map { it.visibleBounds }
            assertTrue("Home heading and two text tabs required",homeLabels.size==2 &&
                homeLabels.count { kotlin.math.abs(it.centerY()-settingsTab.centerY())<=2 }==1 &&
                homeLabels.all { it.height()>0 && it.width()>0 } && settingsTab.height()>0 && settingsTab.width()>0)
            assertFalse("Four-tab navigation still present",device.hasObject(By.text("Smart Tunnel")))
            if(label=="Connect" || label=="Disconnect") {
                assertFalse("Unexpected diagnostic control",device.hasObject(By.text("Diagnose")))
                assertFalse("Unexpected retry control",device.hasObject(By.text("Retry now")))
            }
            return result
        }
        try { launchHome().use {
            if (!device.wait(Until.hasObject(By.text("Connect")), 15000)) error("Connect missing after fresh launch; ${uiHierarchy()}")
            val connect = device.findObject(By.text("Connect")).visibleBounds
            assertTrue(connect.top >= 0 && connect.bottom <= device.displayHeight)
            assertTrue(device.hasObject(By.text("Settings")))
            assertTrue(device.hasObject(By.text("TUNNEL TRAFFIC")))
            assertTrue(device.hasObject(By.desc("Traffic over 60 seconds; shared upload and download scale")))
            assertEquals(R.drawable.ic_notification,Surfaces.notification(context).smallIcon.resId)
            val millis=By.text(java.util.regex.Pattern.compile("[0-9]+ ms"))
            fun latencyVisible(): Boolean { refreshAccessibility(); return device.hasObject(millis) }
            waitFor("Numeric TCP latency before connecting",15) { latencyVisible() }
            assertFalse("Idle speed must remain muted",device.hasObject(By.text(java.util.regex.Pattern.compile("↑ [0-9].*/s"))))
            assertEquals("Latency UI created a VPN interface",captureBefore,captureName())
            assertFalse("Latency UI started a tunnel",Repository.state.value.active)
            try {
                TunnelService.command(context,TunnelService.CONNECT)
                waitFor("Live REALITY for latency",30) { Repository.state.value.status=="Connected" }
                val linked=checkNotNull(captureName())
                waitFor("Foreground TCP latency",15) { latencyVisible() }
                assertEquals("Connected",Repository.state.value.status)
                assertEquals("Latency must not change capture",linked,captureName())
                val beforeEdit=Repository.config.value
                Repository.save(beforeEdit.copy(apps=Policy(Action.Tunnel,listOf(Rule("dev.personalvpn.probe",Action.Bypass,"App")))))
                waitFor("Pending rules keep the applied server latency",15) {
                    refreshAccessibility()
                    device.hasObject(By.text("Apply & reconnect")) && latencyVisible()
                }
                assertEquals("Rule edits must not replace capture",linked,captureName())
                Repository.save(beforeEdit)
            } finally {
                TunnelService.command(context,TunnelService.DISCONNECT)
                waitFor("Latency session teardown",20) { stoppedCompletely() }
            }
            val base = measure("Connect", 1f)
            waitFor("Current server latency after disconnect",15) { latencyVisible() }
            assertFalse("Latency must not restart the VPN",Repository.state.value.active)
            assertEquals(captureBefore,captureName())
            println("P3-11 numeric latency visible before connect, live, pending and after disconnect, capture unchanged")
            assertTrue(device.takeScreenshot(java.io.File(context.filesDir,"home-ui.png")))
            val cases = listOf(
                "Cancel" to TunnelState(status="Verifying", active=true, busy=true, appliedConfig=applied),
                "Disconnect" to TunnelState(status="Connected", active=true, appliedConfig=applied),
                "Apply & reconnect" to TunnelState(status="Connected", active=true, appliedConfig="previous-rules"),
                "Stopping…" to TunnelState(status="Disconnecting", active=true, busy=true, appliedConfig=applied),
            )
            for (scale in listOf(1f, 1.5f, 2f)) {
                device.executeShellCommand("settings put system font_scale $scale")
                Repository.state.value=TunnelState()
                val enlarged=measure("Connect", scale)
                if (scale > 1f) assertTrue("OS font scale did not change rendered text", enlarged.fontPixels > base.fontPixels)
                for ((label, state) in cases) {
                    Repository.state.value=state
                    measure(label, scale)
                    if (label == "Apply & reconnect" && scale > 1f) {
                        val name = if (scale == 2f) "home-200-font.png" else "home-large-font.png"
                        assertTrue(device.takeScreenshot(java.io.File(context.filesDir,name)))
                    }
                }
                // A multi-line profile must not move the controls below the card.
                val pending = cases.first { it.first == "Apply & reconnect" }.second
                Repository.state.value = pending
                measure("Apply & reconnect", scale)
                val protocol = By.desc("Choose VPN protocol")
                val originalBounds = device.findObject(protocol).visibleBounds
                val longName = "Japan · preview\n" + "東京 · Very long profile ".repeat(5)
                Repository.state.value = pending.copy(profileName=longName)
                waitFor("Long profile at $scale", 10) {
                    refreshAccessibility()
                    device.hasObject(By.textStartsWith("Japan · preview 東京"))
                }
                measure("Apply & reconnect", scale)
                assertEquals("Long name moved the protocol selector at $scale", originalBounds, device.findObject(protocol).visibleBounds)
                assertTrue(device.hasObject(By.text("Settings")))
                for (failure in listOf("Degraded","ActionRequired","WaitingForInternet")) {
                    Repository.state.value=TunnelState(status=failure,active=true,busy=true,detail="Check failed · capture · tls",appliedConfig="other")
                    waitFor("Cause for $failure at $scale",10) {
                        refreshAccessibility()
                        device.hasObject(By.text(failure)) && device.hasObject(By.desc("Connection cause"))
                    }
                    measure("Cancel",scale)
                }
            }
            Repository.state.value=TunnelState()
            device.executeShellCommand("settings put system font_scale 1.0")
            device.executeShellCommand("wm size 1600x2560")
            device.executeShellCommand("wm density 320")
            waitFor("Tablet viewport") { device.displayWidth == 1600 && device.displayHeight == 2560 }
            device.waitForIdle()
            measure("Connect", 1f)
            assertTrue(device.takeScreenshot(java.io.File(context.filesDir,"home-tablet.png")))
        } } finally {
            device.executeShellCommand("wm size reset")
            device.executeShellCommand("wm density reset")
            if (originalFont == "null" || originalFont.isEmpty()) device.executeShellCommand("settings delete system font_scale")
            else device.executeShellCommand("settings put system font_scale $originalFont")
            Repository.state.value=originalState
            Repository.instrumentedPowerText=null
            instrumentedProfileText=null
            Repository.save(original)
        }
    }
}
