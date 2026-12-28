package dev.personalvpn.client

import android.net.LocalServerSocket
import android.net.LocalSocket
import android.net.Network
import android.os.Process
import android.system.Os
import android.system.OsConstants
import org.json.JSONArray
import org.json.JSONObject
import java.io.Closeable
import java.io.IOException
import java.util.UUID
import kotlin.concurrent.thread

internal fun Config.hasBypass():Boolean = listOf(apps,sites).any { policy ->
    policy.mode==Action.Bypass || (policy.mode!=Action.Disabled && policy.rules.any { it.action==Action.Bypass })
}

/**
 * The core's ordinary protect() hook binds all sockets (including the VPS) to
 * the selected underlay. For private Direct destinations and web traffic
 * to explicitly bypassed IP hosts, the Android
 * protect_path hook can rebind the still-unconnected socket to Wi-Fi. No
 * listening IP port, no request payload, no DNS lookup and no UID exemption.
 */
internal class LoginBinding(private val network: () -> Network?, private val failed:(String)->Unit,
                            private val bound:(Network)->Boolean) : Closeable {
    private val name = "pvn-" + UUID.randomUUID()
    val path = "@"+name
    private val listener = LocalServerSocket(name)
    @Volatile private var stopped = false
    private var lastFailure: String? = null
    private val worker = thread(isDaemon=true, name="vpn-login-bind") {
        while (!stopped) {
            val peer = try { listener.accept() } catch (_: IOException) { break }
            try { peer.use { bind(it) } } catch (_: Exception) {
                // EOF instead of ACK makes the core abort this socket.
            }
        }
    }
    private fun bind(peer: LocalSocket) {
        val credentials = peer.peerCredentials
        if (credentials.uid != Process.myUid() || credentials.pid != Process.myPid()) return
        peer.soTimeout = 1000
        val marker = peer.inputStream.read()
        val fds = peer.ancillaryFileDescriptors ?: return
        try {
            if (stopped || marker != 1 || fds.size != 1) return
            val target = network() ?: run { report("no_link"); return }
            try {
                target.bindSocket(fds.single())
                lastFailure=null
            } catch(error:Exception) {
                // Do not ACK or fall through to another radio on bind failure.
                report("bind_failed")
                return
            }
            // Never acknowledge a stale binding across a network handover.
            if (!bound(target)) { report("stale_link"); return }
            peer.outputStream.write(1)
        } finally {
            fds.forEach { runCatching { Os.close(it) } }
        }
    }
    private fun report(reason: String) {
        if (reason != lastFailure) failed(reason)
        lastFailure=reason
    }
    override fun close() {
        stopped = true
        // A blocked accept can outlive a close from another thread.
        runCatching { Os.shutdown(listener.fileDescriptor, OsConstants.SHUT_RDWR) }
        runCatching { listener.close() }
        worker.interrupt()
    }
}

internal object LoginRoutes {
    private val privateRanges = listOf("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16","fc00::/7")

    // Narrow the original Direct rule in place. Its stricter predecessors,
    // including unresolved owners, Block and TunnelOnly, always run first.
    fun attach(content:String, path:String, sites:Policy):String {
        // A captive network can redirect between a private address and a
        // public-looking login IP. Do not extend this to subnets, domains,
        // automatic LAN routes, app bypass or the default action.
        val webHosts=if(sites.mode==Action.Disabled) emptySet() else sites.rules
            .filter { it.kind=="IP" && it.action==Action.Bypass }
            .flatMap { SiteTargets.parse(it.kind,it.target) }
            .filter { it.endsWith(if (':' in it) "/128" else "/32") }.toSet()
        val doc = JSONObject(content)
        val route = doc.getJSONObject("route")
        val rules = JSONArray()
        val privateIp = JSONObject().put("ip_cidr",JSONArray(privateRanges))
        for (r in route.getJSONArray("rules").objects()) {
            if (r.optString("outbound")=="direct") {
                val hosts=r.optJSONArray("ip_cidr").strings().filter { it in webHosts }
                if(hosts.isNotEmpty()) rules.put(JSONObject().put("ip_cidr",JSONArray(hosts))
                    .put("port",JSONArray(listOf(80,443))).put("action","route").put("outbound","wifi-private"))
                val condition = JSONObject(r.toString())
                condition.remove("outbound")
                condition.remove("action")
                rules.put(JSONObject().put("type","logical").put("mode","and")
                    .put("rules",JSONArray().put(condition).put(privateIp))
                    .put("action","route").put("outbound","wifi-private"))
            }
            rules.put(r)
        }
        if (route.optString("final")=="direct")
            rules.put(JSONObject(privateIp.toString()).put("action","route").put("outbound","wifi-private"))
        route.put("rules",rules)
        doc.getJSONArray("outbounds").put(JSONObject().put("type","direct")
            .put("tag","wifi-private").put("protect_path",path))
        return doc.toString()
    }
}
