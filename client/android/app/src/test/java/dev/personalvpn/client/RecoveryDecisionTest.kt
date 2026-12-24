package dev.personalvpn.client

import org.junit.Assert.assertEquals
import org.junit.Test

class RecoveryDecisionTest {
    @Test fun stageEvidenceIsBounded() {
        assertEquals("outbound · ttfb",BackendFailures.stage("outbound","ttfb",0))
        assertEquals("capture · HTTP 503",BackendFailures.stage("capture","",503))
        assertEquals(null,BackendFailures.stage("capture","endpoint_dns",0))
        assertEquals(null,BackendFailures.stage("outbound","untrusted",0))
    }
    @Test fun sharedScenarios() {
        val cases=mutableSetOf<String>()
        var now=0L
        var fsm=RecoveryDecision({ now },{ 0 })
        javaClass.getResourceAsStream("/recovery-cases.txt")!!.bufferedReader().useLines { lines->
            lines.filterNot { it.startsWith("#") }.forEach { line->
                val v=line.split(" ")
                if(cases.add(v[0])) fsm=RecoveryDecision({ now },{ 0 })
                now=v[1].toLong()
                val epoch=v[3].toLong()
                val link=Underlay.valueOf(v[4])
                when(v[2]) {
                    "start","retry"->fsm.start(epoch,link,v[2]=="retry")
                    "observe"->fsm.observe(epoch,link)
                    "probe"->fsm.probe(epoch,link,if(v[5]=="-") null else ReasonCode.valueOf(v[5]))
                    "payload"->fsm.payload(epoch)
                    "cancel"->fsm.cancel()
                    else->error(line)
                }
                val d=fsm.current
                assertEquals(line,v[6],d.state.name)
                assertEquals(line,v[7],d.retry.toString())
                assertEquals(line,v[8],d.due?.toString()?:"-")
                assertEquals(line,v[9]=="yes",fsm.shouldProbe(fsm.epoch))
            }
        }
        assertEquals(6,cases.size)
        cases.forEach { println("PASS $it") }
    }
}
