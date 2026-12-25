package dev.personalvpn.client

import org.junit.Assert.*
import org.junit.Test

class AndroidParityTest {
    private val first=Profile(id="a", reality="""{"server":"192.0.2.1","port":443}""",
        hysteria="""{"server":"192.0.2.2","port":8443}""")
    private val next=Profile(id="b",reality="""{"server":"2001:db8::1","port":1443}""")

    @Test fun latencyMatchesAppliedEndpointAndOnlyNumericIPs() {
        val cfg=Config(listOf(first,next),selected=first.id)
        val saved=cfg.copy(selected=next.id,protocol="REALITY")
        val applied=TunnelState().homeEndpoint(cfg)
        assertEquals(LatencyTarget("192.0.2.2",8443),applied)
        assertEquals(LatencyTarget("192.0.2.1",443),first.latencyTarget("REALITY"))
        val live=TunnelState(active=true,status="Connected",appliedEndpoint=applied)
        assertEquals(applied,live.homeEndpoint(saved))
        assertEquals(LatencyTarget("2001:db8::1",1443),live.copy(active=false).homeEndpoint(saved))
        for(host in listOf("not-an-ip.example", "0.0.0.0","224.0.0.1","::","ff02::1")) {
            assertNull(first.copy(reality="""{"server":"$host","port":443}""").latencyTarget())
        }
        assertNull(first.copy(reality="""{"server":"192.0.2.1","port":65536}""").latencyTarget())
        val result=LatencyResult(28,1,false,"OK","wifi",200)
        assertEquals(300000L,result.remaining(200,"wifi"))
        assertEquals(1L,result.remaining(300199,"wifi"))
        assertEquals(0L,result.remaining(300200,"wifi"))
        assertEquals(0L,result.remaining(201,"mobile"))
        assertEquals("28 ms",result.copy(pending=true).label)
    }

    @Test fun appReviewDistinguishesVisibilityAndActualConflicts() {
        val a=InstalledApp("app.one","One",false,uid=10101)
        val b=InstalledApp("app.two","Two",false,uid=10101)
        val rules=Policy(Action.Tunnel,listOf(Rule("app.one",Action.Bypass,"App"), Rule("app.two",Action.TunnelOnly,"App")))
        val rows=AppList(groupApps(listOf(a,b)),loaded=true)
        assertEquals(AppRuleIssue.Shared,reviewAppRules(rows.apps,rules)["app.one"])
        val updated=AppRules.apply(rules,setOf("app.one","app.two"),Action.TunnelOnly)
        assertTrue(reviewAppRules(rows.apps,updated).isEmpty())
        val missing=AppList(listOf(a),loaded=true)
        assertEquals(AppRuleIssue.Missing,reviewAppRules(missing.rowsWithRules(rules),rules)["app.two"])
        assertFalse(AppList().rowsWithRules(rules).any())
        assertFalse(AppList(failed=true).rowsWithRules(rules).any())
        assertTrue(reviewAppRules(listOf(a,b),rules).isEmpty())
        assertEquals(AppRuleIssue.Disabled,reviewAppRules(listOf(a.copy(disabled=setOf(a.packageName))),rules)["app.one"])
        assertEquals(AppRuleIssue.Duplicate,reviewAppRules(listOf(a),rules.copy(rules=rules.rules+rules.rules.first()))["app.one"])
        assertEquals(2,rules.rules.size)
    }

    @Test fun trafficUsesElapsedTimeAcrossSlowTicksAndSleep() {
        var readings=emptyList<TrafficReading>()
        for(t in 0L..90000L step 500L) {
            readings=readings.appendReading(TrafficReading(t,4,7))
            if(t==30000L) assertEquals(.5f,readings.first().fraction(t),.001f)
        }
        assertEquals(121,readings.size)
        assertEquals(0f,readings.first().fraction(90000),.001f)
        assertEquals(1f,readings.last().fraction(90000),.001f)
        assertEquals(121,readings.appendReading(readings.last()).size)
        val gap=readings.appendReading(TrafficReading(151000L,0,0))
        assertEquals(1,gap.size)
        assertEquals(1,gap.appendReading(TrafficReading(1,1,0)).size)
    }
}
