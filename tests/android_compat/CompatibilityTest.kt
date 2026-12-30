package dev.personalvpn.client

import android.content.Context
import android.net.*
import android.os.SystemClock
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.UiDevice
import java.io.File
import java.util.Base64
import org.json.JSONObject
import org.junit.Test
import org.junit.runner.RunWith

@Suppress("DEPRECATION")
@RunWith(AndroidJUnit4::class)
class CompatibilityTest {
    private val args get() = InstrumentationRegistry.getArguments()
    private val device get() = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
    private val context:Context get() = ApplicationProvider.getApplicationContext()
    private val cm get() = context.getSystemService(ConnectivityManager::class.java)
    private val solo = "dev.personalvpn.probe.solo"
    private val shared = "dev.personalvpn.probe"
    private val file get() = File(context.filesDir,"observations.jsonl")
    private val legacy get() = BuildConfig.VERSION_NAME=="0.9.8"
    private val hard get() = if(legacy) Action.Tunnel else Action.valueOf("TunnelOnly")
    private lateinit var profile:Profile
    private var proto="hy"
    private var mode="off"
    private val protocol get()=if(proto=="hy") "Hysteria 2" else "REALITY"
    private val current get()=Repository.state.value
    private fun sh(cmd:String)=device.executeShellCommand(cmd)
    private fun waitFor(seconds:Int,ok:()->Boolean):Boolean {
        val until=SystemClock.elapsedRealtime()+seconds*1000L
        do { if(ok())return true;Thread.sleep(240) } while(SystemClock.elapsedRealtime()<until)
        return ok()
    }
    private fun requireState(label:String,seconds:Int=35,ok:()->Boolean) {
        check(waitFor(seconds,ok)) { label+" "+network()+" "+current.status+" "+sh("cmd wifi status").take(125)+" "+
            Repository.logs.value.takeLast(10).joinToString{ it.code+ if(it.code in
                setOf("network.changed","network.selection","health.target_failed","backend.retry"))
                " "+it.detail.take(160) else "" } }
    }
    private fun link(transport:Int) = cm.allNetworks.firstOrNull { n ->
        cm.getNetworkCapabilities(n)?.let { it.hasTransport(transport) &&
            it.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN) &&
            it.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) }==true
    }
    private val wifi get()=link(NetworkCapabilities.TRANSPORT_WIFI)
    private val cell get()=link(NetworkCapabilities.TRANSPORT_CELLULAR)
    private fun cap(n:Network?,which:Int)=cm.getNetworkCapabilities(n)?.hasCapability(which)==true
    private val portal get()=cap(wifi,NetworkCapabilities.NET_CAPABILITY_CAPTIVE_PORTAL)
    private val valid get()=cap(wifi,NetworkCapabilities.NET_CAPABILITY_VALIDATED)
    private fun network()=JSONObject().put("wlan",wifi.toString()).put("mobile",cell.toString())
        .put("validated",valid).put("portal",portal)
        .put("cellValidated",cap(cell,NetworkCapabilities.NET_CAPABILITY_VALIDATED))
        .put("active",cm.activeNetwork.toString())
    private fun write(row:JSONObject) {
        val reported=Repository.logs.value.lastOrNull{it.code=="network.changed" || it.code=="network.selection"}
        // INSPECTOR
        // RADIO PROOF
        row.put("version",args.getString("refversion")).put("protocol",proto).put("status",current.status)
            .put("mode",mode).put("reported",reported?.detail.orEmpty())
            .put("ownerMiss",Repository.logs.value.count{it.code=="policy.owner_unresolved"})
            .put("snapshot",network()).put("time",SystemClock.elapsedRealtime())
        file.appendText(row.toString()+"\n")
        println("Measured "+row)
    }
    private fun control(cmd:String) {
        require(cmd.matches(Regex("[a-z]+/[a-z]+")))
        // ADB reverse is lab control only. UiDevice does not interpret shell pipelines.
        val r=java.net.Socket().use { s ->
            s.soTimeout=3000
            s.connect(java.net.InetSocketAddress("127.0.0.1",19191),3000)
            s.getOutputStream().write(("GET /"+cmd+" HTTP/1.0\r\n\r\n").toByteArray())
            s.getInputStream().bufferedReader().readLine().orEmpty()
        }
        check("204" in r) { "lab control "+cmd+" "+r.take(80) }
    }
    private fun apply(scenario:String,second:Action?=null,packageName:String=solo,pending:Boolean=false) {
        val rules=mutableListOf<Rule>()
        val noAppBypass = scenario in listOf("siteonly","fallback","numeric","ordinary")
        if(!noAppBypass)rules.add(Rule(packageName,Action.Bypass,"App"))
        if(second!=null)rules.add(Rule(if(packageName==solo) shared else shared+".alias",second,"App"))
        val sites=when(scenario) {
            "numeric" -> Policy(Action.Tunnel,listOf(Rule("10.203.40.5, 198.51.100.6",Action.Bypass,"IP")))
            "site","siteonly" -> Policy(Action.Tunnel,listOf(Rule("shop.ab.test",Action.Bypass,"Domain")))
            "exclude" -> Policy(Action.Disabled)
            else -> Policy(Action.Tunnel)
        }
        val apps=when {
            scenario=="fallback" -> Policy(Action.Bypass,rules)
            rules.isEmpty() -> Policy(Action.Disabled)
            else -> Policy(Action.Tunnel,rules)
        }
        val c=Config(listOf(profile),profile.id,protocol,apps,sites,
            scenario=="exclude" || scenario=="dual" || (pending && args.getString("suite")=="portal"))
        val active=current.active
        Repository.save(c)
        val seq=Repository.logs.value.lastOrNull()?.sequence ?: 0L
        TunnelService.command(context,if(active) TunnelService.RECONNECT else TunnelService.CONNECT)
        requireState("apply "+scenario) {
            (pending && !legacy && current.status=="CaptivePortal") ||
            (current.status=="Connected" && current.appliedConfig==c.fingerprint() && current.protocol==protocol)
        }
        mode=if(noAppBypass) scenario else if(legacy)"legacy_tun" else Repository.logs.value.last{it.code=="policy.bypass"&&it.sequence>seq}
            .detail.substringAfter("bypass_mode=").substringBefore(" ")
    }
    private fun disconnect(){
        if(current.active)TunnelService.command(context,TunnelService.DISCONNECT)
        requireState("release",20){!current.active && current.status=="Disconnected" &&
            cm.getNetworkCapabilities(cm.activeNetwork)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN)!=true}
        mode="off"
        Thread.sleep(600)
    }
    private fun probe(label:String,pkg:String=solo,mini:Boolean=false,warm:String="none") {
        val key=proto+"-"+label
        val ca=Base64.getEncoder().encodeToString(checkNotNull(Repository.instrumentedCertificate).toByteArray())
        val activity=if(mini)"MiniActivity" else "CompatProbe"
        sh("am force-stop "+pkg)
        sh("run-as "+pkg+" rm -f files/result.json")
        val flags=" --es ca "+ca+" --es id "+key+" --es warm "+if(warm=="none")warm else proto+"-"+warm
        sh("am start -W -n "+pkg+"/dev.personalvpn.probe."+activity+flags+" --es suite "+args.getString("suite"))
        var result:JSONObject?=null
        requireState("probe "+key,52) {
            val text=sh("run-as "+pkg+" cat files/result.json")
            result=runCatching{JSONObject(text)}.getOrNull()
            result!=null
        }
        val row=checkNotNull(result)
        check(row.getString("id")==key)
        val uid=row.getInt("uid")
        val members=context.packageManager.getPackagesForUid(uid).orEmpty()
        check(pkg in members)
        row.put("members",members.size)
        write(row)
    }
    private fun regional() {
        probe("v6-off")
        apply("default")
        probe("default-parent")
        probe("default-mini",mini=true)
        apply("siteonly")
        probe("siteonly")
        apply("siteonly",hard)
        probe("siteonlyguarded")
        apply("fallback")
        probe("fallback")
        apply("fallback",hard)
        probe("fallbackguarded")
        apply("site")
        probe("site-start",warm="policy")
        apply("site",Action.Tunnel)
        probe("site-ordinary",warm="policy")
        if(!legacy) {
            apply("site",hard)
            probe("site-locked",warm="policy")
        }
        probe("site-guard",shared)
        apply("site")
        probe("site-restored",warm="policy")
        apply("dual",hard)
        probe("v6-policy")
        probe("v6-guard",shared)
        apply("exclude",hard)
        probe("v6-exclude",mini=true)
        probe("exclude-guard",shared)
        apply("exclude",packageName=shared)
        probe("shared-parent",shared)
        probe("shared-mini",shared,true)
        apply("exclude",hard,shared)
        probe("conflict-mini",shared,true)
        disconnect()
        probe("released")
    }
    private fun joinWifi() {
        sh("svc wifi enable")
        if (waitFor(9){wifi!=null}) return
        val scan=sh("cmd wifi start-scan")
        Thread.sleep(2400)
        val join=sh("cmd wifi connect-network AndroidWifi open")
        println("Radio setup scan="+scan.trim()+" join="+join.trim())
    }
    private fun labReady():Boolean {
        check(!current.active)
        val n=wifi ?: return false
        val target=java.net.InetSocketAddress("198.18.0.1",18445)
        return runCatching {
            n.socketFactory.createSocket().use { it.connect(target,1250) }
            java.net.Socket(java.net.Proxy.NO_PROXY).use { it.connect(target,1250) }
        }.isSuccess
    }
    private fun cycle(ap:String) {
        check(!current.active)
        val initial=wifi
        control("set/"+ap)
        if (initial!=null && cell==null) {
            // Ask Android to re-check the same link before attempting reassociation.
            runCatching { cm.reportNetworkConnectivity(initial,!valid) }
            Thread.sleep(4500)
            if (wifi==initial && !valid && portal==(ap=="portal") && cell==null && labReady()) return
        }
        // Prepare only the disconnected fixture. Never retry a product observation.
        for (setup in 1..3) {
            sh("svc data disable")
            sh("svc wifi disable")
            requireState("wifi down"){wifi==null}
            control("set/"+ap)
            Thread.sleep(4000)
            joinWifi()
            if (waitFor(17){wifi!=null && cell==null && labReady()}) break
            println("Radio setup "+setup+" "+network()+" "+sh("cmd wifi status").take(120))
        }
        requireState("new wifi",50){wifi!=null && cell==null && (if(ap=="portal") portal else !portal)}
        Thread.sleep(3800)
        check(wifi!=null && cell==null && !valid && portal==(ap=="portal"))
    }
    private fun mobility() {
        cycle("unvalidated")
        apply("site",hard)
        probe("wifi",warm="move")
        sh("svc data enable")
        requireState("both networks",50){wifi!=null && cell!=null && current.status=="Connected"}
        Thread.sleep(1500)
        probe("both",warm="move")
        control("epoch/away")
        val start=SystemClock.elapsedRealtime()
        sh("svc wifi disable")
        requireState("cellular recovery",65){wifi==null && cell!=null && current.status=="Connected" &&
            Repository.logs.value.lastOrNull{it.code=="network.changed"}?.detail?.contains("transport=cellular;")==true}
        write(JSONObject().put("id",proto+"-cell-event").put("elapsed",SystemClock.elapsedRealtime()-start))
        probe("cell",warm="move")
        control("epoch/home")
        joinWifi()
        requireState("both after wifi",45){wifi!=null && cell!=null && current.status=="Connected"}
        Thread.sleep(1600)
        probe("bothback",warm="move")
        Thread.sleep(7000)
        probe("settled",warm="move")
        val back=SystemClock.elapsedRealtime()
        sh("svc data disable")
        requireState("wifi recovery",65){wifi!=null && cell==null && current.status=="Connected" &&
            Repository.logs.value.lastOrNull{it.code=="network.changed"}?.detail?.contains("transport=wifi;")==true}
        write(JSONObject().put("id",proto+"-wifi-event").put("elapsed",SystemClock.elapsedRealtime()-back))
        probe("back",warm="move")
        probe("back-guard",shared)
        disconnect()
    }
    private fun dual() {
        cycle("unvalidated")
        sh("svc data enable")
        requireState("control radios",50){wifi!=null && cell!=null}
        fun reference(net:Network,label:String):String {
            return try {
                net.socketFactory.createSocket().use { s ->
                    s.soTimeout=2400
                    s.connect(java.net.InetSocketAddress("10.203.40.5",80),2400)
                    s.getOutputStream().write(("GET /"+proto+"-cal-"+label+" HTTP/1.0\r\n\r\n").toByteArray())
                    s.getInputStream().bufferedReader().readLine().orEmpty()
                }
            } catch(e:Exception) { e.javaClass.simpleName }
        }
        check("200" in reference(checkNotNull(wifi),"wifi"))
        check("200" !in reference(checkNotNull(cell),"mobile"))
        for (scenario in listOf("numeric","default")) {
            sh("svc data enable")
            requireState("cell start",50){cell!=null}
            sh("svc wifi disable")
            requireState("cell alone",45){wifi==null && cell!=null}
            apply(scenario,hard)
            probe(scenario+"-cell")
            joinWifi()
            requireState("second path",45){wifi!=null && cell!=null && current.status=="Connected"}
            Thread.sleep(4800)
            probe(scenario+"-both")
            probe(scenario+"-guard",shared)
            sh("svc data disable")
            requireState("Wi-Fi alone",65){wifi!=null && cell==null && current.status=="Connected" &&
                Repository.logs.value.lastOrNull{it.code=="network.changed"}?.detail?.contains("transport=wifi;")==true}
            probe(scenario+"-wifi")
            disconnect()
        }
    }
    // Both radios stay on. Only the disposable AP changes its response.
    // The service must observe Android validation and move the existing
    // capture without Reconnect, a data toggle or a second association.
    private fun handover() {
        cycle("unvalidated")
        sh("svc data enable")
        requireState("mobile available",50){cell!=null}
        sh("svc wifi disable")
        requireState("mobile alone",45){wifi==null && cell!=null}
        apply("numeric",hard)
        val vpn=checkNotNull(cm.activeNetwork)
        val mobile=checkNotNull(cell)
        probe("start")
        control("set/portal")
        joinWifi()
        requireState("Wi-Fi sign-in while mobile is active",50) {
            wifi!=null && portal && cell==mobile && current.status=="Connected"
        }
        val initial=checkNotNull(wifi)
        probe("pending")
        probe("pending-guard",shared)
        val seq=Repository.logs.value.last().sequence
        control("set/open")
        cm.reportNetworkConnectivity(initial,true)
        requireState("validated return to original Wi-Fi",65) {
            // A successful fallback to cellular is not a verified Wi-Fi return.
            // Match the latest route and its verification, within the original deadline.
            val events = Repository.logs.value
            val route = events.lastOrNull { it.code=="network.changed" }
            val generation = route?.detail?.substringBefore(';')
            wifi==initial && cell==mobile && valid && !portal && cm.activeNetwork==vpn &&
                current.status=="Connected" && route!=null && route.sequence>seq &&
                "transport=wifi;" in route.detail && events.any {
                    it.sequence>route.sequence && it.code=="health.verified" &&
                        it.detail.substringBefore(';')==generation
                }
        }
        println("Validated Wi-Fi return $proto " + Repository.logs.value.filter {
            it.sequence>seq && it.code in setOf("network.changed","network.selection","health.target_failed","health.verified")
        }.joinToString { it.code+" "+it.detail })
        probe("returned")
        probe("returned-guard",shared)
        check(wifi==initial && cell==mobile && cm.activeNetwork==vpn)
        // REJECTED WIFI
        disconnect()
    }
    private fun iplogin() {
        for (state in listOf("unvalidated","portal")) {
            cycle(state)
            val pending=state=="portal"
            probe(state+"-off")
            apply("ordinary",pending=pending)
            probe(state+"-normal")
            disconnect()
            apply("numeric",pending=pending)
            probe(state+"-site")
            disconnect()
            apply("numeric",hard,pending=pending)
            probe(state+"-lockedsite")
            probe(state+"-guard",shared)
            disconnect()
            apply("numeric",Action.Block,pending=pending)
            probe(state+"-block",shared)
            disconnect()
            apply("default",pending=pending)
            probe(state+"-unmatched",shared)
            disconnect()
            apply("default",hard,pending=pending)
            probe(state+"-app")
            disconnect()
            probe(state+"-released")
        }
    }
    private fun signal(value:String?,failed:Boolean) {
        // TEST SIGNAL
    }
    private fun renewal() {
        cycle("unvalidated")
        sh("svc data enable")
        requireState("mobile ready",50){cell!=null}
        sh("svc wifi disable")
        requireState("cell alone",45){wifi==null && cell!=null}
        apply("numeric",hard)
        probe("pair-cell")
        control("set/portal")
        joinWifi()
        requireState("portal alongside mobile",50){wifi!=null && portal && cell!=null && current.status=="Connected"}
        probe("pair-both")
        disconnect()
        sh("svc data disable")
        cycle("unvalidated")
        val n=wifi
        apply("numeric",hard)
        val vpn=cm.activeNetwork
        val startSeq=Repository.logs.value.last().sequence
        try {
            for((indicator,state) in listOf("Portal" to "CaptivePortal","Offline" to "WaitingForInternet")) {
                val seq=Repository.logs.value.last().sequence
                signal(indicator,true)
                requireState("renewal "+state,40){ current.status==state }
                probe(indicator.lowercase()+"-login")
                probe(indicator.lowercase()+"-guard",shared)
                requireState("failed recheck",40) {
                    current.status==state && Repository.logs.value.any { it.sequence>seq && it.code=="recovery.wait_recheck" } &&
                        Repository.logs.value.lastOrNull{it.code=="health.target_failed"}?.sequence?.let { last ->
                            last>Repository.logs.value.last{it.code=="recovery.wait_recheck"}.sequence }==true
                }
                val start=SystemClock.elapsedRealtime()
                // Only grant the authenticated endpoint. The OS flag stays stale.
                signal(indicator,false)
                requireState("same Wi-Fi recovery",38){ current.status=="Connected" }
                check(wifi==n && cm.activeNetwork==vpn)
                write(JSONObject().put("id",proto+"-"+indicator.lowercase()+"-event").put("sameLink",true)
                    .put("resumed",true).put("elapsed",SystemClock.elapsedRealtime()-start))
            }
            val retrySeq=Repository.logs.value.last().sequence
            signal("Unknown",true)
            requireState("policy retained during retry",50){ Repository.logs.value.any {
                it.sequence>retrySeq && it.code=="recovery.direct_retained" } }
            if (args.getString("refversion") in setOf("1.0.5","1.0.6","1.0.7","1.0.7-rc.1","1.0.7-rc.2")) {
                val events=Repository.logs.value.filter { it.sequence>retrySeq }
                val policy=events.first { it.code=="recovery.direct_retained" }
                check("attempt=1 policy=live" in policy.detail &&
                    events.any { it.code=="recovery.fresh_stream" && it.sequence<policy.sequence }) {
                    "Sign-in must already work during the first live retry: "+policy.detail
                }
                println("First retry retained sign-in for "+proto+" "+policy.detail)
            }
            probe("retry-login")
            if (args.getString("refversion") in setOf("1.0.5","1.0.6","1.0.7","1.0.7-rc.1","1.0.7-rc.2")) {
                // Simulate a grant arriving *after* the fresh stream has failed.
                requireState("paused sign-in retry",if(args.getString("refversion") in setOf("1.0.6","1.0.7","1.0.7-rc.1","1.0.7-rc.2")) 40 else 15) {
                    Repository.logs.value.any { it.sequence>retrySeq && it.code=="recovery.direct_retained" &&
                        "attempt=2 policy=paused" in it.detail }
                }
                check(Repository.logs.value.any { it.sequence>retrySeq && it.code=="recovery.sign_in_retry_reserved" })
            }
            signal(null,false)
            requireState("retry recovery",45){current.status=="Connected"}
            check(wifi==n && cm.activeNetwork==vpn && Repository.logs.value.none{
                it.sequence>startSeq && it.code=="core.stopped" }) {
                "Renewal changed link or stopped core: "+Repository.logs.value.filter {
                    it.sequence>startSeq && (it.code.startsWith("recovery.") || it.code.startsWith("core."))
                }.joinToString { it.code }
            }
            println("Same core and TUN after late Wi-Fi renewal: "+proto)
            if (args.getString("refversion") in setOf("1.0.6","1.0.7","1.0.7-rc.1","1.0.7-rc.2")) {
                // A separate, longer outage must also survive transport
                // replacement without releasing the original OS capture.
                val lateSeq=Repository.logs.value.last().sequence
                signal("Unknown",true)
                requireState("same-link login beyond previous retry limit",205) {
                    current.status=="Reconnecting" && Repository.logs.value.any {
                        it.sequence>lateSeq && it.code=="recovery.direct_retained" &&
                            "attempt=6 policy=paused" in it.detail }
                }
                probe("late-login")
                probe("late-guard",shared)
                signal(null,false)
                requireState("silent grant after six slots",40){current.status=="Connected"}
                val events=Repository.logs.value.filter { it.sequence>lateSeq }
                check(events.any { it.code=="recovery.transport_restart" })
                check(events.count { it.code=="recovery.wake" && "trigger=timer" in it.detail }==6)
                check(cm.activeNetwork==vpn && wifi==n && events.none {
                    it.code in setOf("state.paused","capture.released","network.changed") })
                println("Six timer slots, TUN retained, login and guard checked: "+proto)
            }
        } finally { signal(null,false); disconnect() }
    }
    private fun captive() {
        cycle("portal")
        probe("portal-off")
        apply("default",hard,pending=true)
        probe("portal-bypass")
        probe("portal-guard",shared)
        val start=SystemClock.elapsedRealtime()
        control("set/open")
        val n=wifi
        runCatching { cm.reportNetworkConnectivity(n,!valid) }
        val resumed=waitFor(28){ !portal && wifi==n && current.status=="Connected" }
        write(JSONObject().put("id",proto+"-portal-event").put("elapsed",SystemClock.elapsedRealtime()-start)
            .put("sameLink",wifi==n).put("resumed",resumed))
        if(!resumed){
            sh("svc wifi disable");requireState("after grant wifi down"){wifi==null}
            Thread.sleep(3500)
            joinWifi()
            requireState("after grant reconnect",65){wifi!=null && !portal && current.status=="Connected"}
        }
        probe("granted")
        probe("granted-guard",shared)
        disconnect()
    }
    @Test fun compatibility(){
        val f=JSONObject(String(Base64.getDecoder().decode(args.getString("fixture")!!)))
        profile=Profile(name="lab",reality=f.getJSONObject("reality").toString(),
            hysteria=f.getJSONObject("hysteria").toString())
        check(BuildConfig.DEBUG && BuildConfig.VERSION_NAME==args.getString("refversion")!!.replace("phase3","1.0.3"))
        check(VpnService.prepare(context)==null)
        Repository.instrumentedCertificate=f.getString("ca")
        Repository.instrumentedDiagnostics=true
        file.writeText("")
        try {
            // The first telephony subscription may appear after the shell boot flag.
            Thread.sleep(7500)
            for (setup in 1..3) {
                sh("svc data disable")
                sh("svc wifi enable")
                if (waitFor(12){wifi!=null && cell==null && labReady()}) break
                sh("svc wifi disable")
                Thread.sleep(3500)
                joinWifi()
            }
            requireState("initial wifi",50){wifi!=null && cell==null && labReady()}
            Thread.sleep(4000)
            for(name in listOf("hy","re")){
                proto=name
                Repository.clearLogs()
                when(args.getString("suite")) {
                    "regional" -> regional()
                    "mobility" -> mobility()
                    "portal" -> captive()
                    "renewal" -> renewal()
                    "iplogin" -> iplogin()
                    "dual" -> dual()
                    "handover" -> handover()
                    else -> error("Unrecognized suite")
                }
            }
        } finally {
            if(current.active)TunnelService.command(context,TunnelService.DISCONNECT)
            Repository.instrumentedCertificate=null;Repository.instrumentedDiagnostics=false
        }
    }
}
