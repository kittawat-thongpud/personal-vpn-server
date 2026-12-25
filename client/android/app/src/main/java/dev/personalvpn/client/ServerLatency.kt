package dev.personalvpn.client

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.SystemClock
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import org.json.JSONObject
import java.net.InetSocketAddress

data class LatencyTarget(val host: String,val port: Int) {
    val key: String get() = "$host:$port"
}
internal fun Profile.latencyTarget(protocol: String="REALITY"): LatencyTarget? = runCatching {
    // One TCP reachability measurement per endpoint. This is not a QUIC or VPN health check.
    val o=JSONObject((if(protocol=="REALITY") reality ?: hysteria else hysteria ?: reality) ?: error("No endpoint"))
    LatencyTarget(o.getString("server"),o.getInt("port")).also {
        val ip = requireNotNull(numeric(it.host))
        require(it.port in 1..65535 && ip.any { byte -> byte.toInt()!=0 })
        require(if (ip.size==4) (ip[0].toInt() and 240)!=224 else ip[0].toInt()!=-1)
    }
}.getOrNull()
internal data class LatencyResult(val milliseconds: Long?=null,val checked: Long=0,val pending: Boolean=false,val reason: String="Not checked",val network: String="",val finishedAt: Long=0) {
    fun remaining(now: Long, path: String): Long {
        if (network!=path || checked==0L || now<finishedAt) return 0
        return (PeregrineSpec.LATENCY_REFRESH_MS.toLong() - (now-finishedAt)).coerceAtLeast(0)
    }
    val label: String get()=milliseconds?.let { "$it ms" } ?: if(pending) "…" else if(checked==0L) "—" else if(reason=="Timeout") "Timeout" else "Unavailable"
    val detail: String get()="TCP connect · physical network\n${if(checked==0L) "Not checked" else java.text.DateFormat.getTimeInstance().format(java.util.Date(checked))}\n$reason\nTCP reachability only; Hysteria 2 uses UDP."
}

// The card describes the applied server, even while another selection is pending.
internal fun TunnelState.homeEndpoint(config: Config): LatencyTarget? {
    if (active && appliedEndpoint!=null) return appliedEndpoint
    return config.profiles.find { it.id==config.selected }?.latencyTarget(config.protocol)
}

/** Foreground only. Only the Home endpoint is scheduled. Other saved IPs require a tap. */
internal class ServerLatency(context: Context) {
    private val manager=context.getSystemService(ConnectivityManager::class.java)
    private val mutable=MutableStateFlow<Map<String,LatencyResult>>(emptyMap())
    val results=mutable.asStateFlow()
    private val workers=Semaphore(2)
    private val running=mutableMapOf<String,Job>()
    private var scope: CoroutineScope?=null
    private var timer: Job?=null
    private var selected: LatencyTarget?=null
    private var allowed=emptySet<LatencyTarget>()
    private var path: PhysicalNetwork?=null
    private var cached=emptyMap<String,LatencyResult>()
    private var callback: PhysicalNetworks?=null
    private fun cancel(key: String) {
        running.remove(key)?.cancel()
        mutable.value=mutable.value-key
    }
    fun profiles(home: LatencyTarget?, profiles: List<Profile>, protocol: String) {
        selected=home
        allowed=(profiles.mapNotNull { it.latencyTarget(protocol) }+listOfNotNull(home)).toSet()
        val keys=allowed.map { it.key }.toSet()
        (mutable.value.keys + running.keys).filterNot { it in keys }.forEach(::cancel)
        schedule()
    }
    fun start() {
        if(scope!=null) return
        val owner=CoroutineScope(SupervisorJob()+Dispatchers.Main.immediate)
        scope=owner
        val observer=PhysicalNetworks { values -> owner.launch {
            val choice=chooseNetwork(values.map { it.choice }.filterNot { it.suspended },path?.choice?.id)
            val next=values.find { it.choice.id==choice?.id }
            if (next?.choice?.path != path?.choice?.path) {
                running.keys.toList().forEach(::cancel)
                val now=SystemClock.elapsedRealtime()
                mutable.value=if(next==null) emptyMap() else cached.filter { (key,value) ->
                    allowed.any { it.key==key } && value.remaining(now,next.choice.path)>0
                }
                mutable.value.forEach { (key,result) -> expire(owner,key,result) }
                cached=emptyMap()
                path=next
                schedule()
            }
        } }
        callback=observer
        manager.registerNetworkCallback(NetworkRequest.Builder().addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)
            .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).build(),observer)
    }
    fun stop() {
        callback?.let { runCatching { manager.unregisterNetworkCallback(it) } }
        callback=null
        cached=mutable.value.filterValues { !it.pending }
        scope?.cancel();scope=null;timer=null;running.clear();path=null
        mutable.value=emptyMap()
    }
    private fun expire(owner: CoroutineScope,key: String,result: LatencyResult) {
        owner.launch {
            delay(result.remaining(SystemClock.elapsedRealtime(),result.network))
            if (key!=selected?.key && mutable.value[key]===result) mutable.value=mutable.value-key
        }
    }
    private fun schedule() {
        timer?.cancel()
        val owner=scope ?: return
        val target=selected ?: return
        val current=path ?: return
        if(target.key in running) return
        val wait=mutable.value[target.key]?.remaining(SystemClock.elapsedRealtime(),current.choice.path) ?: 0L
        timer=owner.launch {
            if(wait>0) delay(wait)
            refresh(target)
        }
    }
    fun refresh(only: LatencyTarget?=selected) {
        val target=only ?: return
        val owner=scope ?: return
        val current=path ?: return
        val key=target.key
        if(target !in allowed || key in running) return
        val previous=mutable.value[key]?.takeIf { it.remaining(SystemClock.elapsedRealtime(),current.choice.path)>0 }
        mutable.value=mutable.value+(key to (previous?:LatencyResult()).copy(pending=true))
        val job=owner.launch(start=CoroutineStart.LAZY) {
            val self=currentCoroutineContext()[Job]
            try {
                workers.withPermit {
                    var reason="TCP connected"
                    val elapsed=try {
                        val ip=resolveEndpoint(current.network,target.host)
                        runInterruptible(Dispatchers.IO) {
                            current.network.socketFactory.createSocket().use { socket ->
                                val start=SystemClock.elapsedRealtimeNanos()
                                socket.connect(InetSocketAddress(ip,target.port),PeregrineSpec.LATENCY_TIMEOUT_MS)
                                ((SystemClock.elapsedRealtimeNanos()-start)/1_000_000).coerceAtLeast(1)
                            }
                        }
                    } catch(e: CancellationException) { throw e }
                    catch(_: java.net.SocketTimeoutException) { reason="Timeout";null }
                    catch(_: Exception) { reason="TCP unavailable";null }
                    if (running[key]===self && current===path) {
                        val result=LatencyResult(elapsed,System.currentTimeMillis(),false,
                            reason,current.choice.path,SystemClock.elapsedRealtime())
                        mutable.value=mutable.value+(key to result)
                        expire(owner,key,result)
                    }
                }
            } finally {
                if (running[key]===self) {
                    running.remove(key)
                    if(target==selected && owner.isActive) schedule()
                }
            }
        }
        running[key]=job
        job.start()
    }
}
