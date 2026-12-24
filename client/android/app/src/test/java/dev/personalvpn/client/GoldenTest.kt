package dev.personalvpn.client

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File

class GoldenTest {
    private fun cases(name: String) = JSONArray(File(System.getenv("GITHUB_WORKSPACE") ?: "../../..",
        "spec/golden/${name}_cases.json").readText()).objects()

    @Test fun routing() {
        for (row in cases("routing")) {
            val apps = row.getJSONArray("apps").strings().map { RouteAction.valueOf(it) }
            val list = row.getJSONArray("sites")
            val sites = (0 until list.length()).map {
                val r = list.getJSONArray(it)
                SiteIR(r.getString(0),r.getString(1),RouteAction.valueOf(r.getString(2)))
            }
            fun optional(key: String) = if (row.has(key)) RouteAction.valueOf(row.getString(key)) else null
            for (reverse in listOf(false,true)) {
                val ir = PolicyIR(if (reverse) apps.reversed() else apps, if (reverse) sites.reversed() else sites,
                    optional("appDefault"),optional("siteDefault"),row.optBoolean("serverV6"),row.optBoolean("shield"))
                val d = ir.decide(row.getString("target"),row.optBoolean("verifiedControl"),row.optBoolean("android"),row.optBoolean("uniqueOwner"))
                val actual = JSONArray(listOf(d.action.name,d.reason,d.winner,d.dns,d.mode?.name))
                assertEquals(row.getString("id"), row.getJSONArray("expect").toString(), actual.toString())
            }
        }
    }

    @Test fun profiles() {
        for (row in cases("import")) {
            val doc = row.getJSONObject("doc")
            val result = runCatching { Imports.parse(listOf(doc.toString())).single() }
            assertEquals(row.getString("id"), row.getBoolean("accept"), result.isSuccess)
            result.getOrNull()?.let {
                val data = JSONObject(it.hysteria ?: it.reality!!)
                assertEquals("test.example", data.getString("sni"))
                if (it.hysteria != null) {
                    assertEquals(doc.getJSONObject("tls").optString("pinSHA256"), data.getString("pin"))
                    assertEquals(doc.getJSONObject("tls").getBoolean("insecure"), data.getBoolean("insecure"))
                } else assertEquals("A".repeat(43),data.getString("publicKey"))
            }
        }
        val link = "hy2://user%3Asynthetic@[2001:db8::1]:443/?sni=test.example&server_codename=Peregrine&schema_version="
        assertEquals("2001:db8::1", Imports.parse(listOf(link+"1")).single().endpoint("Hysteria 2"))
        assertTrue(runCatching { Imports.parse(listOf(link+"2")) }.isFailure)
    }
}
