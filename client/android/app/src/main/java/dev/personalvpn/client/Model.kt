package dev.personalvpn.client

import org.json.JSONArray
import org.json.JSONObject
import java.net.URI
import java.net.URLDecoder
import java.util.Base64
import java.util.UUID

enum class Action { Tunnel, Bypass, Block, Disabled, TunnelOnly }
data class Rule(val target: String, val action: Action, val kind: String = "Domain", val name: String = "") {
    val displayName: String get()=name.ifBlank { target }
    fun json() = JSONObject().put("target", target).put("action", action.name).put("kind", kind).put("name",name)
}
data class Policy(val mode: Action = Action.Disabled, val rules: List<Rule> = emptyList()) {
    fun json() = JSONObject().put("mode", mode.name).put("rules", JSONArray(rules.map { it.json() }))
    companion object {
        fun parse(o: JSONObject?) = if (o == null) Policy() else Policy(Action.valueOf(o.getString("mode")), o.optJSONArray("rules").objects().map { Rule(it.getString("target"), Action.valueOf(it.getString("action")), it.optString("kind", "Domain"),it.optString("name","")) })
    }
}

object AppRules {
    fun validPackage(value: String) = value == "android" || value.matches(Regex("[A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z0-9_]+)+"))
    fun apply(policy: Policy, packages: Set<String>, action: Action): Policy {
        require(action != Action.Disabled)
        require(packages.all { it != EngineConfig.APP && validPackage(it) })
        val combined = policy.rules.associateBy { it.target }.toMutableMap()
        packages.sorted().forEach { combined[it] = Rule(it, action, "App") }
        return policy.copy(rules = combined.values.toList())
    }
    fun remove(policy: Policy, packages: Set<String>) = policy.copy(rules = policy.rules.filterNot { it.target in packages })
}
data class Profile(val id: String = UUID.randomUUID().toString(), val name: String = "My server", val country: String = "JP", val reality: String? = null, val hysteria: String? = null) {
    fun json() = JSONObject().put("id", id).put("name", name).put("country", country).put("reality", reality).put("hysteria", hysteria)
    fun endpoint(protocol: String): String = if (protocol == "REALITY") JSONObject(reality!!).getString("server") else JSONObject(hysteria!!).getString("server")
    companion object { fun parse(o: JSONObject) = Profile(o.getString("id"), o.getString("name"), o.optString("country", "JP"), o.optString("reality").takeIf { it.isNotBlank() && it != "null" }, o.optString("hysteria").takeIf { it.isNotBlank() && it != "null" }) }
}
data class Config(val profiles: List<Profile> = emptyList(), val selected: String? = null, val protocol: String = "Hysteria 2", val apps: Policy = Policy(), val sites: Policy = Policy(Action.Tunnel), val ipv6Dns: Boolean = false, val dnsShield: Boolean = false, val lanDirect:Boolean=false) {
    fun fingerprint(): String = java.util.Base64.getEncoder().encodeToString(java.security.MessageDigest.getInstance("SHA-256").digest(json().toString().toByteArray(Charsets.UTF_8)))
    fun selectedProfile() = profiles.find { it.id == selected } ?: error("Import and select a server profile first.")
    fun json() = JSONObject().put("profiles", JSONArray(profiles.map { it.json() })).put("selected", selected).put("protocol", protocol).put("apps", apps.json()).put("sites", sites.json()).put("ipv6Dns", ipv6Dns).put("dnsShield",dnsShield).put("lanDirect",lanDirect)
    companion object { fun parse(text: String): Config { val o = JSONObject(text); return Config(o.optJSONArray("profiles").objects().map(Profile::parse), o.optString("selected").takeIf { it.isNotBlank() && it != "null" }, o.optString("protocol", "Hysteria 2"), Policy.parse(o.optJSONObject("apps")), Policy.parse(o.optJSONObject("sites")), o.optBoolean("ipv6Dns"),o.optBoolean("dnsShield"),o.optBoolean("lanDirect")) } }
}
fun JSONArray?.objects(): List<JSONObject> = if (this == null) emptyList() else (0 until length()).map { getJSONObject(it) }
fun JSONArray?.strings(): List<String> = if (this == null) emptyList() else (0 until length()).map { getString(it) }

object Imports {
    private fun schema(version: Any?, name: Any?) {
        require(version == PeregrineSpec.SCHEMA_VERSION && name == PeregrineSpec.CODENAME) { "Unsupported profile schema." }
    }
    private fun query(uri: URI) = (uri.rawQuery ?: "").split('&').filter { it.contains('=') }.associate { val parts = it.split('=', limit = 2); URLDecoder.decode(parts[0], "UTF-8") to URLDecoder.decode(parts[1], "UTF-8") }
    fun parse(documents: List<String>): List<Profile> {
        require(documents.sumOf { it.length } <= 512 * 1024) { "Profile input is too large." }
        val profiles = linkedMapOf<String, Profile>()
        fun add(protocol: String, o: JSONObject) {
            validate(protocol, o)
            val server = o.getString("server")
            val key = server.lowercase()
            val previous = profiles[key] ?: Profile(name = server)
            profiles[key] = if (protocol == "REALITY") previous.copy(reality = o.toString()) else previous.copy(hysteria = o.toString())
        }
        for (document in documents) {
            val text = document.trim()
            if (text.startsWith("{")) {
                val o = JSONObject(text)
                if (o.has("schema_version") || o.has("server_codename")) schema(o.opt("schema_version"), o.opt("server_codename"))
                when {
                    o.has("outbounds") -> {
                        val out = o.getJSONArray("outbounds").objects().first { it.optString("protocol") == "vless" }
                        val stream = out.getJSONObject("streamSettings")
                        require(stream.getString("security") == "reality" && stream.getString("network") in listOf("raw","tcp"))
                        require(out.getJSONObject("settings").getJSONArray("vnext").length() == 1)
                        val server = out.getJSONObject("settings").getJSONArray("vnext").getJSONObject(0)
                        val user = server.getJSONArray("users").getJSONObject(0)
                        val tls = out.getJSONObject("streamSettings").getJSONObject("realitySettings")
                        add("REALITY", JSONObject().put("server", server.getString("address")).put("port", server.getInt("port")).put("uuid", user.getString("id")).put("sni", tls.getString("serverName")).put("publicKey", tls.optString("publicKey").ifBlank { tls.getString("password") }).put("shortId", tls.getString("shortId")))
                    }
                    o.has("auth") && o.has("tls") -> {
                        val authority = URI("hysteria2://${o.getString("server")}")
                        require(authority.rawUserInfo == null && authority.rawPath.isEmpty() && authority.rawQuery == null && authority.rawFragment == null)
                        val tls = o.getJSONObject("tls")
                        require(!tls.has("insecure") || tls.opt("insecure") is Boolean)
                        require(!tls.has("pinSHA256") || tls.opt("pinSHA256") is String)
                        add("Hysteria 2", JSONObject().put("server", authority.host.removeSurrounding("[", "]")).put("port", if (authority.port != -1) authority.port else PeregrineSpec.SERVER_PORT).put("auth", o.getString("auth")).put("sni", tls.optString("sni", authority.host.removeSurrounding("[", "]"))).put("pin", tls.optString("pinSHA256")).put("insecure", tls.optBoolean("insecure")).put("obfs", o.optJSONObject("obfs")?.optJSONObject("salamander")?.optString("password") ?: ""))
                    }
                    o.has("server") && o.has("uuid") -> add("REALITY", o)
                    o.has("server") && o.has("auth") -> add("Hysteria 2", o)
                    else -> error("Choose a vpnctl export JSON or VLESS/Hysteria share link.")
                }
            } else for (line in text.lineSequence().map { it.trim() }.filter { it.isNotEmpty() }) {
                val uri = URI(line); val q = query(uri); val host = uri.host?.removeSurrounding("[", "]") ?: error("Server host is missing.")
                if ("schema_version" in q || "server_codename" in q) {
                    require(q["schema_version"] == PeregrineSpec.SCHEMA_VERSION.toString())
                    schema(PeregrineSpec.SCHEMA_VERSION, q["server_codename"])
                }
                require(q["insecure"] in listOf(null, "0", "1"))
                val o = JSONObject().put("server", host).put("port", if (uri.port != -1) uri.port else PeregrineSpec.SERVER_PORT).put("sni", q["sni"] ?: host)
                when (uri.scheme) {
                    "vless" -> { require(q["security"] == "reality") { "Only VLESS + REALITY links are supported." }; add("REALITY", o.put("uuid", uri.userInfo).put("publicKey", q["pbk"]).put("shortId", q["sid"] ?: "")) }
                    "hysteria2", "hy2" -> add("Hysteria 2", o.put("auth", uri.userInfo).put("pin", q["pinSHA256"] ?: "").put("insecure", q["insecure"] == "1").put("obfs", q["obfs-password"] ?: ""))
                    else -> error("Unsupported share-link protocol.")
                }
            }
        }
        require(profiles.isNotEmpty()) { "No supported profile found." }
        return profiles.values.toList()
    }
    fun validate(protocol: String, o: JSONObject) {
        val ip = numeric(o.getString("server"))
        require(ip != null && ip.any { it.toInt() != 0 } &&
            (if (ip.size == 4) (ip[0].toInt() and 240) != 224 else ip[0].toInt() != -1)) {
            "ActionRequired · ServerIpRequired. Enter a server IP and keep the TLS name."
        }
        require(o.getInt("port") in 1..65535) { "Invalid server port." }
        require(o.getString("sni").isNotBlank()) { "TLS server name is required." }
        if (protocol == "REALITY") {
            UUID.fromString(o.getString("uuid"))
            require(Base64.getUrlDecoder().decode(o.getString("publicKey")).size == 32) { "Invalid REALITY public key." }
            require(o.getString("shortId").matches(Regex("(?:[0-9a-fA-F]{2}){0,8}"))) { "Invalid REALITY short ID." }
        } else {
            require(o.getString("auth").isNotBlank()) { "Hysteria password is required." }
            val pin = o.optString("pin")
            require(!o.has("insecure") || o.opt("insecure") is Boolean)
            require(pin.isEmpty() || pin.matches(Regex("(?:[0-9a-fA-F]{64}|(?:[0-9a-fA-F]{2}:){31}[0-9a-fA-F]{2})"))) { "Invalid certificate SHA-256 pin." }
            require(!o.optBoolean("insecure") || pin.isNotEmpty()) { "An insecure connection without a certificate pin is not allowed." }
        }
    }
}

object EngineConfig {
    const val APP = "dev.personalvpn.client"
    fun outbound(profile: Profile, protocol: String, resolvedServer: String): JSONObject {
        val o = JSONObject(if (protocol == "REALITY") profile.reality!! else profile.hysteria!!)
        Imports.validate(protocol, o)
        val tls = JSONObject().put("enabled", true).put("server_name", o.getString("sni"))
        val out = JSONObject().put("type", if (protocol == "REALITY") "vless" else "hysteria2").put("tag", "tunnel").put("server", resolvedServer).put("server_port", o.getInt("port")).put("tls", tls)
        if (protocol == "REALITY") {
            out.put("uuid", o.getString("uuid")).put("flow", "xtls-rprx-vision")
            tls.put("utls", JSONObject().put("enabled", true).put("fingerprint", "chrome")).put("reality", JSONObject().put("enabled", true).put("public_key", o.getString("publicKey")).put("short_id", o.getString("shortId")))
        } else {
            out.put("password", o.getString("auth"))
            val pin = o.optString("pin").replace(":", "")
            if (pin.isNotEmpty()) tls.put("certificate_sha256", JSONArray().put(Base64.getEncoder().encodeToString(pin.chunked(2).map { it.toInt(16).toByte() }.toByteArray())))
            if (o.optString("obfs").isNotEmpty()) out.put("obfs", JSONObject().put("type", "salamander").put("password", o.getString("obfs")))
        }
        return out
    }
    fun compile(config: Config, resolvedServer: String, fixtureDns: Boolean = false, linkDns: List<String> = emptyList(), localPrefixes:List<String> = emptyList()): String {
        validate(config)
        val rules = JSONArray().put(JSONObject().put("action", "sniff")).put(JSONObject().put("protocol", "dns").put("action", "hijack-dns"))
        // The app's health/control traffic cannot be overridden by user rules.
        rules.put(JSONObject().put("package_name", JSONArray().put(APP)).put("outbound", "tunnel"))
        val apps = if (config.apps.mode == Action.Disabled) emptyList() else AppOwnership.orderedRules(config.apps.rules)
        val sites = if (config.sites.mode == Action.Disabled) emptyList() else config.sites.rules
        if (config.apps.mode != Action.Disabled) {
            rules.put(JSONObject().put("package_name", JSONArray().put(AppOwnership.UNRESOLVED)).put("action", "reject"))
        }
        // Enforce hard denials across app and destination before exceptions.
        // Split groups so each CIDR and each domain sorts by its own specificity.
        val destinations = sites.flatMap { group ->
            val split = sites.any { it.kind == group.kind && it.action != group.action }
            val values = if (split) SiteTargets.parse(group.kind,group.target) else listOf(group.target)
            values.map { target ->
                val field = if (group.kind == "Domain") "domain_suffix" else "ip_cidr"
                val score = if (!split) 0 else if (group.kind == "Domain") target.length else target.substringAfter('/', "129").toInt()
                Triple(group.copy(target=target), field, score)
            }
        }.sortedByDescending { it.third }
        val split = SplitDns(config,apps,if (fixtureDns) emptyList() else linkDns)
        if(config.dnsShield) {
            for(domain in listOf("doubleclick.net","googlesyndication.com","google-analytics.com","app-measurement.com"))
                split.add(domain,Action.Block)
        }
        for (tier in listOf(setOf(Action.Block),setOf(Action.TunnelOnly),setOf(Action.Tunnel, Action.Bypass))) {
            if (Action.Tunnel in tier) split.protectHealthNames(fixtureDns)
            apps.filter { it.action in tier }.forEach { rules.put(rule(it,"package_name")) }
            for ((site,field,_) in destinations) {
                if (site.action !in tier) continue
                rules.put(rule(site,field))
                if (field!="domain_suffix") continue
                for (domain in SiteTargets.parse(site.kind,site.target)) split.add(domain,site.action)
            }
        }
        val fallback = if (config.apps.mode != Action.Disabled) config.apps.mode else if (config.sites.mode != Action.Disabled) config.sites.mode else Action.Tunnel
        // Only verified on-link networks of the selected physical path,
        // after all explicit rules and never ahead of a default deny.
        if(config.lanDirect && localPrefixes.isNotEmpty() && fallback!=Action.Block &&
            config.sites.mode!=Action.Block && sites.none { it.kind=="Domain" && it.action!=Action.Bypass }) {
            rules.put(JSONObject().put("ip_cidr",JSONArray(localPrefixes)).put("action","route").put("outbound","direct"))
        }
        if (fallback == Action.Block) rules.put(JSONObject().put("action", "reject"))
        val dns = JSONObject().put("servers", JSONArray().put(JSONObject().put("type", "https").put("tag", "remote").put("server", "1.1.1.1").put("path", "/dns-query").put("tls", JSONObject().put("enabled", true).put("server_name", "cloudflare-dns.com")).put("detour", "tunnel"))).put("strategy", if (config.ipv6Dns) "prefer_ipv4" else "ipv4_only").put("reverse_mapping", true)
        split.applyTo(dns,fallback)
        if (fixtureDns) dns.put("servers", JSONArray().put(JSONObject().put("type", "udp").put("tag", "remote").put("server", "198.18.0.1").put("server_port", 15353).put("detour", "tunnel")))
        val tun = JSONObject().put("type", "tun").put("tag", "capture").put("address", JSONArray().put("172.29.255.1/30").put("fd66:706e:1::1/126")).put("mtu", PeregrineSpec.ANDROID_MTU).put("auto_route", true).put("strict_route", true).put("stack", "gvisor")
        return JSONObject().put("log", JSONObject().put("disabled", !fixtureDns).put("level", "debug")).put("dns", dns).put("inbounds", JSONArray().put(tun)).put("outbounds", JSONArray().put(outbound(config.selectedProfile(), config.protocol, resolvedServer)).put(JSONObject().put("type", "direct").put("tag", "direct"))).put("route", JSONObject().put("auto_detect_interface", true).put("rules", rules).put("final", if (fallback == Action.Bypass) "direct" else "tunnel")).toString()
    }
    private fun rule(rule: Rule, field: String) = JSONObject().put(field, if(field=="package_name") JSONArray().put(rule.target) else JSONArray(SiteTargets.parse(rule.kind,rule.target))).put("action", if (rule.action == Action.Block) "reject" else "route").also { if (rule.action != Action.Block) it.put("outbound", if (rule.action == Action.Bypass) "direct" else "tunnel") }
    fun validate(config: Config) {
        require(config.apps.mode != Action.TunnelOnly && config.sites.mode != Action.TunnelOnly) { "TunnelOnly requires an explicit rule." }
        val profile = config.selectedProfile()
        require(config.protocol in listOf("REALITY", "Hysteria 2")) { "Select a supported VPN protocol." }
        require(if (config.protocol == "REALITY") profile.reality != null else profile.hysteria != null) { "This profile has no credentials for ${config.protocol}. Select its available protocol." }
        Imports.validate(config.protocol, JSONObject(if (config.protocol == "REALITY") profile.reality!! else profile.hysteria!!))
        require(config.apps.rules.map { it.target }.distinct().size == config.apps.rules.size) { "Duplicate app rule." }
        for (rule in config.apps.rules + config.sites.rules) require(rule.action != Action.Disabled && rule.target.isNotBlank()) { "Invalid rule." }
        for (rule in config.apps.rules) require(AppRules.validPackage(rule.target) && rule.target != APP) { "Choose an installed app package." }
        SiteTargets.validate(config.sites)
    }
}
