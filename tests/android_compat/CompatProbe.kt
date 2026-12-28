package dev.personalvpn.probe

import android.app.Activity
import android.app.Application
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
import org.json.JSONObject

class MiniActivity : CompatProbe()

open class CompatProbe : Activity() {
    private fun observed(block:()->String) = try { block() } catch (e:Exception) { e.javaClass.simpleName }
    private fun resolve(host:String,type:Int):String {
        val signal=CancellationSignal()
        val result=CompletableFuture<String>()
        val cb=object:DnsResolver.Callback<List<InetAddress>> {
            override fun onAnswer(answer:List<InetAddress>,rcode:Int) {
                result.complete(if(answer.isEmpty()) "empty-"+rcode else answer.joinToString(","){it.hostAddress.orEmpty()})
            }
            override fun onError(error:DnsResolver.DnsException){result.complete("error-"+error.code)}
        }
        try {
            DnsResolver.getInstance().query(null,host,type,DnsResolver.FLAG_NO_CACHE_LOOKUP or
                DnsResolver.FLAG_NO_CACHE_STORE,mainExecutor,signal,cb)
            return result.get(4,TimeUnit.SECONDS)
        } finally { signal.cancel() }
    }
    private fun login(host:String="10.0.2.2",port:Int=18181,path:String="login")=observed {
        Socket().use { socket ->
            socket.soTimeout=2200
            socket.connect(InetSocketAddress(host,port),2200)
            socket.getOutputStream().write(("GET /"+path+" HTTP/1.0\r\nHost: "+host+"\r\n\r\n").toByteArray())
            socket.getInputStream().bufferedReader().readLine().orEmpty()
        }
    }
    override fun onCreate(savedInstanceState:Bundle?) {
        super.onCreate(savedInstanceState)
        val id=checkNotNull(intent.getStringExtra("id"))
        val reuse=checkNotNull(intent.getStringExtra("warm"))
        require(listOf(id,reuse).all { it.matches(Regex("[a-z0-9-]+")) })
        val cert=java.util.Base64.getDecoder().decode(intent.getStringExtra("ca"))
        val anchor=java.security.cert.CertificateFactory.getInstance("X.509").generateCertificate(cert.inputStream())
        val store=java.security.KeyStore.getInstance(java.security.KeyStore.getDefaultType()).apply {
            load(null); setCertificateEntry("lab",anchor)
        }
        val tm=TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).apply { init(store) }
        val tls=SSLContext.getInstance("TLS").apply{ init(null,tm.trustManagers,null) }.socketFactory
        val cm=getSystemService(ConnectivityManager::class.java)
        Thread {
            val net=cm.activeNetwork
            val caps=cm.getNetworkCapabilities(net)
            val row=JSONObject().put("id",id).put("uid",android.os.Process.myUid())
                .put("process",Application.getProcessName()).put("package",packageName)
                .put("handle",net.toString()).put("captured",caps?.hasTransport(NetworkCapabilities.TRANSPORT_VPN)==true)
                .put("wifi",caps?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)==true)
                .put("cell",caps?.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)==true)
            fun fetch(server:String,nonce:String,restricted:Boolean=false) = observed {
                val part=if(restricted) "restricted/" else ""
                val c=URL("https://"+server+":18445/edge/"+part+nonce).openConnection() as HttpsURLConnection
                c.sslSocketFactory=tls
                c.connectTimeout=3000; c.readTimeout=3000
                c.instanceFollowRedirects=false;c.useCaches=false
                c.setRequestProperty("Connection","close")
                try {
                    val status=c.responseCode
                    val text=(if(status==200)c.inputStream else checkNotNull(c.errorStream)).bufferedReader().use{it.readText()}
                    check(text.startsWith(status.toString()+","))
                    text
                } finally { c.disconnect() }
            }
            fun udp(address:String,key:String)=observed {
                DatagramSocket().use { s ->
                    s.soTimeout=2100
                    val data=key.toByteArray()
                    s.send(DatagramPacket(data,data.size,InetAddress.getByName(address),19000))
                    val packet=DatagramPacket(ByteArray(144),144)
                    s.receive(packet)
                    String(packet.data,0,packet.length)
                }
            }
            if(intent.getStringExtra("suite") in listOf("iplogin","dual","renewal","handover")) {
                row.put("privateIp",login("10.203.40.5",80,id+"-private"))
                row.put("publicIp",login("198.51.100.6",80,id+"-public"))
                if(intent.getStringExtra("suite")=="handover") {
                    row.put("a",observed { resolve(id+".shop.ab.test",DnsResolver.TYPE_A) })
                    row.put("outside",fetch("198.18.0.5",id+"-outside"))
                    row.put("udp",udp("198.18.0.5",id))
                }
                if(intent.getStringExtra("suite")=="dual") {
                    row.put("outside",fetch("198.18.0.5",id+"-outside"))
                }
            } else if(id.contains("-portal-")) {
                row.put("login",login())
                if(id.endsWith("-guard")) {
                    row.put("a",observed { resolve(id+".shop.ab.test",DnsResolver.TYPE_A) })
                    row.put("aaaa",observed { resolve(id+".shop.ab.test",DnsResolver.TYPE_AAAA) })
                    row.put("ip",fetch("198.18.0.1",id+"-ip"))
                    row.put("udp",udp("198.18.0.1",id))
                    row.put("v6",fetch("[2001:db8:ab::1]",id+"-six"))
                    row.put("udp6",udp("2001:db8:ab::1",id+"-six"))
                }
            } else {
                val domain=id+".shop.ab.test"
                row.put("a",observed {resolve(domain,DnsResolver.TYPE_A)})
                row.put("aaaa",observed {resolve(domain,DnsResolver.TYPE_AAAA)})
                // Use a distinct address never returned by either resolver for the unrelated numeric control.
                val literal=if(id.contains("-siteonly")) "198.18.0.5" else "198.18.0.1"
                row.put("ip",fetch(literal,id+"-ip"))
                row.put("udp",udp(literal,id))
                row.put("named",fetch(id+"-n.shop.ab.test",id+"-n"))
                row.put("regional",fetch(id+"-s.shop.ab.test",id+"-s",true))
                if (intent.getStringExtra("suite")=="regional") {
                    for (suffix in listOf("missp","misst")) {
                        val tag=id+"-"+suffix
                        row.put(suffix,fetch(tag+".shop.ab.test",tag))
                    }
                }
                if(reuse!="none") {
                    val name="warm-"+reuse+".shop.ab.test"
                    row.put("warmHost",name)
                    row.put("warm",observed { InetAddress.getAllByName(name).filterIsInstance<Inet4Address>()
                        .first().hostAddress.orEmpty() })
                    row.put("cached",fetch(name,id+"-w"))
                }
                if(id.contains("-v6-") || id.contains("-granted")) {
                    row.put("v6",fetch("[2001:db8:ab::1]",id+"-six"))
                    row.put("udp6",udp("2001:db8:ab::1",id+"-six"))
                }
            }
            row.put("stable",cm.activeNetwork==net)
            File(filesDir,"next.json").apply {writeText(row.toString());check(renameTo(File(filesDir,"result.json")))}
            runOnUiThread { finish() }
        }.start()
    }
}
