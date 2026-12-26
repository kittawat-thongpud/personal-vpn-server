package dev.personalvpn.client

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.VpnService
import android.os.SystemClock
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.UiDevice
import java.io.File
import java.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class BypassTest {
    private val args get() = InstrumentationRegistry.getArguments()
    private val device get() = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
    private val context: Context get() = ApplicationProvider.getApplicationContext()
    private val cm get() = context.getSystemService(ConnectivityManager::class.java)
    private val solo = "dev.personalvpn.probe.solo"
    private val second = "dev.personalvpn.probe"
    private val file get() = File(context.filesDir,"observations.jsonl")
    private val legacy get() = BuildConfig.VERSION_NAME == "0.9.8"

    private fun waitUntil(label:String, seconds:Int, done:()->Boolean) {
        val end = SystemClock.elapsedRealtime() + 1000L * seconds
        while(SystemClock.elapsedRealtime() < end) {
            if(done()) return
            Thread.sleep(180)
        }
        error(label + " state=" + Repository.state.value.status + " events=" +
            Repository.logs.value.takeLast(12).joinToString { it.code + if (it.code in
                listOf("network.changed","health.target_failed","policy.bypass","backend.retry"))
                " " + it.detail.take(200) else "" })
    }

    private fun measure(id:String, role:String, mode:String, on:Boolean) {
        val pkg = if(role=="app") solo else second
        val prefix = id + "-" + role
        val ca = Base64.getEncoder().encodeToString(checkNotNull(Repository.instrumentedCertificate).toByteArray())
        device.executeShellCommand("am force-stop " + pkg)
        device.executeShellCommand("run-as " + pkg + " rm -f files/result.json")
        device.executeShellCommand("am start -W -n " + pkg +
            "/dev.personalvpn.probe.ProbeActivity --es ca " + ca + " --es id " + prefix)
        var rows: JSONArray? = null
        waitUntil(prefix + " probe", 80) {
            val text = device.executeShellCommand("run-as " + pkg + " cat files/result.json")
            rows = runCatching { JSONArray(text) }.getOrNull()
            rows != null
        }
        val samples = checkNotNull(rows)
        check(samples.length()==3)
        for (i in 0 until samples.length()) {
            val sample = samples.getJSONObject(i)
            check(sample.getString("key")==prefix+"-"+i)
            sample.put("case", id).put("role", role).put("mode", mode)
                .put("version",args.getString("refversion")).put("status",Repository.state.value.status)
            file.appendText(sample.toString()+"\n")
        }
        println("Measured " + prefix + " " + mode + " " + samples.getJSONObject(0))
        if(on) check(Repository.state.value.status=="Connected")
    }

    @Test fun routeAndDns() {
        val f = JSONObject(String(Base64.getDecoder().decode(args.getString("fixture")!!)))
        val p = Profile(name="lab",reality=f.getJSONObject("reality").toString(),
            hysteria=f.getJSONObject("hysteria").toString())
        check(BuildConfig.DEBUG && BuildConfig.VERSION_NAME == args.getString("refversion")!!.replace("phase3","1.0.3"))
        check(VpnService.prepare(context)==null)
        Repository.instrumentedCertificate=f.getString("ca")
        Repository.instrumentedDiagnostics=true
        file.writeText("")
        fun onWifi() = cm.getNetworkCapabilities(cm.activeNetwork)?.let {
            it.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) && !it.hasTransport(NetworkCapabilities.TRANSPORT_VPN)
        } == true
        try {
            waitUntil("physical Wi-Fi",50) { onWifi() }
            measure("before","app","off",false)
            var active=false
            for ((proto, protocol) in listOf("hy" to "Hysteria 2", "re" to "REALITY")) {
                for (scenario in listOf("default","site","exclude")) {
                    val cases = mutableListOf("none","ordinary")
                    if(!legacy) cases.add("locked")
                    if(scenario=="site") cases.add("restored")
                    for(other in cases) {
                        val id = proto + "-" + scenario + "-" + other
                        val rules=mutableListOf(Rule(solo,Action.Bypass,"App"))
                        if(other=="ordinary") rules.add(Rule(second,Action.Tunnel,"App"))
                        if(other=="locked") rules.add(Rule(second,Action.valueOf("TunnelOnly"),"App"))
                        val sites=when(scenario) {
                            "exclude" -> Policy(Action.Disabled)
                            "site" -> Policy(Action.Tunnel,listOf(Rule("shop.ab.test",Action.Bypass,"Domain")))
                            else -> Policy(Action.Tunnel)
                        }
                        val c=Config(listOf(p),p.id,protocol,Policy(Action.Tunnel,rules),sites,scenario=="exclude")
                        Repository.clearLogs()
                        Repository.save(c)
                        TunnelService.command(context, if(active) TunnelService.RECONNECT else TunnelService.CONNECT)
                        active=true
                        waitUntil(id+" verified fingerprint",35) {
                            val s=Repository.state.value
                            s.status=="Connected" && s.appliedConfig==c.fingerprint() && s.protocol==protocol
                        }
                        val mode=if(legacy) "legacy_tun" else {
                            val msg=Repository.logs.value.last { it.code=="policy.bypass" }.detail
                            println(id + " " + msg)
                            msg.substringAfter("bypass_mode=").substringBefore(" ")
                        }
                        measure(id,"app",mode,true)
                        if(rules.size==2) measure(id,"guard",other,true)
                    }
                }
            }
            TunnelService.command(context,TunnelService.DISCONNECT)
            waitUntil("release Wi-Fi",25) { !Repository.state.value.active && onWifi() }
            measure("after","app","off",false)
        } finally {
            if(Repository.state.value.active) TunnelService.command(context,TunnelService.DISCONNECT)
            Repository.instrumentedCertificate=null
            Repository.instrumentedDiagnostics=false
        }
    }
}
