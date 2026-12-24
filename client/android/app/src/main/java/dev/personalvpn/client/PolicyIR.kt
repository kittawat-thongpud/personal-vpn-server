package dev.personalvpn.client

import java.net.InetAddress

internal data class SiteIR(val id: String, val pattern: String, val action: RouteAction)

// A domain never reaches InetAddress.getByName. IPv6 syntax is checked before parsing.
internal fun numeric(value: String): ByteArray? {
    if (':' in value && value.matches(Regex("[0-9a-fA-F:]+"))) {
        return runCatching { InetAddress.getByName(value).address }.getOrNull()?.takeIf { it.size == 16 }
    }
    val octets = value.split('.')
    if (octets.size != 4 || octets.any { it.toIntOrNull() !in 0..255 || it.toInt().toString() != it }) return null
    return octets.map { it.toInt().toByte() }.toByteArray()
}

internal data class PolicyIR(val apps: List<RouteAction>, val sites: List<SiteIR>, val appDefault: RouteAction?,
    val siteDefault: RouteAction?, val serverV6: Boolean, val shield: Boolean) {
    data class Decision(val action: RouteAction, val reason: String, val winner: String, val dns: String, val mode: BypassMode?)

    private fun match(target: String, pattern: String): Int {
        var p = pattern.lowercase().trimEnd('.')
        val ip = numeric(target)
        if (ip != null) {
            if (p.endsWith(".*")) {
                val octets = p.split('.')
                val n = octets.indexOf("*")
                require(octets.size == 4 && octets.drop(n).all { it == "*" })
                p = octets.joinToString(".") { if (it == "*") "0" else it } + "/" + (8 * n)
            }
            val parts = p.split('/')
            val network = numeric(parts[0]) ?: return -1
            if (network.size != ip.size) return -1
            if (parts.size == 1) return if (ip.contentEquals(network)) ip.size * 8 + 1 else -1
            require(parts.size == 2)
            val bits = parts[1].toInt()
            require(bits in 0..ip.size * 8)
            for (i in ip.indices) {
                val mask = (255 shl (8 - (bits - 8*i).coerceIn(0, 8))) and 255
                require(network[i].toInt() and (255 xor mask) == 0)
                if ((ip[i].toInt() xor network[i].toInt()) and mask != 0) return -1
            }
            return bits
        }
        val name = target.lowercase().trimEnd('.')
        val wildcard = p.startsWith("*.")
        p = p.removePrefix("*.")
        if (name == p) return if (wildcard) -1 else p.length * 2 + 1
        return if (name.endsWith(".$p")) p.length * 2 else -1
    }

    // Only the platform's verified owner lookup can supply these capabilities.
    fun decide(target: String, verifiedControl: Boolean = false, android: Boolean = true, uniqueOwner: Boolean = false): Decision {
        fun emit(a: RouteAction, why: String, id: String): Decision {
            val exclude = android && uniqueOwner && !shield && why == "app" && apps.size == 1 &&
                sites.all { it.action == RouteAction.Bypass } && (siteDefault == null || siteDefault == RouteAction.Bypass)
            val mode = if (a != RouteAction.Bypass) null else if (exclude) BypassMode.os_excluded else BypassMode.policy_direct
            val dns = when (a) { RouteAction.Block -> "refused"; RouteAction.Bypass -> "direct"; else -> "tunnel" }
            return Decision(a, why, id, dns, mode)
        }
        if (verifiedControl) return Decision(RouteAction.Bypass, "control", "internal", "none", BypassMode.os_excluded)
        if (!serverV6 && numeric(target)?.size == 16) return emit(RouteAction.Block, "ipv6_disabled", "server")
        val hits = sites.map { it to match(target, it.pattern) }.filter { it.second >= 0 }
            .sortedWith(compareByDescending<Pair<SiteIR,Int>> { it.second }.thenBy { it.first.action }.thenBy { it.first.id })
            .map { it.first }
        val app = apps.minOrNull()
        for (hard in listOf(RouteAction.Block, RouteAction.TunnelOnly)) {
            if (app == hard) return emit(hard, "app", "app")
            hits.firstOrNull { it.action == hard }?.let { return emit(hard, "site", it.id) }
        }
        if (app != null) return emit(app, "app", "app")
        hits.firstOrNull()?.let { return emit(it.action, "site", it.id) }
        if (appDefault != null) return emit(appDefault, "default", "app_default")
        return emit(siteDefault ?: RouteAction.Tunnel, "default", if (siteDefault != null) "site_default" else "implicit")
    }
}
