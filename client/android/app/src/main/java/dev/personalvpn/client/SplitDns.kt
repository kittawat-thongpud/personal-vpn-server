package dev.personalvpn.client

import java.net.InetAddress
import org.json.JSONArray
import org.json.JSONObject

// Android's resolver may combine callers, so a site Bypass cannot override
// the DNS protection of a captured application with a stricter policy.
internal class SplitDns(config: Config, apps: List<Rule>, linkDns: List<String>) {
    private val rules = JSONArray()
    private val active = linkedMapOf<String,String>()
    private val canSplit = !config.dnsShield && apps.all { it.action == Action.Bypass }
    private val available = linkDns.filter { literal ->
        val bytes=numeric(literal) ?: return@filter false
        val addr=InetAddress.getByAddress(bytes)
        (config.ipv6Dns || bytes.size==4) && !addr.isAnyLocalAddress && !addr.isLoopbackAddress &&
            !addr.isLinkLocalAddress && !addr.isMulticastAddress && literal!="172.29.255.2" &&
            !bytes.contentEquals(numeric("fd66:706e:1::2"))
    }

    private fun server(domain: String): String? {
        val tail = domain=="ts.net" || domain.endsWith(".ts.net")
        val lan = domain=="local" || domain=="lan" || domain.endsWith(".local") || domain.endsWith(".lan")
        val address = available.firstOrNull {
            when {
                tail -> it=="100.100.100.100"
                it=="100.100.100.100" -> false
                lan -> {
                    val bytes=numeric(it)!!
                    InetAddress.getByAddress(bytes).isSiteLocalAddress ||
                        (bytes.size==16 && (bytes[0].toInt() and 0xfe)==0xfc)
                }
                else -> true
            }
        } ?: return null
        val id = if (tail) "magic" else if (lan) "lan" else "direct"
        active[id]=address
        return id
    }

    // Exact health lookups are part of the tunnel probe, including when
    // the ordinary app policy is direct. Insert after hard refusals and
    // before Bypass. This changes DNS only and never exempts app traffic.
    fun protectHealthNames(fixture: Boolean) {
        val names=if (fixture) listOf("fixture.local") else PROBE_NAMES
        rules.put(JSONObject().put("domain",JSONArray(names)).put("server","remote"))
    }

    companion object {
        val PROBE_NAMES=listOf("api.ipify.org","checkip.amazonaws.com")
        // The reverse-mapping LRU in the pinned core treats 0 as unlimited.
        // Use its smallest finite DNS lifetime and skip the resolver cache.
        const val SPLIT_TTL_SECONDS=1
    }

    fun add(domain: String, action: Action) {
        val entry=JSONObject().put("domain_suffix",JSONArray().put(domain))
        val target=when {
            action==Action.Block -> null
            action!=Action.Bypass || !canSplit -> "remote"
            else -> server(domain)
        }
        if (target=="direct" && domain.contains('.') &&
            listOf("internal","home.arpa","in-addr.arpa","ip6.arpa").none { domain==it || domain.endsWith("."+it) }) {
            // Only already-authorized public Site Bypass names can reach this
            // branch. Recover a missing local answer via the protected resolver,
            // never retry a protected name on the physical network.
            val suffix = JSONArray().put(domain)
            rules.put(JSONObject().put("domain_suffix",suffix).put("action","evaluate")
                .put("server","direct").put("timeout","1500ms").put("rewrite_ttl",SPLIT_TTL_SECONDS).put("disable_cache",true))
            for (code in listOf("NOERROR","REFUSED"))
                rules.put(JSONObject().put("domain_suffix",suffix).put("match_response",true)
                    .put("response_rcode",code).put("action","respond"))
            entry.put("server","remote")
        } else if (target==null) entry.put("action","predefined").put("rcode","REFUSED")
        else entry.put("server",target)
        // A retained Android VPN netId can outlive a change of link or policy.
        // Do not let answers from split names cross those boundaries.
        if (action==Action.Bypass && target!=null)
            entry.put("rewrite_ttl",SPLIT_TTL_SECONDS).put("disable_cache",true)
        rules.put(entry)
    }

    fun applyTo(dns: JSONObject, fallback: Action) {
        if (fallback==Action.Bypass && canSplit) {
            listOf("lan","local","ts.net").forEach { add(it,Action.Bypass) }
            server("")?.let { dns.put("final",it) }
        }
        if (rules.length()>0) dns.put("rules",rules)
        active.forEach { (tag,address) ->
            dns.getJSONArray("servers").put(JSONObject().put("type","udp").put("tag",tag).put("server",address))
        }
    }
}
