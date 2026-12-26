package dev.personalvpn.probe

import android.app.Activity
import android.net.ConnectivityManager
import android.net.DnsResolver
import android.net.NetworkCapabilities
import android.os.Bundle
import android.os.CancellationSignal
import java.io.File
import java.net.*
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import javax.net.ssl.*
import org.json.JSONArray
import org.json.JSONObject

// Runs outside the VPN UID. Never bind a socket, select a Network or supply
// a custom resolver. The device and the actual VpnService own all routing.
class ProbeActivity : Activity() {
    private fun query(host: String, type: Int): String {
        val signal = CancellationSignal()
        val result = CompletableFuture<String>()
        val cb = object : DnsResolver.Callback<List<InetAddress>> {
            override fun onAnswer(answer: List<InetAddress>, rcode: Int) {
                result.complete(if (answer.isEmpty()) "empty-$rcode" else answer.joinToString(",") { it.hostAddress.orEmpty() })
            }
            override fun onError(error: DnsResolver.DnsException) { result.complete("error-" + error.code) }
        }
        return try {
            DnsResolver.getInstance().query(null, host, type, DnsResolver.FLAG_NO_CACHE_LOOKUP or
                DnsResolver.FLAG_NO_CACHE_STORE, mainExecutor, signal, cb)
            result.get(5, TimeUnit.SECONDS)
        } finally { signal.cancel() }
    }
    private fun observed(block: () -> String) = try { block() } catch (e:Exception) { e.javaClass.simpleName }
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val id = checkNotNull(intent.getStringExtra("id"))
        require(id.matches(Regex("[a-z0-9-]+")))
        val cert = java.util.Base64.getDecoder().decode(intent.getStringExtra("ca"))
        val anchor = java.security.cert.CertificateFactory.getInstance("X.509").generateCertificate(cert.inputStream())
        val store = java.security.KeyStore.getInstance(java.security.KeyStore.getDefaultType()).apply {
            load(null); setCertificateEntry("lab", anchor)
        }
        val tm = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).apply { init(store) }
        val tls = SSLContext.getInstance("TLS").apply { init(null, tm.trustManagers, null) }.socketFactory
        val cm = getSystemService(ConnectivityManager::class.java)
        Thread {
            val rows = JSONArray()
            repeat(3) { index ->
                val key = id + "-" + index
                val host = key + ".shop.ab.test"
                val network = checkNotNull(cm.activeNetwork)
                val caps = checkNotNull(cm.getNetworkCapabilities(network))
                val row = JSONObject().put("key", key)
                    .put("uid", android.os.Process.myUid())
                    .put("captured", caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN))
                    .put("wifi", caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI))
                    .put("a", observed { query(host, DnsResolver.TYPE_A) })
                    .put("aaaa", observed { query(host, DnsResolver.TYPE_AAAA) })
                // Independent IP control even on DNS failure. Both resolvers
                // return this same A record. Origin markers come from Linux.
                fun fetch(server: String, nonce: String) = observed {
                    val c = URL("https://" + server + ":18445/r/" + nonce).openConnection() as HttpsURLConnection
                    c.sslSocketFactory = tls
                    c.connectTimeout = 4000; c.readTimeout = 4000
                    c.instanceFollowRedirects = false; c.useCaches = false
                    c.setRequestProperty("Connection", "close")
                    try { c.inputStream.bufferedReader().use { it.readText() } } finally { c.disconnect() }
                }
                row.put("https", fetch("198.18.0.1", key))
                // Also test the ordinary app resolver and TLS with a different,
                // never-before-seen hostname. No explicit DnsResolver here.
                row.put("named", fetch(key+"-n.shop.ab.test", key+"-n"))
                row.put("udp", observed {
                    DatagramSocket().use { s ->
                        s.soTimeout = 3000
                        val data = key.toByteArray()
                        s.send(DatagramPacket(data,data.size,InetAddress.getByName("198.18.0.1"),19000))
                        val packet = DatagramPacket(ByteArray(144),144)
                        s.receive(packet)
                        String(packet.data,0,packet.length)
                    }
                })
                row.put("stable", cm.activeNetwork == network)
                rows.put(row)
            }
            File(filesDir,"next.json").apply {
                writeText(rows.toString())
                check(renameTo(File(filesDir,"result.json")))
            }
            runOnUiThread { finish() }
        }.start()
    }
}
