package dev.personalvpn.client

import android.net.*
import java.net.InetAddress

internal data class PhysicalLink(val interfaceName: String, val addresses: List<String>, val dns: List<String>, val routes: List<String>, val mtu: Int, val hasDefaultRoute:Boolean, val localPrefixes:List<String> = emptyList())
internal data class PhysicalNetwork(val network: Network, val capabilities: NetworkCapabilities,
    val links: PhysicalLink, val choice: NetworkChoice)
internal data class NetworkEpoch(val generation: Long = 0, val physical: PhysicalNetwork? = null,
    // Retain validation edges even when ConnectivityManager callbacks coalesce.
    val restoration: Long = 0) {
    fun retryObservation() = RetryObservation(generation, restoration)
    fun signal(failed:Boolean=false):Underlay {
        val item=physical ?: return Underlay.NoLink
        if(BuildConfig.DEBUG && Repository.instrumentedDiagnostics) {
            Repository.instrumentedUnderlay?.let { if(it!=Underlay.Offline || failed) return it }
        }
        val caps=item.capabilities
        return when {
            item.choice.suspended -> Underlay.NoLink
            caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_CAPTIVE_PORTAL) -> Underlay.Portal
            item.choice.validated -> Underlay.Validated
            // Unvalidated alone is inconclusive. Combine an actual VPN
            // failure with loss of every OS-reported default on this link.
            failed && !item.links.hasDefaultRoute -> Underlay.Offline
            else -> Underlay.Unknown
        }
    }
}

// Callback-provided snapshots avoid racing repeated synchronous CM queries.
internal class PhysicalNetworks(private val retiring:(Network)->Unit = {},
                                private val changed: (List<PhysicalNetwork>) -> Unit) : ConnectivityManager.NetworkCallback() {
    private data class Entry(val network: Network, var caps: NetworkCapabilities? = null, var links: PhysicalLink? = null)
    private val entries = mutableMapOf<Network, Entry>()
    @Synchronized override fun onAvailable(network: Network) { entries.getOrPut(network) { Entry(network) } }
    override fun onLosing(network:Network,maxMsToLive:Int) { retiring(network) }
    @Synchronized override fun onLost(network: Network) { entries.remove(network); publish() }
    @Synchronized override fun onCapabilitiesChanged(network: Network, capabilities: NetworkCapabilities) {
        val entry = entries[network] ?: return
        entry.caps = NetworkCapabilities(capabilities); publish()
    }
    @Synchronized override fun onLinkPropertiesChanged(network: Network, linkProperties: LinkProperties) {
        val entry = entries[network] ?: return
        entry.links = PhysicalLink(linkProperties.interfaceName.orEmpty(), linkProperties.linkAddresses.map { it.toString() }, linkProperties.dnsServers.mapNotNull { it.hostAddress }, linkProperties.routes.map { it.toString() }, linkProperties.mtu, linkProperties.routes.any { it.isDefaultRoute },
            linkProperties.routes.filter { route ->
                val destination=route.destination
                val raw=destination.address.address
                val ipv4=raw.size==4 && destination.address.isSiteLocalAddress &&
                    destination.prefixLength>=when (raw[0].toInt() and 255) { 10->8; 172->12; else->16 }
                val ipv6=raw.size==16 && (raw[0].toInt() and 254)==252 && destination.prefixLength>=7
                route.gateway?.isAnyLocalAddress!=false && (ipv4 || ipv6) &&
                    linkProperties.linkAddresses.any { link ->
                        val bytes=link.address.address
                        bytes.size==raw.size && link.prefixLength==destination.prefixLength &&
                            (0 until link.prefixLength).all { bit ->
                                ((bytes[bit/8].toInt() xor raw[bit/8].toInt()) and (128 shr (bit%8)))==0
                            } }
            }.map { it.destination.toString() }.distinct().sorted())
        publish()
    }
    private fun publish() {
        changed(entries.values.mapNotNull { entry ->
            val caps = entry.caps ?: return@mapNotNull null
            val links = entry.links ?: return@mapNotNull null
            if (!caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN) || !caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) || links.interfaceName.isBlank()) return@mapNotNull null
            // Sockets bind to Network, not a snapshot of every local address
            // and route. A privacy IPv6 address or an unrelated route may
            // change while the actual path and authenticated stream stay up.
            val path = physicalBinding(entry.network.toString(),links.interfaceName)
            PhysicalNetwork(entry.network, caps, links, NetworkChoice(entry.network.toString(), path,
                caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED), !caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_SUSPENDED),
                caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI), !caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED),
                links.hasDefaultRoute && links.addresses.isNotEmpty(),
                caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_CAPTIVE_PORTAL),
                caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)))
        })
    }
}

@Suppress("UNUSED_PARAMETER")
internal suspend fun resolveEndpoint(network: Network, host: String): InetAddress {
    require(numeric(host) != null) { "ActionRequired · ServerIpRequired" }
    return InetAddresses.parseNumericAddress(host)
}
