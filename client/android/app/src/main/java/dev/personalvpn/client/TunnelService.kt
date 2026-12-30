package dev.personalvpn.client

import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.*
import android.os.Build
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import androidx.core.content.ContextCompat
import dev.personalvpn.personalvpn.Core
import dev.personalvpn.personalvpn.Personalvpn
import dev.personalvpn.personalvpn.Platform
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface

class TunnelService : VpnService() {
    companion object {
        const val CONNECT = "dev.personalvpn.CONNECT"
        const val CANCEL = "dev.personalvpn.CANCEL"
        const val DISCONNECT = "dev.personalvpn.DISCONNECT"
        const val RECONNECT = "dev.personalvpn.RECONNECT"
        fun command(context: android.content.Context, action: String) { ContextCompat.startForegroundService(context, Intent(context, TunnelService::class.java).setAction(action)) }
    }
    private var diagnosis:PhysicalDiagnosis?=null
    private val diagnoseRequest:()->Unit = ::requestDiagnosis
    private fun requestDiagnosis() {
        synchronized(control) {
            val epoch=networkEpoch
            val link=epoch.physical
            if (desired && ownsSession && !destroyed && link!=null && !link.choice.suspended && diagnosis==null) {
                val task=PhysicalDiagnosis(link.network)
                diagnosis=task
                Repository.diagnosis.value="Checking…"
                Repository.log("INFO","diagnose.start","trigger=explicit_user scope=physical_path,captive_portal")
                scope.launch {
                    val result=try { task.run() } catch(_:Exception) { "Check interrupted" }
                    synchronized(control) {
                        if(diagnosis===task) {
                            diagnosis=null
                            if(ownsSession && !destroyed && epoch.generation==networkEpoch.generation)
                                Repository.diagnosis.value=result
                        }
                    }
                }
            } else if(diagnosis==null) Repository.diagnosis.value="No active physical network"
            Unit
        }
    }
    private fun cancelDiagnosis() {
        synchronized(control) {
            diagnosis?.close()
            if(diagnosis!=null) Repository.diagnosis.value="Check cancelled"
            diagnosis=null
        }
    }
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val lifecycle = Repository.serviceLifecycle
    private var serviceGeneration = -1L
    private val ownsSession get() = Repository.serviceGeneration.get() == serviceGeneration
    private val control = Any()
    private var worker: Job? = null
    private var ticker: Job? = null
    private var cycle: Job? = null
    @Volatile private var core: Core? = null
    // Read and written only by the lifecycle owner. A repeated Connect may
    // reuse transport state only on the path that actually started it.
    private var corePath: String? = null
    private var corePlan: ByteArray? = null
    private fun planDigest(config: String): ByteArray =
        java.security.MessageDigest.getInstance("SHA-256").digest(config.toByteArray(Charsets.UTF_8))

    private var loginBinding: LoginBinding? = null
    private var boundPrivate: Network? = null
    private var lastRadios = ""
    private var publishedNetworks: List<Network>? = null

    // Never export names, handles, addresses, resolvers or per-app targets.
    // The login network may differ from the VPN transport and link DNS.
    private fun updateRadios(epoch: NetworkEpoch) {
        val links = physicalNetworks.map { it.choice }
        val wifi = links.radioStatus(true)
        val mobile = links.radioStatus(false)
        val primary = epoch.physical
        val login = loginNetwork()
        if (boundPrivate != login?.network) boundPrivate = null
        val link = primary?.links?.interfaceName ?: "—"
        val dns = if (primary?.links?.dns.isNullOrEmpty()) "—" else link
        Repository.routes.update { it.copy(link=link, privateLink=login?.links?.interfaceName ?: "—",
            lastBinding=if (boundPrivate == null) "—" else it.lastBinding,
            wifi=wifi, mobile=mobile, linkDns=dns) }
        val detail = "wifi_state=$wifi mobile_state=$mobile transport=${primary?.choice?.transport ?: "none"} " +
            "private_transport=${login?.choice?.transport ?: "none"} link_dns=${if (dns=="—") "none" else primary?.choice?.transport}"
        if (detail != lastRadios) {
            lastRadios = detail
            Repository.log("INFO","network.radios","generation=${epoch.generation} $detail")
        }
    }

    private fun recordLoginSocket(used: Network): Boolean = synchronized(control) {
        val link = loginNetwork()
        if (!ownsSession || !desired || destroyed || link == null || link.network != used) return@synchronized false
        if (boundPrivate != used) {
            boundPrivate = used
            Repository.log("INFO","network.private_bound",
                "generation=${networkEpoch.generation} private_transport=${link.choice.transport}")
            applyUnderlying(networkEpoch)
        }
        Repository.routes.update { it.copy(lastBinding=link.links.interfaceName) }
        true
    }

    private fun loginNetwork(): PhysicalNetwork? {
        val primary = networkEpoch.physical
        if (primary?.choice?.wifi==true && !primary.choice.suspended) return primary
        val wifi = physicalNetworks.filter { it.choice.wifi && !it.choice.suspended && it.choice.routed }
        return wifi.singleOrNull() ?: primary?.takeUnless { it.choice.suspended }
    }
    private fun compilePlan(config:Config, endpoint:String, link:PhysicalNetwork?):String {
        val content = EngineConfig.compile(config,endpoint,Repository.instrumentedCertificate!=null,
            link?.links?.dns.orEmpty(),link?.links?.localPrefixes.orEmpty())
        if (!config.hasBypass()) return content
        val binding=loginBinding ?: LoginBinding({ loginNetwork()?.network }, { reason ->
            synchronized(control) {
                if (ownsSession && desired) {
                    boundPrivate = null
                    Repository.routes.update { it.copy(lastBinding="—") }
                    Repository.log("WARN","network.private_bind_failed",
                        "generation=${networkEpoch.generation} reason=$reason")
                    applyUnderlying(networkEpoch)
                }
            }
        }, ::recordLoginSocket).also { loginBinding=it }
        return LoginRoutes.attach(content,binding.path,config.sites)
    }
    private fun publishPlan(config:Config,content:String) {
        if (!ownsSession || !desired) return
        val rows=routeRows(config,previouslyExcluded.keys,content) { name ->
            runCatching {
                val uid=packageManager.getPackageUid(name,0)
                packageManager.getPackagesForUid(uid)?.toList().orEmpty()
            }.getOrDefault(emptyList())
        }
        synchronized(control) {
            if (!ownsSession || !desired) return
            Repository.routes.update { it.copy(rows=rows) }
            updateRadios(networkEpoch)
        }
        for(mode in rows.map { it.mode }.distinct().filter { it=="policy_direct" || it=="os_excluded" })
            Repository.log("INFO","inspector.routing","bypass_mode=$mode generation=$captureRevision")
    }
    private fun canRetain(config: Config, allowRebind:Boolean=false): Boolean {
        val link = networkEpoch.physical ?: return false
        val runningPlan = corePlan ?: return false
        if (core?.running()!=true || (!allowRebind && corePath != link.choice.path)) return false
        val outside = choices(config).filter { it.mode==BypassMode.os_excluded }.associate { it.target to it.uid }
        if (outside != previouslyExcluded) return false
        // Compare the actual ordered rules, DNS, outbound and credentials.
        // Equivalent edits may have different UI fingerprints. Never infer
        // equality from the number of rules or the selected server ID.
        val endpoint = InetAddresses.parseNumericAddress(config.selectedProfile().endpoint(config.protocol)).hostAddress!!
        val candidate = compilePlan(config,endpoint,link)
        val same=runningPlan.contentEquals(planDigest(candidate))
        if (same && Repository.state.value.appliedConfig!=config.fingerprint()) publishPlan(config,candidate)
        return same
    }
    @Volatile private var tun: ParcelFileDescriptor? = null
    @Volatile private var appRulesEnabled = false
    @Volatile private var ownerNotices = OwnerNotices()
    @Volatile private var pauseRequested = false
    @Volatile private var activeConfig: Config? = null
    @Volatile private var desired = false
    @Volatile private var destroyed = false
    private val commandGeneration = java.util.concurrent.atomic.AtomicLong()
    @Volatile private var networkEpoch = NetworkEpoch()
    @Volatile private var physicalNetworks = emptyList<PhysicalNetwork>()
    private val underlaySelector = UnderlaySelector()
    private var selectionLogKey = ""
    private var wifiTimer: Job? = null
    private var wifiDue: Long? = null
    // Also fence automatic work after exhaustion or a terminal profile error.
    // These states do not necessarily set the user's pauseRequested flag.
    private var wifiChecksHeld = false
    // Called with control held. A timer re-reads the latest complete
    // snapshot. It must never resurrect a paused or superseded command.
    private fun scheduleWifiCheck(due: Long?) {
        if (wifiDue == due) return
        wifiTimer?.cancel()
        wifiDue = due
        wifiTimer = null
        if (due == null) return
        val command = commandGeneration.get()
        wifiTimer = scope.launch {
            delay((due - SystemClock.elapsedRealtime()).coerceAtLeast(1L))
            synchronized(control) {
                if (wifiDue != due || command != commandGeneration.get() || !ownsSession ||
                    !desired || pauseRequested || destroyed) return@synchronized
                wifiDue = null
                wifiTimer = null
                selectUnderlay(timer = true)
            }
        }
    }
    // Pending Wi-Fi work is tied to one command, cellular generation and
    // complete Wi-Fi route snapshot. A second callback cannot start a duplicate.
    private data class WifiTicket(val command: Long, val generation: Long, val wifi: NetworkChoice, val links: PhysicalLink)
    private var wifiTicket: WifiTicket? = null
    private var wifiTrial: Job? = null

    private fun cancelWifiTrial() {
        wifiTicket = null
        wifiTrial?.cancel()
        wifiTrial = null
    }
    private fun scheduleWifiTrial(wifi: PhysicalNetwork?, epoch: NetworkEpoch) {
        val config = activeConfig
        if (wifi == null || config == null || !desired || pauseRequested || !ownsSession || destroyed) {
            cancelWifiTrial()
            return
        }
        val ticket = WifiTicket(commandGeneration.get(),epoch.generation,wifi.choice,wifi.links)
        if (ticket == wifiTicket) return
        cancelWifiTrial()
        wifiTicket = ticket
        wifiTrial = scope.launch {
            val started = SystemClock.elapsedRealtime()
            val passed = try { checkWifiPath(config,wifi) }
                catch (cancel: CancellationException) { throw cancel }
                catch (_: Exception) { false }
            synchronized(control) {
                if (!isActive || wifiTicket != ticket || !desired || destroyed || !ownsSession || pauseRequested ||
                    ticket.command != commandGeneration.get() || ticket.generation != networkEpoch.generation) return@synchronized
                wifiTicket = null
                wifiTrial = null
                val current = physicalNetworks.singleOrNull { it.network == wifi.network }
                if (current == null || current.choice != ticket.wifi || current.links != ticket.links) {
                    selectUnderlay()
                    return@synchronized
                }
                Repository.log(if (passed) "INFO" else "WARN", "network.wifi_check",
                    "generation=${ticket.generation} protocol=${config.protocolCode()} elapsed_ms=${SystemClock.elapsedRealtime()-started} reason="+if (passed) "passed" else "failed")
                if (!passed) underlaySelector.wifiCheckFailed(wifi.choice,SystemClock.elapsedRealtime())
                selectUnderlay(checkedWifi = if (passed) wifi.choice else null)
            }
        }
    }

    private fun Config.protocolCode() = if (protocol == "REALITY") "reality" else "hysteria2"

    // Never bind the process or move the user's TUN for this trial. Only the
    // numeric VPS transport is protected and bound to the candidate Network.
    // HTTPS is sent via the same authenticated outbound as the main session.
    private suspend fun checkWifiPath(config:Config,wifi:PhysicalNetwork):Boolean {
        val profile=config.selectedProfile()
        val ip=InetAddresses.parseNumericAddress(profile.endpoint(config.protocol)).hostAddress!!
        val trialConfig=JSONObject().put("log",JSONObject().put("disabled",true))
            .put("outbounds",JSONArray().put(EngineConfig.outbound(profile,config.protocol,ip)))
            .put("route",JSONObject().put("auto_detect_interface",true).put("final","tunnel"))
        val bound=java.util.concurrent.atomic.AtomicBoolean()
        val binder=object : Platform by platform {
            override fun openTun(mtu:Int):Int = error("A candidate cannot own capture")
            override fun defaultInterface()=interfaceSnapshot(wifi)
            override fun protect(fd:Int) {
                check(desired && !destroyed && !pauseRequested && ownsSession)
                bindProtected(fd,wifi.network)
                bound.set(true)
            }
        }
        val trial=Personalvpn.startCandidate(trialConfig.toString(),binder)
        try {
            for(target in healthTargets(wifi=true)) {
                currentCoroutineContext().ensureActive()
                val passed=try {
                    supervisorScope {
                        val request=async(Dispatchers.IO) {
                            trial.verifyAt(target.address,Repository.instrumentedCertificate.orEmpty())
                        }
                        try { InetAddresses.parseNumericAddress(request.await()); bound.get() }
                        finally { if (!request.isCompleted) trial.cancelPending() }
                    }
                } catch(cancel:CancellationException) { throw cancel }
                catch (_:Exception) { false }
                if (passed) return true
            }
            return false
        } finally {
            if (!trial.closeWithin(PeregrineSpec.CORE_CLOSE_MS)) Repository.log("WARN","network.wifi_close_timeout","")
        }
    }

    private var networkRecoveryStarted = 0L
    private val wake = Channel<Unit>(Channel.CONFLATED)
    private val cm by lazy { getSystemService(ConnectivityManager::class.java) }
    private val monitor = PhysicalNetworks(changed=::networksChanged,retiring=::retiring)
    @Volatile private var baseUp = 0L
    @Volatile private var baseDown = 0L
    @Volatile private var trafficEpoch = 0L
    private val platform = object : Platform {
        override fun openTun(mtu: Int) = this@TunnelService.openTun(mtu)
        override fun protect(fd: Int) = protectSocket(fd)
        override fun owner(protocol: Int, source: String, sourcePort: Int, destination: String, destinationPort: Int) = this@TunnelService.owner(protocol, source, sourcePort, destination, destinationPort)
        override fun interfaces() = this@TunnelService.interfaces()
        override fun defaultInterface() = this@TunnelService.defaultInterface()
    }
    // Only platform package changes trigger a recheck. Treat the event as
    // a hint and validate against the current package manager snapshot.
    private val identityChanges = object : android.content.BroadcastReceiver() {
        override fun onReceive(context: android.content.Context, intent: Intent) {
            val active = activeConfig ?: return
            val old = previouslyExcluded
            if (old.isEmpty() || !desired || !ownsSession || destroyed) return
            val name = intent.data?.schemeSpecificPart
            val uid = intent.getIntExtra(Intent.EXTRA_UID, -1)
            if ((name == null || !old.containsKey(name)) && !old.containsValue(uid)) return
            val revision = commandGeneration.get()
            scope.launch {
                val verified = choices(active).filter { it.mode==BypassMode.os_excluded }
                    .associate { it.target to it.uid }
                if (old.all { (key,id) -> id != null && verified[key] == id }) return@launch
                withContext(Dispatchers.Main.immediate) {
                    if (revision!=commandGeneration.get() || !desired || !ownsSession || destroyed ||
                        previouslyExcluded != old) return@withContext
                    Repository.log("WARN","capture.uid_invalidated","Excluded application identity changed. Rechecking capture.")
                    if (pauseRequested) pauseTunnel() else connect(active)
                }
            }
        }
    }
    override fun onCreate() {
        super.onCreate(); Repository.startDiagnosis=diagnoseRequest; serviceGeneration = Repository.serviceGeneration.incrementAndGet(); Surfaces.channels(this)
        val packages = android.content.IntentFilter().apply {
            addDataScheme("package")
            addAction(Intent.ACTION_PACKAGE_ADDED)
            addAction(Intent.ACTION_PACKAGE_REMOVED)
            addAction(Intent.ACTION_PACKAGE_CHANGED)
            addAction(Intent.ACTION_PACKAGE_REPLACED)
        }
        ContextCompat.registerReceiver(this,identityChanges,packages,ContextCompat.RECEIVER_NOT_EXPORTED)
        cm.registerNetworkCallback(NetworkRequest.Builder().addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN).build(), monitor)
    }
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (destroyed) return START_NOT_STICKY
        if (prepare(this) != null) { Repository.log("WARN", "vpn.consent_required"); stopSelf(); return START_NOT_STICKY }
        val notification = Surfaces.notification(this)
        if (Build.VERSION.SDK_INT >= 34) startForeground(1, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SYSTEM_EXEMPTED) else startForeground(1, notification)
        if (intent?.action == DISCONNECT) {
            stopTunnel("user",startId)
            return if(isAlwaysOn)START_STICKY else START_NOT_STICKY
        }
        if (intent?.action == CANCEL) {
            if (!desired) {
                if (tun == null) stopSelf(startId)
                return START_NOT_STICKY
            }
            if (Repository.state.value.busy && !pauseRequested) pauseTunnel()
            return START_STICKY
        }
        // Sticky starts and ordinary Connect may also recover a completed worker.
        if (desired && worker?.isActive == true && intent?.action != RECONNECT && Repository.state.value.status != "Error") return START_STICKY
        if (!desired && tun == null) {
            baseUp = 0; baseDown = 0; trafficEpoch++
            mutateState { it.copy(exitIp = "—", appliedConfig = "", appliedEndpoint = null, uploadRate = 0, downloadRate = 0, uploaded = 0, downloaded = 0, history = emptyList()) }
        }
        return connect(Repository.config.value)
    }
    private fun connect(config: Config): Int {
        val command=commandGeneration.incrementAndGet()
        activeConfig = config
        desired = true; pauseRequested = false; cancelPending(); worker?.cancel()
        synchronized(control) {
            wifiChecksHeld = false
            scheduleWifiCheck(null)
            underlaySelector.reset()
            selectionLogKey = ""
            lastRadios = ""
            networkRecoveryStarted = 0L
            selectUnderlay(physicalNetworks)
        }
        Repository.log("INFO","backend.connect","protocol=${config.protocolCode()} generation=${networkEpoch.generation}")
        update("Connecting",true,true,"Preparing VPN connection")
        worker = scope.launch { lifecycle.withLock {
            if(command!=commandGeneration.get() || !ownsSession || !desired) return@withLock
            appRulesEnabled = config.apps.mode != Action.Disabled
            ownerNotices = OwnerNotices()
            while (currentCoroutineContext().isActive && desired && !destroyed) { try {
                try { EngineConfig.validate(config) } catch (_: Exception) { throw SessionBlocked("configuration") }
                val reuse = canRetain(config)
                if (!reuse) closeCore()
                else if (core?.setPaused(true) != true) closeCore()
                try { prepareCapture(config) }
                catch (error: Exception) {
                    Repository.log("ERROR","capture.prepare_failed",error.javaClass.simpleName)
                    update("ActionRequired", tun!=null, false,"Could not apply capture policy. Check VPN permission.")
                    awaitCancellation()
                }
                if (BuildConfig.DEBUG && Repository.instrumentedDiagnostics && Repository.instrumentedCancelPhase=="Preparing") {
                    Repository.log("INFO","fixture.capture_ready","TUN established before core admission")
                    awaitCancellation()
                }
                currentCoroutineContext().ensureActive()
                if (core != null && networkEpoch.signal()!=Underlay.Portal) {
                    if (core?.setPaused(false) != true) closeCore()
                    else {
                        mutateState { it.copy(appliedConfig=config.fingerprint(),profileName=config.selectedProfile().name,protocol=config.protocol, locks=config.lockCount(), appliedEndpoint=config.selectedProfile().latencyTarget(config.protocol)) }
                        Repository.log("INFO","core.reused","Rechecking transport on the same network and capture policy.")
                    }
                }
                superviseRecovery({ desired && !destroyed && ownsSession && command == commandGeneration.get() }, { runSession(config, command) }, { attempt, error ->
                    Repository.log("ERROR", "worker.restarting", "Attempt $attempt; reason=${Repository.cause(error)}; capture retained.")
                    update("Reconnecting", true, true, "Recovery worker restarting")
                }, { attempt -> delay(backoff(attempt)) })
            } catch (cancel: CancellationException) { throw cancel }
            catch (blocked: SessionBlocked) {
                core?.setPaused(true)
                Repository.log("ERROR","backend.action_required","reason="+blocked.category+" automatic_retry=false")
                val message=if (blocked.category=="policy_unavailable")
                    "Could not start Wi-Fi sign-in routing. Protection retained. Try again."
                else "Check the profile and retry. "+blocked.category
                update("ActionRequired",tun!=null,false,message)
                awaitCancellation()
            } finally { withContext(NonCancellable) { finishWorker(command) } }
            }
        } }
        if (ticker?.isActive != true) ticker = scope.launch { streamTraffic() }
        return START_STICKY
    }
    private fun finishWorker(command: Long) {
        // A new explicit command takes ownership under the same lifecycle
        // mutex. Disconnect and destroy release everything under that mutex.
        if (!desired || destroyed || !ownsSession || commandGeneration.get()==command) closeCore()
    }
    private fun startProtected(config:Config, link:PhysicalNetwork?) {
        val host=InetAddresses.parseNumericAddress(config.selectedProfile().endpoint(config.protocol)).hostAddress!!
        val content=compilePlan(config,host,link)
        core=Personalvpn.startMode(noBackupFilesDir.absolutePath,content,platform,true)
        publishPlan(config,content)
        corePath=link?.choice?.path
        corePlan=planDigest(content)
        mutateState { it.copy(appliedConfig=config.fingerprint(),profileName=config.selectedProfile().name,
            protocol=config.protocol,locks=config.lockCount(),appliedEndpoint=config.selectedProfile().latencyTarget(config.protocol)) }
    }
    private fun pauseTunnel() {
        val config = activeConfig ?: return
        val command = commandGeneration.incrementAndGet()
        pauseRequested = true
        synchronized(control) { scheduleWifiCheck(null) }
        cancelPending()
        worker?.cancel()
        worker=scope.launch { lifecycle.withLock {
            if (command != commandGeneration.get() || !ownsSession || !desired) return@withLock
            try {
                if (core != null && previouslyExcluded.isNotEmpty()) {
                    val valid = choices(config).filter { it.mode==BypassMode.os_excluded }.associate { it.target to it.uid }
                    if (previouslyExcluded != valid) closeCore()
                }
                if (core == null) {
                    EngineConfig.validate(config)
                    appRulesEnabled = config.apps.mode != Action.Disabled
                    prepareCapture(config)
                    startProtected(config,networkEpoch.physical)
                }
                check(tun != null && core?.setPaused(true)==true)
                currentCoroutineContext().ensureActive()
                if (command==commandGeneration.get() && ownsSession && pauseRequested) {
                    update("Paused",true,false,"Protection retained. Retry or disconnect.")
                }
            } catch (cancel: CancellationException) { throw cancel }
            catch (failure: Exception) {
                closeCore()
                Repository.log("ERROR","pause.failed",failure.javaClass.simpleName)
                if (command==commandGeneration.get()) update("ActionRequired",tun!=null,false,"Pause unavailable. Check VPN settings.")
            }
        } }
    }
    private fun stopTunnel(source: String,startId: Int? = null, revoked: Boolean = false) {
        if (isAlwaysOn && !revoked) {
            Repository.log("WARN","disconnect.managed","Always-on is managed in Android VPN settings.")
            mutateState { it.copy(detail="Always-on is managed in Android VPN settings.") };Surfaces.refresh(this);return
        }
        if(!desired && Repository.state.value.status=="Disconnecting")return
        val command=commandGeneration.incrementAndGet()
        desired=false; pauseRequested=false
        synchronized(control) { scheduleWifiCheck(null) }
        update("Disconnecting",true,true,"Stopping VPN and releasing capture")
        Repository.log("INFO","backend.stop_requested","source=$source; cancelling pending connection work")
        cancelPending();worker?.cancel()
        worker=scope.launch { lifecycle.withLock {
            if(command!=commandGeneration.get() || !ownsSession)return@withLock
            withContext(NonCancellable) {
                var cleanupFailed = false
                try { releaseSessionResources(::closeCore, ::closeCapture) }
                catch (error: Exception) {
                    cleanupFailed = true
                    Repository.log("ERROR", "backend.stop_cleanup_failed", "reason=${Repository.cause(error)}; capture release attempted.")
                }
                if(command==commandGeneration.get() && !desired) {
                    if (cleanupFailed) {
                        update("ActionRequired",true,false,"Cleanup incomplete. Retry Disconnect.")
                        return@withContext
                    }
                    activeConfig = null
                    update("Disconnected",false,false)
                    Repository.log(if (cleanupFailed) "WARN" else "INFO", "backend.stopped",
                        if (cleanupFailed) "Stop completed with cleanup errors; foreground service stopping. Inspect cleanup events."
                        else "Core and capture released; foreground service stopping.")
                    withContext(Dispatchers.Main) {
                        if(command==commandGeneration.get() && !desired) {
                            stopForeground(STOP_FOREGROUND_REMOVE)
                            if(startId==null)stopSelf()else stopSelf(startId)
                        }
                    }
                }
            }
        } }
    }
    override fun onTaskRemoved(rootIntent: Intent?) {
        stopTunnel("task_removed")
        super.onTaskRemoved(rootIntent)
    }
    private fun jitter()=(-PeregrineSpec.JITTER_PERCENT..PeregrineSpec.JITTER_PERCENT).random()
    private fun backoff(attempt:Int)=minOf(PeregrineSpec.BACKOFF_MAX_MS.toLong(),
        (PeregrineSpec.BACKOFF_BASE_MS.toLong() shl (attempt-1).coerceIn(0,PeregrineSpec.RETRY_CAP))*(100+jitter())/100)
    // Return a one-shot permission to check the authenticated tunnel on this
    // generation. A browser login need not generate a ConnectivityManager event.
    private suspend fun awaitPath(epoch:NetworkEpoch,reason:VpnState,due:Long?=null):Boolean {
        if (core?.setPaused(true)==false) {
            closeCore()
            throw SessionBlocked("capture_unavailable")
        }
        update(when(reason) {
            VpnState.WaitingForNetwork -> "Waiting for network"
            else -> reason.name
        },true,reason!=VpnState.Paused,when(reason) {
            VpnState.CaptivePortal->"Sign in to Wi-Fi"
            VpnState.Paused->"Retry limit reached after 30 minutes. Waiting for network or Retry."
            else->"Waiting for a usable connection"
        })
        fun changed():Boolean {
            val current=networkEpoch
            if(current.generation!=epoch.generation || current.restoration!=epoch.restoration) return true
            return when(reason) {
                VpnState.CaptivePortal -> current.signal(true)!=Underlay.Portal
                VpnState.WaitingForInternet -> current.signal(true)!=Underlay.Offline
                else -> false
            }
        }
        if(reason==VpnState.CaptivePortal || reason==VpnState.WaitingForInternet)
            awaitNetworkChange(wake,due?.let { (it-SystemClock.elapsedRealtime()).coerceAtLeast(0) }
                ?: PeregrineSpec.PASSIVE_VETO_WINDOW_MS.toLong(),::changed)
        else while(!changed()) wake.receive()
        currentCoroutineContext().ensureActive()
        val recheck=!changed()
        if(!recheck) Repository.log("INFO","recovery.wake","generation="+networkEpoch.generation+
            " trigger="+if(networkEpoch.generation!=epoch.generation) "generation_changed" else "validation_returned")
        if(recheck) Repository.log("INFO","recovery.wait_recheck","scope=tunnel generation="+epoch.generation+" state="+reason.name)
        return recheck
    }
    private fun checkEpoch(expected: NetworkEpoch) {
        if (!desired || destroyed || networkEpoch.generation != expected.generation) throw StaleNetwork()
    }
    private fun recoveryPhase(epoch: Long, attempt: Int, phase: String, started: Long, outcome: String) {
        Repository.log(if (outcome == "failed") "WARN" else "INFO", "backend.phase",
            "generation=$epoch; attempt=$attempt; phase=$phase; elapsed_ms=${SystemClock.elapsedRealtime() - started}; result=$outcome")
    }

    private suspend fun <T> measurePhase(epoch: NetworkEpoch, attempt: Int, phase: String, operation: suspend () -> T): T {
        val started = SystemClock.elapsedRealtime()
        var result = "failed"
        try {
            val value = operation()
            result = "ok"
            return value
        } catch (cancel: CancellationException) {
            result = "cancelled"
            throw cancel
        } finally {
            recoveryPhase(epoch.generation, attempt, phase, started, result)
        }
    }
    private suspend fun runSession(config: Config, command: Long) {
        var attempt = 0
        var checkPortal:Long?=null
        var resumeRequired=core!=null
        var retainedRetryGeneration:Long?=null
        val recovery=RecoveryDecision(SystemClock::elapsedRealtime)
        var previousGeneration = -1L
        var appliedPath: String? = corePath
        try {
            while (currentCoroutineContext().isActive && desired) {
                val epoch = networkEpoch
                if (epoch.generation != previousGeneration) {
                    recovery.start(epoch.generation,epoch.signal(),previousGeneration<0)
                    previousGeneration = epoch.generation
                    attempt = recovery.current.retry
                    delay(250)
                    if (networkEpoch.generation != epoch.generation) continue
                }
                // A delayed timer must never start a catch-up probe after sleep.
                if(recovery.expireIfDue(epoch.generation) || recovery.current.state==VpnState.Paused) {
                    retainedRetryGeneration=null
                    checkPortal=null
                    Repository.log("WARN","recovery.expired","generation="+epoch.generation+" attempt="+recovery.current.retry)
                    awaitPath(epoch,VpnState.Paused)
                    resumeRequired=true
                    if(networkEpoch.generation==epoch.generation) {
                        recovery.start(epoch.generation,networkEpoch.signal(),true)
                        attempt=0
                    }
                    continue
                }
                val physical = epoch.physical
                if (physical == null || physical.choice.suspended) {
                    closeCore(); appliedPath = null
                    awaitPath(epoch,VpnState.WaitingForNetwork); continue
                }
                val allowCheck=checkPortal==epoch.generation
                checkPortal=null
                if(epoch.signal()==Underlay.Portal && !allowCheck) {
                    retainedRetryGeneration=null
                    // TUN already owns the packets. A missing core would also
                    // blackhole explicit Bypass, including the sign-in page.
                    if (core!=null && !canRetain(config)) closeCore()
                    if (core==null && config.hasBypass()) {
                        try {
                            startProtected(config,physical)
                            appliedPath=physical.choice.path
                            Repository.log("INFO","capture.portal","policy active, tunnel blocked")
                        } catch (failure: Exception) {
                            closeCore()
                            throw SessionBlocked("policy_unavailable")
                        }
                    }
                    if(awaitPath(epoch,VpnState.CaptivePortal)) checkPortal=epoch.generation
                    resumeRequired=true
                    continue
                }
                if (core!=null && !canRetain(config,allowRebind=true)) {
                    Repository.log("INFO","network.rebind","Compiled policy changed")
                    closeCore()
                    appliedPath=null
                } else if (core!=null && appliedPath!=physical.choice.path) {
                    // Keep capture and the rule matcher. Notify sing-box once,
                    // after the platform callbacks expose the new network.
                    val running=checkNotNull(core)
                    try {
                        running.networkChanged()
                        resumeRequired=true
                        corePath=physical.choice.path
                        appliedPath=corePath
                        Repository.log("INFO","network.rebind","generation=${epoch.generation} capture=retained")
                    } catch (_:Exception) {
                        closeCore()
                        appliedPath=null
                    }
                }
                if(resumeRequired) {
                    if(core?.setPaused(false)==false) throw SessionBlocked("capture_unavailable")
                    resumeRequired=false
                }
                if(core==null) recovery.discardTransport()
                var phase = "core_start"
                try {
                    coroutineScope {
                        val pending = async(start = CoroutineStart.LAZY) {
                            if (core == null) {
                                retainedRetryGeneration=null
                                update(if (attempt == 0) "Connecting" else "Reconnecting", true, true)
                                if(Repository.instrumentedDiagnostics && Repository.instrumentedConnectHold)awaitCancellation()
                                Repository.log("INFO","backend.endpoint","generation="+epoch.generation+" endpoint_dns=skipped")
                                val resolved=resolveEndpoint(physical.network,config.selectedProfile().endpoint(config.protocol))
                                checkEpoch(epoch)
                                val content = compilePlan(config,resolved.hostAddress!!,physical)
                                phase = "core_start"
                                measurePhase(epoch, attempt, "transport_start") {
                                    Personalvpn.check(content)
                                    checkEpoch(epoch)
                                    core = Personalvpn.start(noBackupFilesDir.absolutePath, content, platform)
                                    publishPlan(config,content)
                                    corePath = physical.choice.path
                                    corePlan = planDigest(content)
                                }
                                currentCoroutineContext().ensureActive(); checkEpoch(epoch)
                                appliedPath = physical.choice.path
                                mutateState { it.copy(appliedConfig = config.fingerprint(), profileName = config.selectedProfile().name, protocol = config.protocol, locks=config.lockCount(), appliedEndpoint=config.selectedProfile().latencyTarget(config.protocol)) }
                                Repository.log("INFO", "core.started", "${config.protocol}; generation=${epoch.generation}; client=${BuildConfig.VERSION_NAME}")
                            }
                            phase = "health"
                            verifyNetwork(config, epoch, command, attempt, recovery) {
                                attempt = 0
                                retainedRetryGeneration = null
                            }
                        }
                        synchronized(control) {
                            if (networkEpoch.generation != epoch.generation) pending.cancel(StaleNetwork()) else cycle = pending
                        }
                        try { pending.start(); pending.await() } finally { synchronized(control) { if (cycle === pending) cycle = null } }
                    }
                } catch (cancel: CancellationException) {
                    currentCoroutineContext().ensureActive()
                    if (networkEpoch.generation == epoch.generation) throw IOException("Network cycle cancelled unexpectedly", cancel)
                    Repository.log("INFO", "network.stale_discarded", "Discarded work for generation=${epoch.generation}")
                } catch (blocked: SessionBlocked) { throw blocked }
                catch (error: Exception) {
                    currentCoroutineContext().ensureActive()
                    if (!desired || destroyed || !ownsSession || command != commandGeneration.get()) return
                    val observed = (error as? RetryHealth)?.observation ?: networkEpoch
                    if (observed.generation != epoch.generation || networkEpoch.generation != epoch.generation) continue
                    val decision=if(error is RetryHealth) error.decision else
                        recovery.probe(epoch.generation,observed.signal(true),ReasonCode.EndpointDial)
                    if(decision.state==VpnState.Paused) continue
                    if(decision.state in setOf(VpnState.CaptivePortal,VpnState.WaitingForNetwork,VpnState.WaitingForInternet)) {
                        retainedRetryGeneration=null
                        if(awaitPath(observed,decision.state,decision.due)) checkPortal=epoch.generation
                        resumeRequired=true
                        continue
                    }
                    attempt=decision.retry
                    val delayMs=maxOf(0L,(decision.due?:SystemClock.elapsedRealtime())-SystemClock.elapsedRealtime())
                    Repository.log("WARN", "backend.retry", "Attempt $attempt; generation=${epoch.generation}; stage=$phase; reason=${Repository.cause(error)}; retry in ${delayMs}ms; no Direct fallback.")
                    update("Reconnecting", true, true, "$phase: ${Repository.cause(error)}", decision.due ?: 0L)
                    // A verified, owned capture gets one fresh stream on the same
                    // transport. Bypass also keeps the browser path through backoff.
                    val freshStream=error is RetryHealth &&
                        recovery.keepForRetry(epoch.generation,core?.running()==true) &&
                        canRetain(config) && try {
                            requireCapture(epoch,command)
                            true
                        } catch (_:IOException) { false }
                    val preserveBypass = error is RetryHealth && config.hasBypass() && core?.running()==true
                    // A fresh stream retains the live policy too. Notify at the first
                    // backoff, before a second failure can schedule a replacement.
                    if (freshStream || (preserveBypass && core?.setPaused(true)==true)) {
                        resumeRequired = !freshStream
                        if (freshStream) {
                            Repository.log("INFO","recovery.fresh_stream","generation="+epoch.generation+" retained verified core and capture")
                        }
                        if (preserveBypass) {
                            val mode = if (freshStream) "live" else "paused"
                            Repository.log("INFO","recovery.direct_retained",
                                "generation=${epoch.generation} attempt=$attempt policy=$mode")
                        }
                    } else {
                        recovery.discardTransport()
                        closeCore(); appliedPath = null
                    }
                    if (BuildConfig.DEBUG && Repository.instrumentedDiagnostics && Repository.instrumentedCancelPhase=="Reconnecting")
                        awaitCancellation()
                    val retryStarted = SystemClock.elapsedRealtime()
                    val failedAt = observed.retryObservation()
                    awaitNetworkChange(wake, delayMs) {
                        failedAt.trigger(networkEpoch.retryObservation()) != null
                    }
                    val latest = networkEpoch
                    val wakeReason = failedAt.trigger(latest.retryObservation())
                    if (wakeReason != null) Repository.log("INFO", "backend.retry_woken",
                        "generation=${latest.generation}; previous_generation=${epoch.generation}; reason=$wakeReason; elapsed_ms=${SystemClock.elapsedRealtime() - retryStarted}; stage=$phase.")
                    // A live stream can fail while the browser is still signing in.
                    // Reserve the existing paused-policy recheck in that case. If
                    // it too fails, refresh the transport at the next slot.
                    currentCoroutineContext().ensureActive()
                    if (!desired || destroyed || !ownsSession || command != commandGeneration.get()) return
                    if(recovery.expired()) continue
                    Repository.log("INFO","recovery.wake","generation="+latest.generation+
                        " trigger="+(wakeReason?:"timer")+" elapsed_ms="+(SystemClock.elapsedRealtime()-retryStarted))
                    val link = latest.signal(true)
                    val samePath = wakeReason == null && link in setOf(Underlay.Validated, Underlay.Unknown)
                    if ((!resumeRequired && !freshStream) || !samePath) {
                        retainedRetryGeneration=null
                    } else if (freshStream && recovery.reserveSignInRetry(latest.generation, link, preserveBypass)) {
                        retainedRetryGeneration=null
                        Repository.log("INFO","recovery.sign_in_retry_reserved","generation=${latest.generation} attempt=$attempt")
                    } else if (retainedRetryGeneration == latest.generation) {
                        retainedRetryGeneration=null
                        recovery.discardTransport()
                        // Rebuild a persistently broken transport at the slot boundary.
                        // A same-interface monitor update alone need not reset QUIC.
                        Repository.log("WARN","recovery.transport_restart","generation=${latest.generation} attempt=$attempt capture=retained")
                        resumeRequired=false
                        closeCore()
                        appliedPath=null
                    } else {
                        retainedRetryGeneration=latest.generation
                    }
                }
            }
        } finally { withContext(NonCancellable) { finishWorker(command) } }
    }
    private data class HealthTarget(val label: String, val address: String)
    private fun healthTargets(wifi:Boolean): List<HealthTarget> {
        if (BuildConfig.DEBUG && Repository.instrumentedCertificate != null) {
            val fail = if (wifi && Repository.instrumentedWifiReject) 2 else Repository.instrumentedHealthFailure
            return listOf("primary","secondary").mapIndexed { index,label ->
                val path=if (Repository.instrumentedSlowHealth) "slow" else if (fail>index) "fail" else "ip"
                HealthTarget(label,"https://fixture.local:18445/$path")
            }
        }
        return SplitDns.PROBE_NAMES.mapIndexed { index, host ->
            HealthTarget(if (index==0) "primary" else "secondary", "https://$host/")
        }
    }
    private class RetryHealth(val decision:Decision,val observation:NetworkEpoch,cause:Exception):IOException("VPN health failure",cause)
    private fun requireCapture(epoch:NetworkEpoch,command:Long):Network {
        checkEpoch(epoch)
        if(command!=commandGeneration.get() || !ownsSession || destroyed || pauseRequested) throw StaleNetwork()
        val current=cm.activeNetwork ?: throw IOException("Capture not ready")
        val link=cm.getLinkProperties(current) ?: throw IOException("Capture not ready")
        if(tun==null || cm.getNetworkCapabilities(current)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN)!=true ||
            link.linkAddresses.none { it.address.hostAddress=="172.29.255.1" } ||
            link.dnsServers.none { it.hostAddress=="172.29.255.2" })
            throw IOException("Capture not ready")
        return current
    }
    private suspend fun verifyNetwork(config: Config, epoch: NetworkEpoch, command:Long, attempt: Int, recovery:RecoveryDecision, healthy: () -> Unit) {
        var payloadAtCheck=0L
        var sampleTime=0L
        var nextHealth=0L
        var connected = false
        var degradedAt = 0L
        var lastVerifiedExit = "—"
        checkEpoch(epoch)
        update("Verifying", true, true)
        while (currentCoroutineContext().isActive) {
            checkEpoch(epoch)
            val started = SystemClock.elapsedRealtime()
            val capturePresent = if(connected && degradedAt!=0L && core?.running()==true) {
                try { requireCapture(epoch,command); true } catch (_:IOException) { false }
            } else false
            if(capturePresent &&
                recovery.resumeFromTraffic(epoch.generation,networkEpoch.signal(),started-sampleTime,
                    (core?.download()?:0L)-payloadAtCheck)) {
                synchronized(control) {
                    checkEpoch(epoch)
                    if(command!=commandGeneration.get() || !ownsSession || pauseRequested) throw StaleNetwork()
                    healthy()
                    degradedAt=0L
                    sampleTime=started
                    payloadAtCheck=core?.download()?:0L
                    nextHealth=started+PeregrineSpec.PASSIVE_VETO_WINDOW_MS
                    Repository.log("INFO","health.passive","generation="+epoch.generation+" protected RX resumed after observer failure")
                    mutateState { it.copy(status="Connected",active=true,busy=false,exitIp=lastVerifiedExit,
                        retryAt=0L,detail="Tunnel traffic active · last check failed") }
                }
                Surfaces.refresh(this)
                continue
            }
            if(connected && degradedAt==0L) {
                val nowRx=core?.download()?:0L
                // Compare only between completed probes, excluding all bytes
                // from the two health requests and every policy_direct flow.
                if(nowRx>payloadAtCheck && started-sampleTime <= PeregrineSpec.PASSIVE_VETO_WINDOW_MS) {
                    recovery.payload(epoch.generation)
                    nextHealth=started+PeregrineSpec.PASSIVE_VETO_WINDOW_MS
                }
                sampleTime=started
                payloadAtCheck=nowRx
                if(started<nextHealth) {
                    delay(minOf(nextHealth-started,PeregrineSpec.PASSIVE_VETO_WINDOW_MS.toLong()/2))
                    continue
                }
            }
            if(recovery.expireIfDue(epoch.generation)) throw RetryHealth(recovery.current,networkEpoch,IOException("Retry window elapsed"))
            var result: String? = null
            var lastFailure: Exception = IOException("HTTPS health failed")
            var failure = ReasonCode.ProbeUnavailable
            var evidence:String?=null
            for (target in healthTargets(epoch.physical?.choice?.wifi == true)) {
                checkEpoch(epoch)
                evidence=null
                val probeStarted = SystemClock.elapsedRealtime()
                var phase = "outbound"
                try {
                    val current = core ?: throw IOException("Core closed")
                    val certificate = Repository.instrumentedCertificate.orEmpty()
                    val report = !connected || degradedAt != 0L
                    val verified = if (report) measurePhase(epoch, attempt, "outbound_https") {
                        probe(current,epoch,"outbound",{ evidence=it }) { current.verifyAt(target.address, certificate) }
                    } else probe(current,epoch,"outbound",{ evidence=it }) { current.verifyAt(target.address, certificate) }
                    checkEpoch(epoch)
                    if (Repository.instrumentedDiagnostics) Repository.log("INFO", "fixture.outbound_verified", verified)
                    phase = "capture"
                    // A rapid stop/start can leave an old VPN network visible
                    // after establish. A local FD alone is not proof of routing.
                    val vpn=requireCapture(epoch,command)
                    val captureTarget = if (BuildConfig.DEBUG && Repository.instrumentedCaptureDelay &&
                        Repository.instrumentedCertificate!=null) "https://fixture.local:18448/ip" else target.address
                    val captured = if (report) measurePhase(epoch, attempt, "captured_https") {
                        probe(current,epoch,"capture",{ evidence=it }) { current.verifyCapturedAt(captureTarget, certificate) }
                    } else probe(current,epoch,"capture",{ evidence=it }) { current.verifyCapturedAt(captureTarget, certificate) }
                    checkEpoch(epoch)
                    if(requireCapture(epoch,command)!=vpn) throw IOException("Capture changed")
                    phase = "exit_comparison"
                    check(InetAddresses.parseNumericAddress(verified)==InetAddresses.parseNumericAddress(captured)) { "Captured exit differs from authenticated outbound" }
                    result = verified
                    if (target.label == "secondary") Repository.log("INFO", "health.fallback_verified", "Secondary authenticated HTTPS and OS capture agree.")
                    break
                } catch (cancel: CancellationException) { throw cancel }
                catch (error: Exception) {
                    currentCoroutineContext().ensureActive();checkEpoch(epoch)
                    lastFailure = error
                    if(phase=="exit_comparison") evidence="capture · exit mismatch"
                    else if(BackendFailures.reason(error)=="dns") evidence="$phase · dns"
                    val reason = BackendFailures.reason(error)
                    val elapsed = SystemClock.elapsedRealtime() - probeStarted
                    Repository.log("WARN", "health.target_failed",
                        "target=${target.label}; generation=${epoch.generation}; phase=$phase; reason=$reason; elapsed=${elapsed}ms")
                    if (reason in setOf("certificate_pin", "reality_authentication", "authentication")) throw SessionBlocked(reason, epoch.generation)
                    failure=BackendFailures.healthReason(failure,phase,reason)
                    if(failure==ReasonCode.CaptureMismatch) break
                }
            }
            checkEpoch(epoch)
            val verifiedExit = result
            if (verifiedExit != null) {
                recovery.probe(epoch.generation,networkEpoch.signal(),null)
                payloadAtCheck=core?.download()?:0L
                sampleTime=SystemClock.elapsedRealtime()
                nextHealth=sampleTime+PeregrineSpec.PASSIVE_VETO_WINDOW_MS
                // Commit the result atomically with the generation check.
                synchronized(control) {
                    checkEpoch(epoch)
                    if(command!=commandGeneration.get() || !ownsSession || pauseRequested) throw StaleNetwork()
                    healthy()
                    epoch.physical?.choice?.let(underlaySelector::verified)
                    if (!connected) Repository.log("INFO", "health.verified", "generation=${epoch.generation}; elapsed=${SystemClock.elapsedRealtime() - started}ms; authenticated HTTPS and OS capture agree.")
                    connected = true
                    lastVerifiedExit = verifiedExit
                    if (networkRecoveryStarted != 0L) {
                        recoveryPhase(epoch.generation, attempt, "network_recovery", networkRecoveryStarted, "ok")
                        networkRecoveryStarted = 0L
                    }
                    if (degradedAt != 0L) {
                        Repository.log("INFO", "health.recovered",
                            "generation=${epoch.generation}; retry_elapsed=${SystemClock.elapsedRealtime() - degradedAt}ms; core retained.")
                        degradedAt = 0L
                    }
                    mutateState { it.copy(status = "Connected", active = true, busy = false, exitIp = verifiedExit, detail = config.protocol) }
                }
                Surfaces.refresh(this)
            } else {
                val observed = networkEpoch
                checkEpoch(epoch)
                val decision=recovery.probe(epoch.generation,observed.signal(true),failure)
                if(decision.state==VpnState.Connected) {
                    // A verified session with current payload must not fall
                    // through the error path and mark the physical path failed.
                    Repository.log("INFO","health.passive","Authenticated receive activity retained this session")
                    delay(PeregrineSpec.PASSIVE_VETO_WINDOW_MS.toLong()/2)
                    continue
                }
                if(decision.state!=VpnState.Degraded) {
                    // Preserve the existing two-round tolerance. Once that
                    // threshold rejects this path, try an eligible alternative
                    // immediately instead of restarting on the same interface.
                    // A retry can consume a new physical path. Never let
                    // selecting it re-arm a paused or exhausted budget.
                    if(decision.state==VpnState.Reconnecting) {
                        Repository.log("INFO","recovery.attempt","attempt="+decision.retry+" generation="+epoch.generation)
                        selectUnderlay(failedEpoch = epoch)
                        checkEpoch(epoch)
                    }
                    throw RetryHealth(decision,observed,lastFailure)
                }
                synchronized(control) {
                    checkEpoch(epoch)
                    // Discard all bytes observed during either HTTPS request.
                    payloadAtCheck=core?.download()?:0L
                    degradedAt = SystemClock.elapsedRealtime()
                    sampleTime=degradedAt
                    update("Degraded", true, false, "Retrying VPN check · "+(evidence ?: "cause unknown"))
                    Repository.log("WARN", "health.degraded",
                        "generation=${epoch.generation}; failed_rounds=1/2; next_check=${PeregrineSpec.BACKOFF_BASE_MS}ms; core retained.")
                }
            }
            delay(if(result==null) PeregrineSpec.BACKOFF_BASE_MS.toLong() else PeregrineSpec.PASSIVE_VETO_WINDOW_MS.toLong()/2)
        }
    }
    private suspend fun probe(current: Core, epoch:NetworkEpoch, phase:String, reportStage:(String?)->Unit, request: () -> String): String = supervisorScope {
        val pending = async(Dispatchers.IO) { request() }
        try { withTimeout(PeregrineSpec.HEALTH_TIMEOUT_MS.toLong()) { pending.await() } }
        catch (timeout: TimeoutCancellationException) { throw IOException("HTTPS probe timeout", timeout) }
        finally {
            if (!pending.isCompleted) { current.cancelPending(); pending.cancel() }
            else if(currentCoroutineContext().isActive && core===current && epoch.generation==networkEpoch.generation) {
                val trace=runCatching { JSONObject(current.trace()) }.getOrNull()?:JSONObject()
                val stages=trace.optJSONObject("stages_ms")
                val observed=JSONObject()
                for(key in ProbeStage.values()) {
                    if(stages?.has(key.name)==true) observed.put(key.name,stages.optLong(key.name))
                }
                val failed=trace.optString("failed_stage").takeIf { stage -> ProbeStage.values().any { it.name==stage } }
                    ?: if(trace.optInt("http_status")==200) "none" else "connectivity_unknown"
                reportStage(BackendFailures.stage(phase,failed,trace.optInt("http_status")))
                Repository.log("INFO","health.trace","probe_scope=$phase generation="+epoch.generation+
                    " protocol="+activeConfig?.protocolCode()+" endpoint_dns=skipped stages_ms=$observed failed_stage=$failed http_status="+trace.optInt("http_status"))
            }
        }
    }
    private fun cancelPending() {
        cancelDiagnosis()
        synchronized(control) { cancelWifiTrial(); cycle?.cancel(StaleNetwork()) }
        core?.cancelPending()
        wake.trySend(Unit)
    }
    private fun networksChanged(values: List<PhysicalNetwork>) = selectUnderlay(values)
    private fun retiring(network:Network) {
        val previous=networkEpoch
        if (previous.physical?.network==network && desired && physicalNetworks.any {
            it.network!=network && !it.choice.suspended && it.links.hasDefaultRoute &&
                (!it.choice.wifi || it.choice.validated) &&
                !it.capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_CAPTIVE_PORTAL)
        }) selectUnderlay(failedEpoch=previous)
    }
    private fun selectUnderlay(values: List<PhysicalNetwork>? = null, failedEpoch: NetworkEpoch? = null,
                               timer: Boolean = false, checkedWifi: NetworkChoice? = null) {
        synchronized(control) {
            if (destroyed) return
            if (values != null) physicalNetworks = values
            val before = networkEpoch
            if (failedEpoch != null && before.generation != failedEpoch.generation) return
            val previous = before.physical?.choice
            val now = SystemClock.elapsedRealtime()
            if (failedEpoch != null) previous?.let { underlaySelector.failed(it, now) }
            val active = desired && !pauseRequested && ownsSession && !wifiChecksHeld
            val selection = underlaySelector.select(physicalNetworks.map { it.choice }, previous, now,
                retainCurrent = desired, returnFromCellular = active, checkedWifi = checkedWifi)
            scheduleWifiCheck(selection.reconsiderAt)
            val choice = selection.choice
            val selected = physicalNetworks.firstOrNull { it.choice == choice }
            val candidates = physicalNetworks.count { !it.choice.suspended }
            val dnsChanged=before.physical?.links?.dns!=selected?.links?.dns
            // Re-verify address/route changes without destroying a core
            // that still binds the same Network with the same policy.
            val addressing=before.physical?.links?.addresses?.toSet()!=selected?.links?.addresses?.toSet() ||
                before.physical?.links?.routes?.toSet()!=selected?.links?.routes?.toSet()
            val changed = previous?.generationKey != choice?.generationKey || dnsChanged || addressing
            val observed = NetworkEpoch(before.generation + if (changed) 1 else 0, selected, before.restoration)
            val epoch = if(!changed && restoredLink(before.signal(true),observed.signal(true)))
                observed.copy(restoration=before.restoration+1) else observed
            // Connected belongs to a verified generation. Invalidate it under
            // the same lock as health.verified, before publishing the new
            // route. Otherwise a caller can start DNS on a path still rebinding
            // during the worker's 250 ms callback coalescing window.
            // A validation-only signal or arrival of a secondary link keeps
            // the current generation and must not interrupt the live VPN.
            if (changed && desired && ownsSession && !pauseRequested) {
                mutateState { state ->
                    if (state.status != "Connected") state
                    else state.copy(status=if (choice == null || choice.suspended) "Waiting for network" else "Verifying",
                        busy=true, detail="", exitIp="—", uploadRate=0, downloadRate=0)
                }
            }
            networkEpoch = epoch
            if (desired && ownsSession) updateRadios(epoch)
            if (changed && desired && networkRecoveryStarted == 0L) networkRecoveryStarted = now
            val logKey = "${choice?.generationKey}/${selection.reason}/${selection.reconsiderAt}"
            val reportSelection = logKey != selectionLogKey
            selectionLogKey = logKey
            val transport = choice?.transport ?: "none"
            val trigger = when {
                checkedWifi != null -> "wifi_check"
                timer -> "timer"
                failedEpoch != null -> "health_threshold"
                else -> "physical_update"
            }
            if (reportSelection && desired) Repository.log("INFO", "network.selection",
                "generation=${epoch.generation}; reason=${selection.reason}; trigger=$trigger; transport=$transport; usable=$candidates; validated=${choice?.validated == true}" +
                    (selection.reconsiderAt?.let { " retry_ms="+(it-now).coerceAtLeast(0) } ?: ""))
            // Health rejection and CM callbacks may race. Commit the metadata,
            // log and cancellation with this generation, before a newer cycle
            // can publish itself under the same lock.
            applyUnderlying(epoch)
            if (changed) {
                val change = when {
                    choice == null -> "lost"
                    previous == null -> "available"
                    previous.id != choice.id -> "handover"
                    previous.suspended != choice.suspended -> if (choice.suspended) "suspended" else "resumed"
                    dnsChanged -> "resolvers"
                    else -> "path"
                }
                Repository.log("INFO", "network.changed",
                    "generation=${epoch.generation}; transport=$transport; change=$change; validated=${choice?.validated == true}; capture=${if (tun == null) "absent" else "retained"}; state=${Repository.state.value.status}; selection=${selection.reason}.")
                cancelPending()
            } else if (previous != null && choice != null && (previous.validated != choice.validated || before.signal(true)!=epoch.signal(true))) {
                Repository.log("INFO", "network.validation_changed",
                    "generation=${epoch.generation}; validated=${choice.validated}; same physical path.")
                wake.trySend(Unit)
            }
            scheduleWifiTrial(selection.checkWifi?.let { check -> physicalNetworks.singleOrNull { it.choice==check } }, epoch)
        }
    }
    private fun applyUnderlying(epoch: NetworkEpoch) {
        synchronized(control) {
            if (tun == null || !ownsSession || epoch.generation != networkEpoch.generation) return
            // Metadata only. Keep the transport first and include a separate
            // radio only after the private socket actually bound to it.
            val networks = if (epoch.physical == null) emptyList()
                else listOfNotNull(epoch.physical.network, boundPrivate).distinct()
            if (networks == publishedNetworks) return
            runCatching {
                check(setUnderlyingNetworks(networks.toTypedArray()))
                publishedNetworks = networks
            }.onFailure { Repository.log("WARN", "network.metadata_failed", it.javaClass.simpleName) }
        }
    }
    private fun closeCore() {
        synchronized(control) {
            boundPrivate = null
            if (ownsSession) Repository.routes.value=RouteSnapshot()
        }
        val previous = core; core = null; corePath = null; corePlan = null
        if (previous != null) {
            var closed = false
            try {
                releaseCoreResources(previous::cancelPending,
                    { baseUp += previous.upload(); baseDown += previous.download() },
                    { previous.close(); closed = true })
            } finally {
                Repository.log(if (closed) "INFO" else "ERROR", if (closed) "core.stopped" else "core.stop_failed")
            }
        }
    }
    @Synchronized private fun closeCapture() {
        loginBinding?.close()
        loginBinding=null
        val previous = tun; tun = null; previouslyExcluded = emptyMap(); bypassHistory = emptyMap()
        val started = SystemClock.elapsedRealtime()
        val released = runCatching { previous?.close() }.onFailure { Repository.log("WARN", "capture.close_failed", it.javaClass.simpleName) }
        synchronized(control) {
            publishedNetworks = null
            if (ownsSession) runCatching { setUnderlyingNetworks(null) }
        }
        if (previous != null) {
            if (released.isSuccess) Repository.log("INFO", "capture.released")
            recoveryPhase(networkEpoch.generation, 0, "cleanup", started, if (released.isSuccess) "ok" else "failed")
        }
        released.getOrThrow()
    }
    private fun update(status: String, active: Boolean, busy: Boolean, detail: String = "", retryAt:Long=0) {
        if (!ownsSession) return
        synchronized(control) {
            if (status == "Paused" || status == "ActionRequired") {
                wifiChecksHeld = true
                scheduleWifiCheck(null)
                cancelWifiTrial()
            } else if (status == "Connecting" || status == "Reconnecting" || status == "Verifying") {
                wifiChecksHeld = false
            }
        }
        if (status != Repository.state.value.status) Repository.log("INFO", "state.${status.lowercase().replace(' ', '_')}", detail)
        mutateState { it.copy(status = status, retryAt=retryAt, active = active, busy = busy, detail = detail, exitIp = if (status == "Connected") it.exitIp else "—", uploadRate = if (active) it.uploadRate else 0, downloadRate = if (active) it.downloadRate else 0) }
        Surfaces.refresh(this)
    }
    private fun mutateState(transform: (TunnelState) -> TunnelState) {
        Repository.state.update { if (ownsSession) transform(it) else it }
    }
    private suspend fun streamTraffic() {
        var lastUp = 0L; var lastDown = 0L; var lastTime = SystemClock.elapsedRealtime(); var sessionEpoch = trafficEpoch
        while (currentCoroutineContext().isActive) {
            delay(1000)
            if (sessionEpoch != trafficEpoch) { sessionEpoch = trafficEpoch; lastUp = 0; lastDown = 0; lastTime = SystemClock.elapsedRealtime() - 1000 }
            val current = core
            val up = baseUp + (current?.upload() ?: 0); val down = baseDown + (current?.download() ?: 0)
            val now = SystemClock.elapsedRealtime(); val elapsed = maxOf(1, now - lastTime)
            val upRate = maxOf(0, up - lastUp) * 1000 / elapsed; val downRate = maxOf(0, down - lastDown) * 1000 / elapsed
            mutateState { old -> old.copy(uploadRate = if (old.active) upRate else 0, downloadRate = if (old.active) downRate else 0, uploaded = maxOf(old.uploaded, up), downloaded = maxOf(old.downloaded, down), history = if (old.active) old.history.appendReading(TrafficReading(now, upRate, downRate)) else old.history) }
            if (desired) Surfaces.rate(this)
            lastUp = maxOf(lastUp, up); lastDown = maxOf(lastDown, down); lastTime = now
        }
    }
    @Volatile private var previouslyExcluded = emptyMap<String,Int?>()
    private var bypassHistory = emptyMap<String,BypassMode>()
    private var captureRevision = 0L

    @Suppress("DEPRECATION")
    private fun choices(config: Config) = AutomaticBypass.plan(config, isLockdownEnabled) { name ->
        runCatching {
            val info = packageManager.getApplicationInfo(name, 0)
            if (!info.enabled) return@runCatching null
            val uid = info.uid
            val packages = packageManager.getPackagesForUid(uid)?.toList().orEmpty()
            // A package declaring a sharedUserId can acquire another member
            // while the same VPN FD is still active. Do not exclude it.
            if (packages.size==1 && packageManager.getPackageInfo(name,0).sharedUserId!=null)
                return@runCatching AppOwnership.resolve(uid,packages,"shared_uid_declared")
            AppOwnership.resolve(uid, packages)
        }.getOrNull()
    }

    private fun buildCapture(mtu: Int, epoch: NetworkEpoch, outside: Map<String,Int?>): ParcelFileDescriptor {
        val builder = Builder().setSession("Personal VPN").setMtu(mtu)
            .addAddress("172.29.255.1", 30).addAddress("fd66:706e:1::1", 126)
            .addRoute("0.0.0.0", 0).addRoute("::", 0).addDnsServer("172.29.255.2")
            .setBlocking(false).setMetered(false)
        builder.setUnderlyingNetworks(epoch.physical?.let { arrayOf(it.network) } ?: emptyArray())
        builder.setConfigureIntent(android.app.PendingIntent.getActivity(this, 10, Intent(this, MainActivity::class.java), android.app.PendingIntent.FLAG_UPDATE_CURRENT or android.app.PendingIntent.FLAG_IMMUTABLE))
        for ((name,uid) in outside) {
            builder.addDisallowedApplication(name)
            // A change before establish invalidates this exclusion request.
            @Suppress("DEPRECATION")
            val current = packageManager.getApplicationInfo(name,0)
            @Suppress("DEPRECATION")
            check(current.enabled && current.uid==uid && packageManager.getPackageInfo(name,0).sharedUserId==null &&
                packageManager.getPackagesForUid(checkNotNull(uid))?.toList()==listOf(name))
        }
        check(outside.isEmpty() || !isLockdownEnabled)
        if (BuildConfig.DEBUG && Repository.instrumentedDiagnostics && Repository.instrumentedRejectHandover)
            error("Injected establish failure")
        return builder.establish() ?: error("Android VPN consent was revoked")
    }

    @Synchronized private fun prepareCapture(config: Config) {
        val plan = choices(config)
        var outside = plan.filter { it.mode==BypassMode.os_excluded }.associate { it.target to it.uid }
        val old = tun
        if (old == null || outside != previouslyExcluded) {
            val next = try {
                buildCapture(PeregrineSpec.ANDROID_MTU, networkEpoch, outside)
            } catch (error: Exception) {
                if (outside.isEmpty()) throw error
                Repository.log("WARN","capture.exclusion_failed","Falling back to full capture")
                outside = emptyMap()
                buildCapture(PeregrineSpec.ANDROID_MTU, networkEpoch, emptyMap())
            }
            // establish switches the OS to the replacement before the old FD
            // is closed. A failed builder never commits the pending generation.
            if (old != null && core != null) closeCore()
            tun = next
            previouslyExcluded = outside
            synchronized(control) {
                publishedNetworks = null
                applyUnderlying(networkEpoch)
            }
            runCatching { old?.close() }.onFailure { Repository.log("WARN","capture.retire_failed",it.javaClass.simpleName) }
            Repository.log("INFO","capture.established","IPv4 and IPv6 capture, excluded=${outside.size}")
        }
        captureRevision++
        val effective = plan.associate { it.target to if (it.target in outside) BypassMode.os_excluded else BypassMode.policy_direct }
        for ((index,row) in plan.withIndex()) {
            val current=effective.getValue(row.target)
            val reason=if (current!=row.mode) "establish_failed" else row.reason
            Repository.log("INFO","policy.bypass","rule=${index+1} bypass_mode=$current previous=${bypassHistory[row.target] ?: "none"} reason=$reason generation=$captureRevision")
        }
        bypassHistory=effective
    }

    @Synchronized private fun openTun(mtu: Int): Int {
        check(mtu == PeregrineSpec.ANDROID_MTU)
        return checkNotNull(tun) { "Capture must precede the core" }.fd
    }
    private fun protectSocket(fd: Int) {
        bindProtected(fd, networkEpoch.physical?.network ?: error("Underlying network unavailable"))
    }
    private fun bindProtected(fd:Int, underlying:Network) {
        check(super.protect(fd)) { "Socket protection failed" }
        ParcelFileDescriptor.fromFd(fd).use { underlying.bindSocket(it.fileDescriptor) }
    }
    private fun owner(protocol: Int, source: String, sourcePort: Int, destination: String, destinationPort: Int): String {
        val owner = try {
            val uid = cm.getConnectionOwnerUid(protocol, InetSocketAddress(InetAddress.getByName(source), sourcePort), InetSocketAddress(InetAddress.getByName(destination), destinationPort))
            AppOwnership.resolve(uid, if (uid >= 0) packageManager.getPackagesForUid(uid)?.toList().orEmpty() else emptyList())
        } catch (error: Exception) { AppOwnership.resolve(-1, emptyList(), error.javaClass.simpleName) }
        if (appRulesEnabled) ownerNotices.next(owner, SystemClock.elapsedRealtime())?.let { (code, detail) -> Repository.log(if (owner.unresolved) "WARN" else "INFO", code, detail) }
        return JSONObject().put("uid", owner.uid).put("packages", JSONArray(owner.packages)).toString()
    }
    private fun defaultInterface() = interfaceSnapshot(networkEpoch.physical)
    private fun interfaceSnapshot(physical:PhysicalNetwork?): String {
        val name = physical?.links?.interfaceName.orEmpty()
        return JSONObject().put("name", name).put("index", runCatching { NetworkInterface.getByName(name)?.index ?: -1 }.getOrDefault(-1)).put("expensive", physical?.choice?.metered ?: false).toString()
    }
    private fun interfaces(): String {
        val entries = JSONArray()
        for (physical in physicalNetworks) {
            val links = physical.links; val name = links.interfaceName
            val nic = runCatching { NetworkInterface.getByName(name) }.getOrNull() ?: continue
            entries.put(JSONObject().put("index", nic.index).put("name", name).put("mtu", nic.mtu).put("addresses", JSONArray(links.addresses)).put("dns", JSONArray(links.dns)).put("type", if (physical.choice.wifi) 0 else 1).put("metered", physical.choice.metered))
        }
        return entries.toString()
    }
    override fun onRevoke() {
        // Android may deliver revocation off the main thread. Serialize it with
        // command entry points and use the same generation-guarded teardown.
        scope.launch(Dispatchers.Main.immediate) {
            val state = Repository.state.value
            Repository.log("WARN", "vpn.revoked",
                "Android revoked this VPN session; generation=${networkEpoch.generation}; state=${state.status}; protocol=${state.protocol.ifEmpty { "not_started" }}.")
            stopTunnel("revoked",revoked=true)
        }
    }
    override fun onDestroy() {
        if(Repository.startDiagnosis===diagnoseRequest) Repository.startDiagnosis=null
        commandGeneration.incrementAndGet();destroyed = true; desired = false; cancelPending(); worker?.cancel(); ticker?.cancel()
        runCatching { unregisterReceiver(identityChanges) }
        runCatching { cm.unregisterNetworkCallback(monitor) }
        scope.launch(start = CoroutineStart.UNDISPATCHED) {
            try {
                lifecycle.withLock {
                    withContext(NonCancellable) {
                        try { releaseSessionResources(::closeCore, ::closeCapture) }
                        catch (error: Exception) { Repository.log("ERROR", "backend.destroy_cleanup_failed", "reason=${Repository.cause(error)}; capture release attempted.") }
                        finally { update("Disconnected", false, false) }
                    }
                }
            } finally { scope.cancel() }
        }
        super.onDestroy()
    }
}
