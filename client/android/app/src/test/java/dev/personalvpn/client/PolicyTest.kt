package dev.personalvpn.client
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class PolicyTest {
    @Test fun privateBindingOnlyRefinesAnExistingDirectDecision() {
        val p=profile()
        val c=Config(listOf(p),p.id,apps=Policy(Action.Tunnel,listOf(
            Rule("org.example.bank",Action.TunnelOnly,"App"),
            Rule("org.example.banned",Action.Block,"App"))),
            sites=Policy(Action.Tunnel,listOf(Rule("10.184.6.32,2.2.2.2",Action.Bypass,"IP"))))
        val text=EngineConfig.compile(c,"192.0.2.1")
        val amended=LoginRoutes.attach(text,"@example",c.sites)
        fun entries(body:String)=JSONObject(body).getJSONObject("route").getJSONArray("rules").objects()
        val rules=entries(amended)
        assertEquals(entries(text).map{it.toString()},rules.filter{it.optString("outbound")!="wifi-private"}.map{it.toString()})
        val at=rules.indexOfFirst{it.optString("outbound")=="wifi-private"}
        for (owner in listOf("org.example.bank","org.example.banned")) {
            val guard=rules.indexOfFirst{owner in it.optJSONArray("package_name").strings()}
            assertTrue(guard in 0 until at)
        }
        assertEquals(listOf("10.184.6.32/32","2.2.2.2/32"),rules[at].getJSONArray("ip_cidr").strings())
        assertEquals("[80,443]",rules[at].getJSONArray("port").toString())
        assertEquals("and",rules[at+1].getString("mode"))
        val conditions=rules[at+1].getJSONArray("rules").objects()
        assertEquals(listOf("10.184.6.32/32","2.2.2.2/32"),conditions.first().getJSONArray("ip_cidr").strings())
        assertFalse("0.0.0.0/0" in conditions.last().getJSONArray("ip_cidr").strings())
        assertEquals("direct",rules[at+2].getString("outbound"))
        assertEquals("No lookup for IP",routeRows(c,emptySet(),amended).first{it.mode=="policy_direct"}.dns)
    }
    @Test fun loginBindingNeverExpandsToRangesOrAppDefaults() {
        val p=profile()
        val c=Config(listOf(p),p.id,apps=Policy(Action.Bypass),sites=Policy(Action.Tunnel,listOf(
            Rule("198.51.100.0/24, 2001:db8::/32",Action.Bypass,"IP"),
            Rule("192.0.2.3",Action.Block,"IP"),
            Rule("login.example",Action.Bypass,"Domain"))))
        val amended=LoginRoutes.attach(EngineConfig.compile(c,"192.0.2.1"),"@example",c.sites)
        assertFalse(JSONObject(amended).getJSONObject("route").getJSONArray("rules").objects()
            .any { it.optString("outbound")=="wifi-private" && it.has("port") })
    }
    @Test fun protectedNamesNeverFallBackToLinkDns() {
        val p=profile()
        val c=Config(listOf(p),p.id,sites=Policy(Action.Tunnel,listOf(
            Rule("shop.example",Action.Bypass),Rule("dev.lan",Action.Bypass))))
        fun compiled(plan:Config)=EngineConfig.compile(plan,"192.0.2.1",linkDns=listOf("192.168.1.1"))
        fun evaluations(text:String)=JSONObject(text).getJSONObject("dns").getJSONArray("rules").objects()
            .filter{it.optString("action")=="evaluate"}
        val first=evaluations(compiled(c)).single()
        assertEquals(listOf("shop.example"),first.getJSONArray("domain_suffix").strings())
        assertEquals(1,first.getInt("rewrite_ttl"))
        assertTrue(first.getBoolean("disable_cache"))
        val answers=JSONObject(compiled(c)).getJSONObject("dns").getJSONArray("rules").objects()
            .filter { it.has("rewrite_ttl") }
        assertEquals(3,answers.size)
        assertTrue(answers.all { it.getInt("rewrite_ttl")==1 })
        for(plan in listOf(c.copy(dnsShield=true),c.copy(apps=Policy(Action.Tunnel,listOf(
            Rule("org.example.bank",Action.TunnelOnly,"App")))))) {
            val text=compiled(plan)
            assertTrue(evaluations(text).isEmpty())
            assertEquals("VPN",routeRows(plan,emptySet(),text).first{it.label=="shop.example"}.dns)
        }
    }
    @Test fun routingPresetsRespectExplicitDeniesAndFallBackToCapture() {
        val p=profile()
        val group=Rule("10.1.1.1,10.1.1.2",Action.Block,"IP","Protected")
        val config=Config(listOf(p),p.id,sites=Policy(Action.Tunnel,listOf(group)),lanDirect=true,dnsShield=true)
        assertEquals(config,Config.parse(config.json().toString()))
        fun compiled(c:Config)=JSONObject(EngineConfig.compile(c,"192.0.2.1",localPrefixes=listOf("10.1.1.0/24")))
        fun routes(c:Config)=compiled(c).getJSONObject("route").getJSONArray("rules").objects().filter { it.has("ip_cidr") }
        val rules=routes(config)
        assertEquals(2,rules.size)
        assertEquals("reject",rules.first().getString("action"))
        assertEquals("direct",rules.last().getString("outbound"))
        assertEquals(listOf("10.1.1.0/24"),rules.last().getJSONArray("ip_cidr").strings())
        assertEquals(1,routes(config.copy(lanDirect=false)).size)
        assertEquals(1,routes(config.copy(apps=Policy(Action.Block))).size)
        val denies=compiled(config).getJSONObject("dns").getJSONArray("rules").objects()
        assertEquals(4,denies.count { it.optString("rcode")=="REFUSED" && it.has("domain_suffix") })
    }
    @Test fun namedGroupsCompileAllMembersAndPreserveLegacySettings() {
        val p=profile()
        val groups=Policy(Action.Tunnel,listOf(Rule("2.2.2.*,10.46.136.6,2.2.2.2",Action.Bypass,"IP","Private lab"),Rule("www.google.com,www.youtube.com",Action.Block,"Domain","Web services")))
        val config=Config(listOf(p),p.id,sites=groups)
        val native=JSONObject(EngineConfig.compile(config,"192.0.2.1"))
        val rules=native.getJSONObject("route").getJSONArray("rules").objects()
        assertEquals(listOf("2.2.2.0/24","10.46.136.6/32","2.2.2.2/32"),rules.first { it.has("ip_cidr") }.getJSONArray("ip_cidr").strings())
        assertEquals(listOf("www.google.com","www.youtube.com"),rules.first { it.has("domain_suffix") }.getJSONArray("domain_suffix").strings())
        assertEquals(config,Config.parse(config.json().toString()))
        val old=Policy.parse(JSONObject("""{"mode":"Tunnel","rules":[{"target":"10.46.136.6","action":"Bypass","kind":"IP"}]}"""))
        assertEquals("10.46.136.6",old.rules.single().displayName)
        assertEquals("",old.rules.single().name)
        assertFalse(native.toString().contains("Private lab"))
        assertEquals("Example.com, www.youtube.com",SiteTargets.clean("Domain","Example.com\nexample.com;www.youtube.com"))
        assertEquals("2001:db8:0:0:0:0:0:0/64",SiteTargets.normalize("IP","2001:db8::9/64"))
        assertEquals("10.46.136.6/32",SiteTargets.normalize("IP","010.046.136.006"))
        assertEquals("10.0.0.0/8",SiteTargets.normalize("IP","10.*.*.*"))
    }
    @Test fun invalidOrDuplicateSiteMembersCannotBeSaved() {
        fun rejected(check: ()->Unit) { try { check();fail("Invalid target accepted") } catch(_: IllegalArgumentException) { } }
        listOf("2.*.3.*","256.2.2.*","1.2.3.4/33","1.2.3","::g","1.2.3.4%eth0").forEach { bad -> rejected { SiteTargets.parse("IP",bad) } }
        rejected { SiteTargets.parse("Domain","www.google.com,1.2.3.4") }
        rejected { SiteTargets.parse("Domain","https://example.com") }
        rejected { SiteTargets.parse("Domain",(0..500).joinToString(","){"site$it.example"}) }
        rejected { SiteTargets.validate(Policy(rules=listOf(Rule((0..249).joinToString(","){"first$it.example"},Action.Tunnel),Rule((0..250).joinToString(","){"second$it.example"},Action.Bypass)))) }
        rejected { SiteTargets.validate(Policy(rules=listOf(Rule("2.2.2.*",Action.Bypass,"IP"),Rule("2.2.2.1/24",Action.Tunnel,"IP")))) }
    }
    @Test fun bulkAppActionsReplaceSelectedAndPreserveOtherExceptions() {
        val original = Policy(Action.Bypass, listOf(Rule("org.example.first", Action.Tunnel, "App"), Rule("org.example.kept", Action.Block, "App")))
        val updated = AppRules.apply(original, setOf("org.example.first", "org.example.second"), Action.Block)
        assertEquals(Action.Bypass, updated.mode)
        assertEquals(3, updated.rules.size)
        assertTrue(updated.rules.all { it.action == Action.Block })
        val replaced = AppRules.apply(updated, setOf("org.example.first", "org.example.second"), Action.Bypass)
        assertEquals(3, replaced.rules.size)
        assertEquals(Action.Block, replaced.rules.single { it.target == "org.example.kept" }.action)
        val removed = AppRules.remove(replaced, setOf("org.example.first", "org.example.second"))
        assertEquals(listOf(Rule("org.example.kept", Action.Block, "App")), removed.rules)
        assertEquals(Action.Bypass, removed.mode)
        assertEquals(Action.Tunnel, original.rules.first().action)
    }
    @Test(expected = IllegalArgumentException::class) fun bulkSelectionCannotOverrideOwnControlPackage() { AppRules.apply(Policy(), setOf("org.example.app", EngineConfig.APP), Action.Block) }
    @Test(expected = IllegalArgumentException::class) fun bulkSelectionCannotStoreRulesOffAsAnAction() { AppRules.apply(Policy(), setOf("org.example.app"), Action.Disabled) }
    @Test fun androidFrameworkPackageIsAValidSystemAppException() {
        val policy = AppRules.apply(Policy(Action.Tunnel), setOf("android"), Action.Block)
        val p = profile()
        EngineConfig.compile(Config(listOf(p), p.id, apps = policy), "192.0.2.1")
        assertEquals(listOf(Rule("android", Action.Block, "App")), policy.rules)
    }
    private fun profile() = Profile(hysteria = """{"server":"192.0.2.1","port":443,"auth":"synthetic","sni":"fixture.local","pin":"${"ab".repeat(32)}","obfs":""}""")
    @Test fun appExceptionWinsSiteAndDefaults() {
        val p = profile(); val c = Config(listOf(p), p.id, apps = Policy(Action.Block, listOf(Rule("org.example.app", Action.Bypass, "App"))), sites = Policy(Action.Tunnel, listOf(Rule("example.com", Action.Tunnel))))
        val config = JSONObject(EngineConfig.compile(c, "192.0.2.1")); val rules = config.getJSONObject("route").getJSONArray("rules").objects()
        val appIndex = rules.indexOfFirst { it.optJSONArray("package_name")?.strings()?.contains("org.example.app") == true }
        val siteIndex = rules.indexOfFirst { it.has("domain_suffix") }
        assertTrue(appIndex >= 0 && appIndex < siteIndex)
        assertEquals("direct", rules[appIndex].getString("outbound"))
        assertEquals("reject", rules.last().getString("action"))
        assertEquals("ipv4_only", config.getJSONObject("dns").getString("strategy"))
    }
    @Test fun hardRulesCannotBeOverriddenByApplicationBypass() {
        for (action in listOf(Action.Block, Action.TunnelOnly)) {
            val p=profile()
            val c=Config(listOf(p),p.id,apps=Policy(Action.Block,listOf(Rule("org.example.app",Action.Bypass,"App"))),
                sites=Policy(Action.Tunnel,listOf(Rule("example.com",action))))
            val doc=JSONObject(EngineConfig.compile(c,"192.0.2.1"))
            val rules=doc.getJSONObject("route").getJSONArray("rules").objects()
            val app=rules.indexOfFirst { it.optJSONArray("package_name")?.strings()?.contains("org.example.app")==true }
            val site=rules.indexOfFirst { it.has("domain_suffix") }
            assertTrue(site>=0 && app>site)
            assertEquals("direct",rules[app].getString("outbound"))
            assertEquals("reject",rules.last().getString("action"))
            val dns=doc.getJSONObject("dns").getJSONArray("rules").getJSONObject(0)
            if (action==Action.Block) {
                assertEquals("reject",rules[site].getString("action"))
                assertEquals("REFUSED",dns.getString("rcode"))
            } else {
                assertEquals("tunnel",rules[site].getString("outbound"))
                assertEquals("remote",dns.getString("server"))
            }
        }
    }
    @Test fun rulesOffRetainsButIgnoresExceptions() {
        val p = profile(); val c = Config(listOf(p), p.id, apps = Policy(Action.Disabled, listOf(Rule("org.example.app", Action.Block, "App"))), sites = Policy(Action.Disabled, listOf(Rule("example.com", Action.Block))))
        val config = JSONObject(EngineConfig.compile(c, "192.0.2.1"))
        assertEquals(3, config.getJSONObject("route").getJSONArray("rules").length())
        assertEquals("tunnel", config.getJSONObject("route").getString("final"))
    }
    @Test fun splitDnsUsesOnlyValidatedActiveLinkAddressesAndAuthorizedSites() {
        val p=profile()
        val policy=Policy(Action.Tunnel,listOf(
            Rule("lan,local,ts.net,public.example",Action.Bypass),
            Rule("blocked.lan",Action.Block),Rule("secure.lan",Action.TunnelOnly),
            Rule("private.lan",Action.Tunnel)))
        val c=Config(listOf(p),p.id,sites=policy)
        val addresses=listOf("resolver.invalid","172.29.255.2","127.0.0.1","100.100.100.100","192.168.2.1")
        fun dns(config:Config,link:List<String> = addresses)=
            JSONObject(EngineConfig.compile(config,"192.0.2.1",linkDns=link)).getJSONObject("dns")
        fun decision(d:JSONObject,name:String):String {
            val r=d.getJSONArray("rules").objects().first { rule ->
                rule.optJSONArray("domain_suffix").strings().any { name==it || name.endsWith("."+it) } }
            return if(r.has("rcode")) r.getString("rcode") else r.getString("server")
        }
        val d=dns(c)
        for ((host,want) in mapOf("blocked.lan" to "REFUSED","secure.lan" to "remote","private.lan" to "remote",
            "printer.lan" to "lan","home.local" to "lan","box.ts.net" to "magic","public.example" to "direct"))
            assertEquals(host,want,decision(d,host))
        val servers=d.getJSONArray("servers").objects().associate { it.getString("tag") to it.getString("server") }
        assertEquals("100.100.100.100",servers["magic"])
        assertEquals("192.168.2.1",servers["lan"])
        assertEquals("REFUSED",decision(dns(c,listOf("192.168.2.1")),"box.ts.net"))
        assertEquals("REFUSED",decision(dns(c,listOf("1.1.1.1")),"home.local"))
        for (restricted in listOf(c.copy(dnsShield=true),c.copy(apps=Policy(Action.Tunnel,
            listOf(Rule("org.example.private",Action.TunnelOnly,"App")))))) {
            assertEquals("remote",decision(dns(restricted),"public.example"))
            assertEquals(1,dns(restricted).getJSONArray("servers").length())
        }
    }
    @Test fun capturedHealthDnsStaysInTheTunnelWithoutOverridingBlockOrPayloadPolicy() {
        val p=profile()
        for (instrumented in listOf(false,true)) {
            val host=if(instrumented) "fixture.local" else "api.ipify.org"
            val c=Config(listOf(p),p.id,sites=Policy(Action.Bypass,listOf(
                Rule(host,Action.Bypass),Rule("blocked.example",Action.Block))))
            val doc=JSONObject(EngineConfig.compile(c,"192.0.2.1",instrumented,listOf("192.168.2.1")))
            val dns=doc.getJSONObject("dns").getJSONArray("rules").objects()
            assertEquals("REFUSED",dns.first().getString("rcode"))
            val reserved=dns.indexOfFirst { host in it.optJSONArray("domain").strings() }
            assertTrue(reserved>0)
            assertEquals("remote",dns[reserved].getString("server"))
            assertTrue(reserved < dns.indexOfFirst { host in it.optJSONArray("domain_suffix").strings() })
            val data=doc.getJSONObject("route").getJSONArray("rules").objects()
            assertEquals("direct",data.first { host in it.optJSONArray("domain_suffix").strings() }.getString("outbound"))
        }
    }
    @Test fun fullCertificatePinIsPreserved() {
        val out = EngineConfig.outbound(profile(), "Hysteria 2", "192.0.2.1")
        assertEquals(32, java.util.Base64.getDecoder().decode(out.getJSONObject("tls").getJSONArray("certificate_sha256").getString(0)).size)
        assertFalse(out.getJSONObject("tls").optBoolean("insecure"))
    }
    @Test(expected = IllegalArgumentException::class) fun insecureWithoutPinRejected() { Imports.parse(listOf("""{"server":"192.0.2.1","auth":"secret","tls":{"sni":"fixture.local","insecure":true}}""")) }
    @Test fun importsBothVpnctlExports() {
        val p = Imports.parse(listOf("""{"server":"192.0.2.1:443","auth":"user:password","tls":{"sni":"fixture.local","insecure":true,"pinSHA256":"${"ab".repeat(32)}"}}"""))
        assertEquals("192.0.2.1", p.single().endpoint("Hysteria 2"))
        assertEquals("user:password", JSONObject(p.single().hysteria!!).getString("auth"))
    }
    @Test fun encryptedModelRoundTripPreservesRules() { val p = profile(); val c = Config(listOf(p), p.id, apps = Policy(Action.Bypass, listOf(Rule("org.example.app", Action.Block, "App")))); assertEquals(c, Config.parse(c.json().toString())) }
    @Test fun logsAreBoundedEvenWithLongMultibyteResults() { val ring = EventRing(); var records = emptyList<BackendEvent>(); repeat(2500) { records = ring.add("WARN", "backend.retry", "ผล".repeat(1000)) }; assertTrue(records.size <= 1000); assertTrue(records.sumOf { it.detail.toByteArray().size + 200 } < 1200 * 1024); ring.clear(); assertEquals(1, ring.add("INFO", "state.connected", "").size) }
}
