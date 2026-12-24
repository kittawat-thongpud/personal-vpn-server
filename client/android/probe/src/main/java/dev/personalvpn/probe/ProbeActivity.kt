package dev.personalvpn.probe
import android.app.Activity
import android.os.Bundle
import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import javax.net.ssl.HttpsURLConnection

class ProbeActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val udp = intent.getBooleanExtra("udp", false)
        val direct = intent.getBooleanExtra("direct", false)
        val certificatePEM = intent.getStringExtra("ca")?.let { String(java.util.Base64.getDecoder().decode(it)) } ?: error("CI certificate missing")
        Thread {
            val result = try {
                if (udp) {
                    DatagramSocket().use { socket -> socket.soTimeout = 7000; val data = "personal-vpn-udp".toByteArray(); socket.send(DatagramPacket(data, data.size, InetAddress.getByName("198.18.0.1"), 19000)); val response = DatagramPacket(ByteArray(64), 64); socket.receive(response); check(String(response.data, 0, response.length) == String(data)) }
                    JSONObject().put("success", true).put("status", 200)
                } else {
                    val sampling = intent.getBooleanExtra("sampling",false)
                    val host = if (direct) "10.0.2.2" else "fixture.local"
                    val path = if (sampling) "sample" else "generate_204"
                    val url = java.net.URL("https://$host:18445/$path")
                    val certificate = java.security.cert.CertificateFactory.getInstance("X.509").generateCertificate(certificatePEM.byteInputStream())
                    val store = java.security.KeyStore.getInstance(java.security.KeyStore.getDefaultType()).apply { load(null); setCertificateEntry("fixture", certificate) }
                    val managers = javax.net.ssl.TrustManagerFactory.getInstance(javax.net.ssl.TrustManagerFactory.getDefaultAlgorithm()).apply { init(store) }
                    val timings = org.json.JSONArray()
                    val paths = org.json.JSONArray()
                    val count = if (sampling) 20 else 1
                    var status = 0
                    repeat(count) {
                        val c = url.openConnection() as HttpsURLConnection
                        c.sslSocketFactory = javax.net.ssl.SSLContext.getInstance("TLS").apply { init(null, managers.trustManagers, null) }.socketFactory
                        c.connectTimeout = 7000; c.readTimeout = 7000; c.useCaches = false
                        c.instanceFollowRedirects = false
                        val started = android.os.SystemClock.elapsedRealtimeNanos()
                        try {
                            status = c.responseCode
                            timings.put((android.os.SystemClock.elapsedRealtimeNanos()-started)/1000)
                            if (sampling) {
                                check(status == 204)
                                paths.put(checkNotNull(c.getHeaderField("X-Pvn-Path")))
                            }
                        } finally { c.disconnect() }
                    }
                    JSONObject().put("success", status == 204).put("status", status).put("us",timings).put("paths",paths)
                }
            } catch (e: Exception) { JSONObject().put("success", false).put("error", e.javaClass.simpleName) }
            if (packageName.endsWith(".solo")) {
                val mgr=getSystemService(android.net.ConnectivityManager::class.java)
                val capabilities=checkNotNull(mgr.getNetworkCapabilities(mgr.activeNetwork))
                result.put("captured",capabilities.hasTransport(android.net.NetworkCapabilities.TRANSPORT_VPN))
            }
            java.io.File(filesDir, "result.json").writeText(result.toString())
            runOnUiThread { finish() }
        }.start()
    }
}
