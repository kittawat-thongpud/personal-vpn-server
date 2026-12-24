package dev.personalvpn.client

import org.junit.Assert.*
import org.junit.Test

class AutomaticBypassTest {
    private val app = "org.sample.app"
    private val policy = Policy(Action.Tunnel,listOf(Rule(app,Action.Bypass,"App")))
    private val safe = Config(apps=policy,sites=Policy(Action.Disabled),ipv6Dns=true)
    private fun plan(c: Config=safe, lockdown: Boolean=false, owner: AppOwner?=AppOwner(12345,listOf(app))) =
        AutomaticBypass.plan(c,lockdown) { owner }.single()

    @Test fun onlyVerifiedUidCanLeaveCapture() {
        assertEquals(BypassMode.os_excluded, plan().mode)
        for (identity in listOf(null,AppOwner(12345, listOf("org.sample.other")),AppOwner(12345,listOf(app,"second")),
            AppOwner(1000,listOf(app)),AppOwner(-1,listOf(app),"unknown"))) {
            assertEquals(BypassMode.policy_direct, plan(owner=identity).mode)
        }
        assertEquals("lockdown",plan(lockdown=true).reason)
        assertEquals("dns_shield",plan(safe.copy(dnsShield=true)).reason)
        assertEquals("ipv6_restriction",plan(safe.copy(ipv6Dns=false)).reason)
        assertTrue(AutomaticBypass.plan(safe.copy(apps=policy.copy(mode=Action.Disabled)),false) { error("owner read") }.isEmpty())
    }
    @Test fun siteEnforcementOverridesExclusion() {
        for (action in listOf(Action.Block,Action.TunnelOnly,Action.Tunnel)) {
            val sites = Policy(Action.Bypass,listOf(Rule("example.test",action)))
            assertEquals("site_enforcement",plan(safe.copy(sites=sites)).reason)
        }
        assertEquals("site_enforcement",plan(safe.copy(sites=Policy(Action.Tunnel))).reason)
        assertEquals(BypassMode.os_excluded,plan(safe.copy(sites=Policy(Action.Bypass))).mode)
    }
}
