package dev.personalvpn.client

import android.net.Network
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import javax.net.ssl.SSLSocket
import javax.net.ssl.SSLSocketFactory
import kotlinx.coroutines.*
import java.io.IOException

// One consent, two requests on the elected underlay. No DNS, proxy, cookies,
// redirects, certificate exceptions or retries. Only the status is recorded.
internal class PhysicalDiagnosis(private val network:Network) : AutoCloseable {
    private val sockets=mutableSetOf<Socket>()
    private var closed=false
    @Synchronized override fun close() {
        closed=true
        sockets.forEach { runCatching { it.close() } }
        sockets.clear()
    }
    @Synchronized private fun open():Socket {
        if(closed) throw CancellationException()
        return Socket().also { sockets.add(it) }
    }
    suspend fun run():String=supervisorScope {
        val tasks=listOf(true,false).map { tls -> async(Dispatchers.IO) {
            val scope=if(tls)"physical_path" else "captive_portal"
            val value=try { "http_status="+status(tls) }
                catch(e:CancellationException){ throw e }
                catch(e:Exception){ "error="+e.javaClass.simpleName }
            ensureActive()
            Repository.log("INFO","diagnose.result","trigger=explicit_user scope="+scope+" "+value)
            (if(tls)"HTTPS" else "HTTP")+" "+value.substringAfter("=")
        } }
        val deadline=launch { delay(PeregrineSpec.PROBE_STAGE_TIMEOUT_MS.toLong());close() }
        try { tasks.awaitAll().joinToString(" · ") } finally { deadline.cancel();close() }
    }
    private fun status(tls:Boolean):Int = open().use { raw ->
        network.bindSocket(raw)
        raw.soTimeout=PeregrineSpec.PROBE_STAGE_TIMEOUT_MS
        val fixture=Repository.instrumentedCertificate?.takeIf { BuildConfig.DEBUG && Repository.instrumentedDiagnostics }
        val host=if(fixture!=null) "10.0.2.2" else "1.1.1.1"
        val port=if(fixture!=null) { if(tls)18445 else 18447 } else if(tls)443 else 80
        raw.connect(InetSocketAddress(android.net.InetAddresses.parseNumericAddress(host),port),
            PeregrineSpec.PROBE_STAGE_TIMEOUT_MS)
        val conn=if(!tls) raw else {
            val factory=fixture?.let(::fixtureTrust) ?: (SSLSocketFactory.getDefault() as SSLSocketFactory)
            (factory.createSocket(raw,host,port,true) as SSLSocket).apply {
                sslParameters=sslParameters.apply { endpointIdentificationAlgorithm="HTTPS" }
                startHandshake()
            }
        }
        conn.use { connection ->
            connection.getOutputStream().write("HEAD / HTTP/1.1\r\nHost: $host\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
            val prefix=ByteArray(13)
            java.io.DataInputStream(connection.getInputStream()).readFully(prefix)
            val line=String(prefix,Charsets.US_ASCII)
            if(!line.matches(Regex("HTTP/1\\.[01] [1-5][0-9]{2} "))) throw IOException()
            line.substring(9,12).toInt()
        }
    }
}
