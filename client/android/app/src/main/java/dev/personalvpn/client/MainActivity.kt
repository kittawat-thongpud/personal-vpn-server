@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)
package dev.personalvpn.client

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.VpnService
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.enableEdgeToEdge
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.em
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

internal class BackendLogExport : ViewModel() {
    var snapshot: List<BackendEvent>? = null
}

class MainActivity : ComponentActivity() {
    private val latency by lazy { ServerLatency(applicationContext) }
    override fun onStart() { super.onStart(); latency.start();if(backgroundGuideRequested)reviewBackground() }
    override fun onStop() { latency.stop(); super.onStop() }
    private var message by mutableStateOf<String?>(null)
    private var connectAfterNotification = false
    private var siteImportPreview by mutableStateOf<Policy?>(null)
    private var backgroundReview by mutableStateOf<BackgroundReview?>(null)
    private var backgroundGuideRequested by mutableStateOf(false)
    private var backgroundGuideAutomatic by mutableStateOf(false)
    private var manualGuidanceSeen by mutableStateOf(false)
    private var manualGuidanceRequested by mutableStateOf(false)
    private val backgroundPreferences by lazy { BackgroundPreferences(applicationContext) }
    private var manualSave: kotlinx.coroutines.Job? = null
    private var backgroundRead: kotlinx.coroutines.Job? = null
    private val systemSettings = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { reviewBackground() }
    private val consent = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result -> if (result.resultCode == RESULT_OK) startTunnel() else message = "VPN permission was not granted. The connection was not started." }
    private val notifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) { if (connectAfterNotification) { connectAfterNotification = false; consentThenConnect() } }
    private val importFiles = registerForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        lifecycleScope.launch {
            try {
                val documents = withContext(Dispatchers.IO) { uris.map { uri -> contentResolver.openInputStream(uri)!!.use { input -> val output = java.io.ByteArrayOutputStream(); val buffer = ByteArray(4096); while (true) { val count = input.read(buffer); if (count < 0) break; require(output.size() + count <= 256 * 1024) { "Profile file is too large." }; output.write(buffer, 0, count) }; output.toString("UTF-8") } } }
                if (documents.isNotEmpty()) addProfiles(Imports.parse(documents))
            } catch (_: Exception) { message = "Could not import profile. Choose xray.json and hysteria.json, or paste the exported share links." }
        }
    }
    private val logExport by viewModels<BackendLogExport>()
    private val exportLogs = registerForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri ->
        val snapshot = logExport.snapshot
        logExport.snapshot = null
        if (uri != null) {
            if (snapshot == null) message = "The log snapshot expired. Tap Export again."
            else lifecycleScope.launch {
                try {
                    withContext(Dispatchers.IO) {
                        val logs = JSONArray(snapshot.map {
                            JSONObject().put("time", it.time).put("level", it.level).put("code", it.code).put("result", it.detail)
                        })
                        val stream = contentResolver.openOutputStream(uri) ?: error("Could not open log file.")
                        stream.use { it.write(logs.toString(2).toByteArray()) }
                    }
                } catch (cancel: kotlinx.coroutines.CancellationException) {
                    throw cancel
                } catch (_: Exception) {
                    message = "Log export failed."
                }
            }
        }
    }
    private val importSiteTunnel = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) lifecycleScope.launch {
            try {
                siteImportPreview = withContext(Dispatchers.IO) {
                    val stream = contentResolver.openInputStream(uri) ?: error("Could not open the Site Tunnel file.")
                    stream.use(SiteTunnelProfile::read)
                }
            } catch (cancel: kotlinx.coroutines.CancellationException) {
                throw cancel
            } catch (error: Exception) {
                message = if (error is IllegalArgumentException) error.message ?: "Invalid Site Tunnel rules." else "Could not read a Personal VPN Site Tunnel JSON file."
            }
        }
    }
    private val exportSiteTunnel = registerForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri ->
        if (uri != null) lifecycleScope.launch {
            try {
                val policy = Repository.config.value.sites
                withContext(Dispatchers.IO) {
                    val bytes = SiteTunnelProfile.export(policy)
                    val stream = contentResolver.openOutputStream(uri, "wt") ?: error("Could not open the export file.")
                    stream.use { it.write(bytes) }
                }
            } catch (cancel: kotlinx.coroutines.CancellationException) {
                throw cancel
            } catch (_: Exception) {
                message = "Could not export the Site Tunnel profile."
            }
        }
    }
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        manualGuidanceSeen=backgroundPreferences.manualShown()
        enableEdgeToEdge(statusBarStyle = SystemBarStyle.dark(0xFF0D1627.toInt()), navigationBarStyle = SystemBarStyle.dark(0xFF0D1627.toInt()))
        setContent { Client() }
        if (savedInstanceState == null) window.decorView.post { handle(intent) }
        if(savedInstanceState==null && BackgroundChecks.isLauncherOpen(intent.action,intent.categories,intent.flags))reviewBackground(fromLauncher=true)
    }
    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); setIntent(intent); handle(intent);if(BackgroundChecks.isLauncherOpen(intent.action,intent.categories,intent.flags))reviewBackground(fromLauncher=true) }
    private fun reviewBackground(show: Boolean = false,fromLauncher: Boolean = false) {
        backgroundRead?.cancel()
        backgroundRead=lifecycleScope.launch {
            val review=try {
                if(Repository.instrumentedDiagnostics)Repository.instrumentedBackgroundReview?:BackgroundChecks.read(this@MainActivity) else BackgroundChecks.read(this@MainActivity)
            } catch(cancel: kotlinx.coroutines.CancellationException) { throw cancel }
            catch(_: Exception) { BackgroundReview(BackgroundChecks.checks(BackgroundFacts()),0,null) }
            backgroundReview=review
            when {
                show -> { backgroundGuideAutomatic=false;manualGuidanceRequested=false;backgroundGuideRequested=true }
                fromLauncher -> {
                    backgroundGuideAutomatic=true
                    manualGuidanceRequested=review.showManualOnLaunch(manualGuidanceSeen)
                    backgroundGuideRequested=review.shouldPrompt || manualGuidanceRequested
                }
                backgroundGuideAutomatic && !review.shouldPrompt && !manualGuidanceRequested -> backgroundGuideRequested=false
            }
        }
    }
    private fun manualGuidanceShown() {
        if(manualGuidanceSeen || manualSave?.isActive==true)return
        manualSave=lifecycleScope.launch {
            if(withContext(Dispatchers.IO) { backgroundPreferences.saveManualShown(true) })manualGuidanceSeen=true
            else message="Could not remember this hint. It may appear again."
        }
    }
    internal fun backgroundReviewReadyForTest(): Boolean {
        check(Repository.instrumentedDiagnostics)
        return backgroundReview!=null && backgroundRead?.isCompleted==true
    }
    private fun openBackgroundSetting(target: SettingsTarget) {
        val intents=BackgroundChecks.intents(this,target,backgroundReview?.unusedStatus?:0)
        for(candidate in intents) {
            try { if(candidate.resolveActivity(packageManager)==null)continue;systemSettings.launch(candidate);return } catch(_:android.content.ActivityNotFoundException) { } catch(_:SecurityException) { }
        }
        message="This device did not expose a matching settings page. Open Android Settings and follow the displayed steps."
    }
    private fun handle(intent: Intent) {
        // The launcher Activity is exported; arbitrary other apps must not be
        // able to disconnect the VPN by fabricating a command Intent.
        if (intent.getStringExtra(Surfaces.CONTROL_TOKEN) != Repository.controlToken) return
        when (intent.action) { TunnelService.CONNECT -> connect(); TunnelService.CANCEL -> TunnelService.command(this,TunnelService.CANCEL); TunnelService.DISCONNECT -> TunnelService.command(this, TunnelService.DISCONNECT) }
    }
    private fun connect() {
        try { EngineConfig.validate(Repository.config.value) } catch (e: Exception) { message = e.message ?: "Import a server profile first."; return }
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) { connectAfterNotification = true; notifications.launch(Manifest.permission.POST_NOTIFICATIONS) } else consentThenConnect()
    }
    private fun consentThenConnect() { val intent = VpnService.prepare(this); if (intent == null) startTunnel() else consent.launch(intent) }
    private fun startTunnel() { TunnelService.command(this, if (Repository.state.value.active) TunnelService.RECONNECT else TunnelService.CONNECT) }
    private fun save(config: Config): Boolean = try { Repository.save(config);true } catch (_: Exception) { message = "Could not save encrypted settings. Existing settings were preserved.";false }
    private fun addProfiles(profiles: List<Profile>) { val c = Repository.config.value; val first = profiles.first(); save(c.copy(profiles = c.profiles + profiles, selected = first.id, protocol = if (first.hysteria != null) "Hysteria 2" else "REALITY")) }

    @Composable private fun Client() {
        val display=remember { getSharedPreferences("display",MODE_PRIVATE) }
        var light by remember { mutableStateOf(display.getBoolean("light",false)) }
        MaterialTheme(colorScheme = if(light) DayScheme else VpnScheme, typography = VpnTypography, shapes = Shapes(medium=RoundedCornerShape(18.dp),large=RoundedCornerShape(24.dp))) {
            val config by Repository.config.collectAsStateWithLifecycle()
            val state by Repository.state.collectAsStateWithLifecycle()
            val latencyResults by latency.results.collectAsStateWithLifecycle()
            val dirty = remember(config, state.active, state.appliedConfig) { state.active && config.fingerprint() != state.appliedConfig }
            val homeEndpoint=remember(config, state.active, state.appliedEndpoint) { state.homeEndpoint(config) }
            LaunchedEffect(config.profiles,config.protocol,homeEndpoint) {
                latency.profiles(homeEndpoint,config.profiles,config.protocol)
            }
            var page by remember { mutableStateOf("Home") }
            var latencyDetail by remember { mutableStateOf<LatencyTarget?>(null) }
            var pasted by remember { mutableStateOf(false) }
            var editing by remember { mutableStateOf<Profile?>(null) }
            var confirmProtocol by remember { mutableStateOf<String?>(null) }
            var profileOrigin by remember { mutableStateOf("Home") }
            val parent = when(page) { "Settings" -> "Home"; "Profiles" -> profileOrigin; else -> "Settings" }
            BackHandler(page != "Home") { page = parent }
            Surface(Modifier.fillMaxSize(),color=Color.Transparent,contentColor=MaterialTheme.colorScheme.onSurface) {
                Box(Modifier.fillMaxSize().background(androidx.compose.ui.graphics.Brush.verticalGradient(listOf(MaterialTheme.colorScheme.background,androidx.compose.ui.graphics.lerp(MaterialTheme.colorScheme.background, MaterialTheme.colorScheme.surface, .36f)))).systemBarsPadding().imePadding(), contentAlignment = Alignment.TopCenter) {
                    PeregrineBackground()
                    Column(Modifier.fillMaxHeight().widthIn(max = 560.dp).fillMaxWidth().padding(horizontal = 18.dp, vertical = 10.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Row(Modifier.fillMaxWidth().heightIn(min=48.dp), verticalAlignment = Alignment.CenterVertically) {
                            val nested=page!="Home" && page!="Settings"
                            if (nested) IconButton(onClick={page=parent},modifier=Modifier.size(48.dp).semantics { contentDescription="Back" }) {
                                val color=MaterialTheme.colorScheme.secondary
                                Canvas(Modifier.size(24.dp)) {
                                    val mid=Offset(size.width*.35f,size.height*.5f)
                                    for(y in listOf(.2f,.8f))
                                        drawLine(color,mid,Offset(size.width*.65f,size.height*y),2.dp.toPx(),androidx.compose.ui.graphics.StrokeCap.Round)
                                }
                            }
                            Text(page, Modifier.weight(1f), style=MaterialTheme.typography.titleLarge.copy(fontSize=21.sp),
                                textAlign=androidx.compose.ui.text.style.TextAlign.Center)
                            if(nested) Spacer(Modifier.width(48.dp))
                        }
                        Box(Modifier.weight(1f)) {
                            when (page) {
                                "Home" -> Home(config, state, dirty, homeEndpoint, latencyResults, { target -> latency.refresh(only=target) }, { profileOrigin="Home";page="Profiles" }, { protocol -> if (state.active) confirmProtocol = protocol else save(config.copy(protocol = protocol)) }, {
                                    when(connectionAction(state,dirty)) {
                                        ConnectionAction.Cancel -> TunnelService.command(this@MainActivity,TunnelService.CANCEL)
                                        ConnectionAction.Disconnect -> TunnelService.command(this@MainActivity,TunnelService.DISCONNECT)
                                        ConnectionAction.Connect,ConnectionAction.Retry,ConnectionAction.Apply -> connect()
                                        ConnectionAction.Stopping -> Unit
                                    }
                                },managedSettings={openBackgroundSetting(SettingsTarget.Vpn)})
                                "Settings" -> Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement = Arrangement.spacedBy(10.dp)) {
                                    Text("CONNECTION & ROUTING",fontSize=11.sp,color=MaterialTheme.colorScheme.onSurfaceVariant)
                                    SettingsRow("VPN configure", "Server, credentials and protocol settings") { profileOrigin="Settings";page="Profiles" }
                                    SettingsRow("App Tunnel", "Installed app rules · App exceptions win") { page = "App Tunnel" }
                                    SettingsRow("Site Tunnel", "Domain, IP and CIDR rules") { page = "Site Tunnel" }
                                    SettingsRow("Routing presets", "LAN Direct, DNS Shield and IPv6 DNS") { page="Routing presets" }
                                    SettingsRow("Inspector", "Health checks and connection events",
                                        if(state.hasError || state.hasWarning) issueColor(state) else null) { page="Inspector" }
                                    SettingsRow("Background reliability", "Battery, background access and last process exit") { reviewBackground(show=true) }
                                    SettingsRow("Android VPN settings", "Always-on and block connections without VPN") { openBackgroundSetting(SettingsTarget.Vpn) }
                                    if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(this@MainActivity, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) SettingsRow("Enable notifications", "Required to see current speed in the notification drawer") { notifications.launch(Manifest.permission.POST_NOTIFICATIONS) }
                                    Row(verticalAlignment=Alignment.CenterVertically) {
                                        Text(if(light) "Alabaster Breast" else "Night Plumage",Modifier.weight(1f))
                                        Switch(light,{ light=it; display.edit().putBoolean("light",it).apply() })
                                    }
                                    Text("Peregrine 1.0", Modifier.align(Alignment.CenterHorizontally),
                                        fontSize=12.sp,color=MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                                "Routing presets" -> Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(10.dp)) {
                                    Row(verticalAlignment=Alignment.CenterVertically) {
                                        Text("LAN Direct",Modifier.weight(1f))
                                        Switch(config.lanDirect,{ save(config.copy(lanDirect=it)) })
                                    }
                                    Text("Allow private subnets attached to this link after explicit rules. Android allows one active VPN per user.",fontSize=12.sp)
                                    Row(verticalAlignment=Alignment.CenterVertically) {
                                        Text("DNS Shield",Modifier.weight(1f))
                                        Switch(config.dnsShield,{ save(config.copy(dnsShield=it)) })
                                    }
                                    Text("Refuse DoubleClick, Google Syndication, Analytics and App Measurement in captured DNS. Bypass stays inside TUN.",fontSize=12.sp)
                                    Row(verticalAlignment = Alignment.CenterVertically) { Text("IPv6 DNS", Modifier.weight(1f)); Switch(config.ipv6Dns, { save(config.copy(ipv6Dns = it)) }) }
                                    Text("Enable IPv6 DNS only with working VPS IPv6.\nAndroid allows one VPN per user/profile.", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                                "Profiles" -> Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                        OutlinedButton(onClick = { importFiles.launch(arrayOf("application/json", "text/plain", "application/octet-stream")) }) { Text("Import files") }
                                        OutlinedButton(onClick = { pasted = true }) { Text("Paste links") }
                                        TextButton(onClick = { editing = Profile() }) { Text("Add") }
                                    }
                                    TextButton(onClick={latency.refresh()},enabled=homeEndpoint!=null,modifier=Modifier.fillMaxWidth()) { Text("Refresh Home latency")
                                    }
                                    LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) { items(config.profiles, key = { it.id }) { profile ->
                                        Card(onClick = { save(config.copy(selected = profile.id)) }, modifier = Modifier.fillMaxWidth()) {
                                            Column(Modifier.padding(14.dp)) {
                                                Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                                                    Text("${flag(profile.country)}  ${singleLineName(profile.name)}", Modifier.weight(1f),
                                                        fontWeight=FontWeight.Medium, maxLines=1, softWrap=false, overflow=TextOverflow.Ellipsis)
                                                    if (profile.id==config.selected) Text("✓")
                                                    val endpoint=remember(profile,config.protocol) { profile.latencyTarget(config.protocol) }
                                                    val measured=endpoint?.let { latencyResults[it.key] }?:LatencyResult()
                                                    TextButton(onClick={ latencyDetail=endpoint; if(measured.checked==0L) latency.refresh(endpoint) },enabled=endpoint!=null,
                                                        modifier=Modifier.width(84.dp).heightIn(min=48.dp),contentPadding=PaddingValues(2.dp)) {
                                                        HomeLine(measured.label,style=LocalTextStyle.current.copy(fontSize=12.sp),color=MaterialTheme.colorScheme.secondary)
                                                    }
                                                }
                                                Row { TextButton(onClick = { editing = profile }) { Text("Configure") }; TextButton(onClick = { if (profile.id == config.selected && state.active) message = "Disconnect before deleting the active server." else save(config.copy(profiles = config.profiles.filterNot { it.id == profile.id }, selected = config.selected.takeUnless { it == profile.id })) }) { Text("Delete") } }
                                            }
                                        }
                                    } }
                                }
                                "App Tunnel" -> AppTunnelPage(config.apps,state.active) { save(config.copy(apps = it)) }
                                "Site Tunnel" -> SiteTunnelPage(config.sites,
                                    onImport = { importSiteTunnel.launch(arrayOf("application/json", "application/octet-stream", "text/plain")) },
                                    onExport = { exportSiteTunnel.launch(SiteTunnelProfile.FILE_NAME) }
                                ) { save(Repository.config.value.copy(sites = it)) }
                                "Inspector" -> Logs {
                                    logExport.snapshot = Repository.logs.value.map { it.safe() }
                                    exportLogs.launch("personal-vpn-session.json")
                                }
                            }
                        }
                        if (page in listOf("Home","Settings","Profiles","Inspector")) {
                            val selected=when(page) { "Profiles" -> profileOrigin; "Inspector" -> "Settings"; else -> page }
                            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                                for (tab in listOf("Home","Settings")) {
                                    val current=selected==tab
                                    TextButton(onClick={page=tab},modifier=Modifier.weight(1f).heightIn(min=48.dp),
                                        shape=RoundedCornerShape(16.dp),contentPadding=PaddingValues(2.dp),
                                        colors=ButtonDefaults.textButtonColors(
                                            containerColor=if(current) MaterialTheme.colorScheme.surfaceVariant else MaterialTheme.colorScheme.surface,
                                            contentColor=if(current) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant)) {
                                        HomeLine(tab, style=LocalTextStyle.current.copy(fontSize=15.sp,
                                            fontWeight=if(current) FontWeight.SemiBold else FontWeight.Medium))
                                    }
                                }
                            }
                        }
                    }
                }
            }
            latencyDetail?.let { target ->
                VpnSheet("Server latency",{latencyDetail=null}) {
                    val sample=latencyResults[target.key] ?: LatencyResult()
                    Text(sample.label)
                    Text(sample.detail)
                    Button(onClick={latency.refresh(target)},enabled=!sample.pending) { Text("Refresh latency") }
                }
            }
            siteImportPreview?.let { policy ->
                AlertDialog(
                    onDismissRequest = { siteImportPreview = null },
                    title = { Text("Import Site Tunnel") },
                    text = { Text("${policy.rules.size} site groups · ${modeLabel(policy.mode)}\n\nReplace the current Site Tunnel rules?") },
                    dismissButton = { TextButton(onClick = { siteImportPreview = null }) { Text("Cancel") } },
                    confirmButton = { TextButton(onClick = {
                        if (save(Repository.config.value.copy(sites = policy))) {
                            siteImportPreview = null
                            page = "Site Tunnel"
                        }
                    }) { Text("Replace rules") } }
                )
            }
            message?.let { text -> AlertDialog(onDismissRequest = { message = null }, title = { Text("Personal VPN") }, text = { Text(text) }, confirmButton = { TextButton(onClick = { message = null }) { Text("OK") } }) }
            confirmProtocol?.let { protocol -> VpnSheet("Switch to $protocol?",{confirmProtocol=null}) { Text("The current connection will reconnect with the selected protocol.");Button(onClick={save(config.copy(protocol=protocol));confirmProtocol=null;startTunnel()},modifier=Modifier.fillMaxWidth()) { Text("Confirm") } } }
            if (pasted) PasteDialog({ pasted = false }) { text -> try { addProfiles(Imports.parse(listOf(text))); pasted = false } catch (e: Exception) { message = e.message ?: "Invalid profile." } }
            editing?.let { profile -> ProfileDialog(profile, { editing = null }) { changed -> val current = Repository.config.value; save(current.copy(profiles = current.profiles.filterNot { it.id == changed.id } + changed, selected = current.selected ?: changed.id)); editing = null } }
            if(backgroundGuideRequested && !state.busy)backgroundReview?.let { review ->
                BackgroundGuidance(review,backgroundGuideAutomatic,manualGuidanceRequested,{backgroundGuideRequested=false},{reviewBackground()},::openBackgroundSetting,::manualGuidanceShown)
            }
        }
    }


}

private val lineBreaks = Regex("[\r\n\u0085\u2028\u2029]+")
private fun singleLineName(name: String) = name.replace(lineBreaks, " ")

@Composable private fun ProfileSummary(name: String, dirty: Boolean, modifier: Modifier) {
    val density = LocalDensity.current
    BoxWithConstraints(modifier) {
        // Name and caption share one local type scale. A long user-supplied name
        // can elide, but it cannot take space from the flag or latency column.
        val titleSize = with(density) { minOf(16.sp.toDp(), maxWidth / 8f, 21.dp) }
        val captionSize = with(density) { minOf(11.sp.toDp(), titleSize * (11f / 16f)) }
        // Fallback fonts (e.g. Japanese) have different ascent/descent. Split
        // the parent's fixed content height so font metrics cannot move other rows.
        Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(1.dp)) {
            Box(Modifier.fillMaxWidth().weight(.59f), contentAlignment = Alignment.BottomStart) {
                Text(singleLineName(name), fontSize = with(density) { titleSize.toSp() }, lineHeight = 1.3.em,
                    maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis)
            }
            HomeLine(if (dirty) "Applied · changes pending" else "Server profiles",
                modifier = Modifier.weight(.41f), shorter = if (dirty) "Changes pending" else null, align = TextAlign.Start,
                style = MaterialTheme.typography.labelMedium.copy(fontSize = with(density) { captionSize.toSp() }),
                color = MaterialTheme.colorScheme.onSurfaceVariant, onLayout = {
                    if (Repository.instrumentedDiagnostics) {
                        instrumentedProfileText = ProfileTextLayout(it.layoutInput.text.text, density.fontScale,
                            it.lineCount, it.hasVisualOverflow || it.isLineEllipsized(0))
                    }
                })
        }
    }
}

@Composable private fun RowScope.TrafficValue(rate: String, total: String, tint: Color) {
    Column(Modifier.weight(1f)) {
        HomeLine(rate, Modifier.heightIn(max=32.dp), align=TextAlign.Start, color=tint,
            style=MaterialTheme.typography.bodyLarge.copy(fontSize=18.sp,fontFeatureSettings="tnum"))
        HomeLine(total, Modifier.heightIn(max=19.dp), align=TextAlign.Start, style=MaterialTheme.typography.labelMedium.copy(fontSize=10.sp))
    }
}

@Composable private fun Home(config: Config,state: TunnelState,dirty: Boolean,target: LatencyTarget?,latencies: Map<String,LatencyResult>,refresh: (LatencyTarget)->Unit,profiles: ()->Unit,protocol: (String)->Unit,connect: ()->Unit,managedSettings: ()->Unit) {
    var expanded by remember { mutableStateOf(false) }
    var latencyInfo by remember { mutableStateOf(false) }
    val profile=config.profiles.find { it.id==config.selected }
    val measured=target?.let { latencies[it.key] }?:LatencyResult()
    BoxWithConstraints(Modifier.fillMaxSize()) {
        // Reserve space for the card, controls and chart. Only short parents
        // need a scroll fallback, independent of the user's font setting.
        val recovery = state.active && (state.canRetry || state.hasWarning || state.hasError)
        val minHeight = 590.dp + (if (recovery) 64.dp else 0.dp)
        val compact = maxHeight < minHeight || state.detail.startsWith("Always-on")
        Column((if(compact)Modifier.fillMaxSize().verticalScroll(rememberScrollState()) else Modifier.fillMaxSize()),horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(6.dp)) {
            Card(onClick=profiles,modifier=Modifier.fillMaxWidth(),elevation=CardDefaults.cardElevation(defaultElevation=2.dp),colors=CardDefaults.cardColors(containerColor=MaterialTheme.colorScheme.surfaceContainer),border=androidx.compose.foundation.BorderStroke(1.dp,MaterialTheme.colorScheme.outlineVariant)) {
                BoxWithConstraints(Modifier.fillMaxWidth().padding(horizontal=12.dp,vertical=6.dp)) {
                    val latencyWidth = (maxWidth * .22f).coerceIn(56.dp, 84.dp)
                    val density = LocalDensity.current
                    Row(Modifier.fillMaxWidth().height(56.dp), verticalAlignment=Alignment.CenterVertically) {
                        Text(profile?.let { flag(it.country) } ?: "◎", fontSize=with(density) { 28.dp.toSp() },
                            lineHeight=1.2.em, maxLines=1, softWrap=false)
                        Spacer(Modifier.width(10.dp))
                        ProfileSummary(state.profile(config), dirty, Modifier.weight(1f).fillMaxHeight())
                        TextButton(onClick={latencyInfo=true}, enabled=target!=null,
                            modifier=Modifier.width(latencyWidth).heightIn(min=48.dp), contentPadding=PaddingValues(2.dp)) {
                            HomeLine(measured.label, style=LocalTextStyle.current.copy(fontSize=12.sp))
                        }
                        Text("›",fontSize=with(density) { 24.dp.toSp() },lineHeight=1.2.em,maxLines=1)
                    }
                }
            }
            OutlinedButton(onClick={expanded=true},modifier=Modifier.fillMaxWidth().heightIn(min=48.dp)
                .semantics { contentDescription="Choose VPN protocol" }) {
                HomeLine(state.appliedProtocol(config), Modifier.weight(1f).heightIn(max=30.dp), align=TextAlign.Start)
                Text("⌄",fontSize=with(LocalDensity.current) { 16.dp.toSp() },lineHeight=1.2.em)
            }
            Column(horizontalAlignment=Alignment.CenterHorizontally) {
                HomeLine(state.status,Modifier.heightIn(max=40.dp),style=MaterialTheme.typography.headlineSmall,color=when {
                    state.hasError || state.hasWarning -> issueColor(state)
                    state.live -> MaterialTheme.colorScheme.primary
                    state.active -> MaterialTheme.colorScheme.secondary
                    else -> MaterialTheme.colorScheme.onSurface
                })
                HomeLine(state.cause, Modifier.heightIn(max=24.dp).semantics { contentDescription="Connection cause" },
                    style=MaterialTheme.typography.labelMedium.copy(fontSize=12.sp), color=MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Box(if (compact) Modifier.fillMaxWidth().height(166.dp) else Modifier.weight(1f).fillMaxWidth()) {
                PowerButton(state,dirty,connect)
            }
            Column(horizontalAlignment=Alignment.CenterHorizontally) {
                HomeLine(if(state.live) "Exit IP: "+state.exitIp else "Exit IP: —",Modifier.heightIn(max=25.dp),style=LocalTextStyle.current.copy(fontSize=13.sp),
                    color=if(state.live) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant)
                HomeLine(when {
                    !state.active -> "Android TUN"
                    state.locks>0 -> "TUN · "+state.locks+" locked"
                    else -> "TUN · Fail-Closed"
                },Modifier.heightIn(max=21.dp),style=MaterialTheme.typography.labelMedium,color=MaterialTheme.colorScheme.onSurfaceVariant)
            }
            if(recovery) {
                val context=androidx.compose.ui.platform.LocalContext.current
                androidx.compose.foundation.lazy.LazyRow(horizontalArrangement=Arrangement.spacedBy(6.dp)) {
                    if(state.key=="Paused") item {
                        OutlinedButton(onClick={TunnelService.command(context,TunnelService.DISCONNECT)}) { Text("Disconnect") }
                    } else if(state.key=="CaptivePortal") item {
                        OutlinedButton(onClick={context.startActivity(Intent(android.provider.Settings.ACTION_WIFI_SETTINGS))}) { Text("Sign in to Wi-Fi") }
                    } else if(state.canRetry) item {
                        OutlinedButton(onClick={TunnelService.command(context,TunnelService.RECONNECT)}) { Text("Retry now") }
                    }
                    item { Diagnose() }
                }
            }
            if(state.detail.startsWith("Always-on"))OutlinedButton(onClick=managedSettings,modifier=Modifier.heightIn(min=48.dp)) { Text("Open Android VPN settings") }
            Card(Modifier.fillMaxWidth(),elevation=CardDefaults.cardElevation(defaultElevation=2.dp),border=androidx.compose.foundation.BorderStroke(1.dp,MaterialTheme.colorScheme.outlineVariant)) {
                Column(Modifier.padding(horizontal=14.dp,vertical=10.dp),verticalArrangement=Arrangement.spacedBy(4.dp)) {
                    HomeLine("TUNNEL TRAFFIC", Modifier.heightIn(max=21.dp), align=TextAlign.Start,
                        style=MaterialTheme.typography.labelMedium.copy(fontSize=10.sp),color=MaterialTheme.colorScheme.onSurfaceVariant)
                    Row(Modifier.fillMaxWidth(), horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                        TrafficValue(if(state.live) "↑ "+bytes(state.uploadRate)+"/s" else "↑ —",
                            "${bytes(state.uploaded)} sent", MaterialTheme.colorScheme.primary)
                        TrafficValue(if(state.live) "↓ "+bytes(state.downloadRate)+"/s" else "↓ —",
                            "${bytes(state.downloaded)} received", MaterialTheme.colorScheme.secondary)
                    }
                    TrafficGraph(if(state.live) state.history else emptyList())
                }
            }
        }
    }
    if(expanded) VpnSheet("VPN protocol",{expanded=false}) { listOf("REALITY","Hysteria 2").forEach { name -> OutlinedButton(onClick={expanded=false;protocol(name)},enabled=if(name=="REALITY")profile?.reality!=null else profile?.hysteria!=null,modifier=Modifier.fillMaxWidth().heightIn(min=48.dp)) { Column(Modifier.fillMaxWidth(),horizontalAlignment=Alignment.Start) { Text(name,Modifier.fillMaxWidth(),textAlign=androidx.compose.ui.text.style.TextAlign.Start);Text(if(name=="REALITY") "TLS over TCP · streams reconnect on handover" else "QUIC over UDP · requires working UDP",Modifier.fillMaxWidth(),fontSize=11.sp,textAlign=androidx.compose.ui.text.style.TextAlign.Start) } } } }
    if(latencyInfo) VpnSheet("Server latency",{latencyInfo=false}) { Text(measured.detail);Button(onClick={target?.let(refresh);latencyInfo=false},enabled=target!=null,modifier=Modifier.fillMaxWidth()) { Text("Refresh latency") } }
}
@Composable private fun SettingsRow(title: String,detail: String,issue: Color?=null,click: ()->Unit) {
    Card(onClick=click,modifier=Modifier.fillMaxWidth(),elevation=CardDefaults.cardElevation(defaultElevation=2.dp),border=androidx.compose.foundation.BorderStroke(1.dp,MaterialTheme.colorScheme.outlineVariant)) {
        Row(Modifier.fillMaxWidth().heightIn(min=64.dp).padding(horizontal=12.dp,vertical=8.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) {
            MenuIcon(title);Column(Modifier.weight(1f)) { Text(title,fontSize=16.sp);if(detail.isNotEmpty())Text(detail,fontSize=11.sp,color=MaterialTheme.colorScheme.onSurfaceVariant) }
            if(issue!=null) Box(Modifier.size(9.dp).background(issue,CircleShape).semantics { contentDescription="Connection issue" })
            Text("›",fontSize=24.sp)
        }
    }
}
@Composable private fun Diagnose() {
    var shown by remember { mutableStateOf(false) }
    val state by Repository.state.collectAsStateWithLifecycle()
    val result by Repository.diagnosis.collectAsStateWithLifecycle()
    OutlinedButton(onClick={shown=true},enabled=state.active,modifier=Modifier.heightIn(min=48.dp),contentPadding=PaddingValues(horizontal=12.dp)) { Text("Diagnose") }
    if(shown) VpnSheet("Check outside the VPN",{shown=false}) {
        Text("Cloudflare will see your real IP address. Send one HTTPS and one unencrypted HTTP request to 1.1.1.1 over this network. Your VPN rules stay in place.")
        Text("HTTP redirects can suggest a sign-in page. A timeout alone does not prove blocking.")
        if(result.isNotBlank()) Text(result)
        Button(onClick={ Repository.startDiagnosis?.invoke() },enabled=state.active && result!="Checking…") { Text("Check once") }
        if (state.status=="CaptivePortal") {
            val context=androidx.compose.ui.platform.LocalContext.current
            TextButton(onClick={context.startActivity(android.content.Intent(android.provider.Settings.ACTION_WIFI_SETTINGS))}) { Text("Sign in to Wi-Fi") }
        }
    }
}

@Composable private fun Logs(export: () -> Unit) {
    val history by Repository.logs.collectAsStateWithLifecycle()
    var showRoutes by remember { mutableStateOf(false) }
    if (showRoutes) VpnSheet("Active routes",{showRoutes=false}) {
        val snapshot by Repository.routes.collectAsStateWithLifecycle()
        if (snapshot.rows.isEmpty()) Text("No active routing plan.")
        else {
            Text("VPN link · ${snapshot.link}\nPrivate Bypass · ${snapshot.privateLink}\nLast private socket · ${snapshot.lastBinding}")
            Text("Wi-Fi · "+snapshot.wifi.replace('_',' ')+" / Mobile · "+snapshot.mobile.replace('_',' '))
            Text("Link DNS · "+snapshot.linkDns)
            Text("Applied rules. Block and TunnelOnly take priority. Android chooses the network for excluded apps.",
                style=MaterialTheme.typography.bodySmall)
            for (rule in snapshot.rows) {
                HorizontalDivider()
                Text(rule.label,maxLines=2,overflow=TextOverflow.Ellipsis)
                Text("${rule.mode} · DNS · ${rule.dns}",color=MaterialTheme.colorScheme.primary,
                    style=MaterialTheme.typography.bodySmall)
            }
        }
    }
    var problems by remember { mutableStateOf(false) }
    val logs=if(problems) history.filter { it.level!="INFO" } else history
    val list = rememberLazyListState(initialFirstVisibleItemIndex = logs.lastIndex.coerceAtLeast(0))
    val formatter = remember { SimpleDateFormat("HH:mm:ss.SSS", Locale.US) }
    Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            OutlinedButton(onClick = { Repository.clearLogs() }) { Text("Clear") }
            OutlinedButton(onClick = export) { Text("Safe export") }
            Diagnose()
        }
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),verticalAlignment=Alignment.CenterVertically) {
            FilterChip(problems,{problems=!problems},label={ Text("Issues") })
            TextButton(onClick={showRoutes=true}) { Text("Routes") }
            Spacer(Modifier.width(8.dp))
            val timings=stageTimes(history.lastOrNull { it.code=="health.trace" }?.detail.orEmpty())
            val peak=(timings.values.maxOrNull() ?: 1L).coerceAtLeast(1L)
            for(label in listOf("dns","dial","tls","ttfb","body")) {
                val ms=timings[label]
                Column(Modifier.width(56.dp).padding(horizontal=2.dp)) {
                    Text(label.uppercase(),fontSize=10.sp)
                    LinearProgressIndicator(progress={ (ms ?: 0L).toFloat()/peak },modifier=Modifier.fillMaxWidth())
                    Text(ms?.let { "$it ms" } ?: "—",fontSize=10.sp)
                }
            }
        }
        // Start at the newest event once. Appending in chronological order
        // leaves the first visible item anchored when more events arrive.
        LazyColumn(
            modifier = Modifier.weight(1f).fillMaxWidth(),
            state = list,
            verticalArrangement = Arrangement.spacedBy(8.dp, Alignment.Bottom)
        ) {
            items(logs, key = { it.sequence }) { event ->
                Column {
                    Text("${formatter.format(Date(event.time))}  ${event.level}  ${event.code}",
                        fontSize = 12.sp, color = if (event.level == "ERROR") MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary)
                    if (event.detail.isNotEmpty()) Text(event.detail, fontSize = 12.sp)
                }
            }
        }
    }
}
@Composable private fun PasteDialog(dismiss: ()->Unit,add: (String)->Unit) { var text by remember { mutableStateOf("") };VpnSheet("Import profile",dismiss) { OutlinedTextField(text,{text=it},label={Text("VLESS / Hysteria links or export JSON")},modifier=Modifier.fillMaxWidth().height(200.dp));Button(onClick={add(text)},enabled=text.isNotBlank(),modifier=Modifier.fillMaxWidth()) { Text("Import") } } }
@Composable private fun ProfileDialog(profile: Profile, dismiss: () -> Unit, save: (Profile) -> Unit) {
    var name by remember { mutableStateOf(profile.name) }; var country by remember { mutableStateOf(profile.country) }; var protocol by remember { mutableStateOf(if (profile.hysteria != null) "Hysteria 2" else "REALITY") }
    var reality by remember { mutableStateOf(profile.reality ?: "{}") }; var hysteria by remember { mutableStateOf(profile.hysteria ?: "{}") }; var error by remember { mutableStateOf("") }
    val current = JSONObject(if (protocol == "REALITY") reality else hysteria)
    fun set(field: String, value: String) { current.put(field, if (field == "port") value.toIntOrNull() ?: 0 else value); if (protocol == "REALITY") reality = current.toString() else hysteria = current.toString() }
    VpnSheet("VPN configure",dismiss) {
        OutlinedTextField(name, { name = it }, label = { Text("Profile name") }, singleLine = true)
        OutlinedTextField(country, { country = it.uppercase().take(2) }, label = { Text("Country code, e.g. JP") }, singleLine = true)
        Row { listOf("REALITY", "Hysteria 2").forEach { p -> FilterChip(protocol == p, { protocol = p }, label = { Text(p) }) } }
        Text(if (protocol == "REALITY") "TCP / REALITY · streams may reconnect after a network change." else "QUIC / UDP · may fail on networks that block UDP.", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        val fields = if (protocol == "REALITY") listOf("server" to "Server IP", "port" to "Port", "uuid" to "UUID", "sni" to "TLS server name", "publicKey" to "REALITY public key", "shortId" to "Short ID") else listOf("server" to "Server IP", "port" to "Port", "auth" to "Authentication", "sni" to "TLS server name", "pin" to "Certificate SHA-256 pin (optional for CA)", "obfs" to "Salamander password (optional)")
        for ((key, label) in fields) OutlinedTextField(current.optString(key, if (key == "port") "443" else ""), { set(key, it) }, label = { Text(label) }, singleLine = true, visualTransformation = if (key in listOf("auth", "obfs", "uuid")) PasswordVisualTransformation() else VisualTransformation.None)
        if (error.isNotEmpty()) Text(error, color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
    Button(modifier=Modifier.fillMaxWidth().heightIn(min=48.dp),onClick = { try { if (!current.has("port")) set("port", "443"); if (protocol == "Hysteria 2") { if (!current.has("pin")) set("pin", ""); if (!current.has("obfs")) set("obfs", "") }; if (protocol == "REALITY" && !current.has("shortId")) set("shortId", ""); Imports.validate(protocol, current); require(name.isNotBlank() && country.matches(Regex("[A-Z]{2}"))); save(profile.copy(name = name, country = country, reality = reality.takeIf { it != "{}" }, hysteria = hysteria.takeIf { it != "{}" })) } catch (e: Exception) { error = e.message ?: "Invalid profile." } }) { Text("Save") }
    }
}
private fun flag(country: String) = if (country.length == 2 && country.all { it in 'A'..'Z' }) country.map { String(Character.toChars(0x1F1E6 + it.code - 'A'.code)) }.joinToString("") else "◎"
internal fun modeLabel(action: Action) = if (action == Action.Disabled) "Rules off" else "${action.name} by default"
