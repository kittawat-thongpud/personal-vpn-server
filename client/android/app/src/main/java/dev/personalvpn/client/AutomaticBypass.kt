package dev.personalvpn.client

// The platform excludes UIDs. It cannot re-apply site policy, block IPv6 or
// inspect DNS on packets from an excluded UID.
internal data class BypassChoice(val target: String, val uid: Int?, val mode: BypassMode, val reason: String)
internal object AutomaticBypass {
    fun plan(config: Config, lockdown: Boolean, owner: (String) -> AppOwner?): List<BypassChoice> {
        if (config.apps.mode == Action.Disabled) return emptyList()
        val sitePolicy = config.sites.mode != Action.Disabled &&
            (config.sites.mode != Action.Bypass || config.sites.rules.any { it.action != Action.Bypass })
        return config.apps.rules.filter { it.action == Action.Bypass }.map { rule ->
            val identity = owner(rule.target)
            val reason = when {
                lockdown -> "lockdown"
                config.dnsShield -> "dns_shield"
                sitePolicy -> "site_enforcement"
                !config.ipv6Dns -> "ipv6_restriction"
                identity == null || identity.unresolved || identity.uid < 10000 -> "unverified_uid"
                identity.packages != listOf(rule.target) -> "shared_uid"
                else -> "verified_uid"
            }
            val mode = if (reason == "verified_uid") BypassMode.os_excluded else BypassMode.policy_direct
            BypassChoice(rule.target, identity?.uid, mode, reason)
        }
    }
}
