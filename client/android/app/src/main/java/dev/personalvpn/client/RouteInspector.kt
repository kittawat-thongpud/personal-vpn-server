package dev.personalvpn.client

import org.json.JSONObject

internal data class RouteRow(val label:String,val mode:String,val dns:String)
internal data class RouteSnapshot(val rows:List<RouteRow> = emptyList(),val link:String="—",
    val privateLink:String="—",val lastBinding:String="—")

// Derive the displayed DNS choice from the active compiler output. Never keep
// its outbound credentials in a flow or export rule targets.
internal fun routeRows(config:Config, excluded:Set<String>, content:String):List<RouteRow> {
    val dns=JSONObject(content).getJSONObject("dns")
    val dnsRules=dns.optJSONArray("rules").objects()
    val fallback=if(dns.optString("final")=="direct") "Link" else "VPN"
    fun resolver(name:String):String {
        val rule=dnsRules.firstOrNull { r ->
            name in r.optJSONArray("domain").strings() ||
                r.optJSONArray("domain_suffix").strings().any { name==it || name.endsWith("."+it) }
        } ?: return fallback
        return when {
            rule.has("rcode") -> "Blocked"
            rule.optString("action")=="evaluate" -> "Link → VPN on failure"
            rule.optString("server")=="remote" -> "VPN"
            else -> "Link"
        }
    }
    return buildList {
        for (policy in listOf(config.apps,config.sites)) {
            if (policy.mode==Action.Disabled) continue
            for (rule in policy.rules) {
                val excludedApp=rule.kind=="App" && rule.target in excluded
                val mode=when {
                    excludedApp -> "os_excluded"
                    rule.action==Action.Bypass -> "policy_direct"
                    else -> rule.action.name
                }
                val resolver=when {
                    rule.kind=="IP" -> "No lookup for IP"
                    excludedApp -> "Android"
                    rule.kind=="Domain" -> SiteTargets.parse(rule.kind,rule.target).map(::resolver).distinct().joinToString(" / ")
                    else -> "$fallback default · site rules apply"
                }
                add(RouteRow(rule.displayName,mode,resolver))
            }
        }
        val default=if(config.apps.mode!=Action.Disabled)config.apps.mode else config.sites.mode
        add(RouteRow("Default",when(default) {
            Action.Bypass -> "policy_direct"
            Action.Block -> "Block"
            else -> "Tunnel"
        },fallback))
    }
}
