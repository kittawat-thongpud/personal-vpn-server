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
    @Test fun failedCaptureCannotBecomeAnObserverFault() {
        fun next(prior:ReasonCode)=BackendFailures.healthReason(prior,"outbound","timeout")
        val observer=next(ReasonCode.ProbeUnavailable)
        assertEquals(ReasonCode.ProbeUnavailable,observer)
        val mismatch=BackendFailures.healthReason(observer,"exit_comparison","exit_mismatch")
        assertEquals(ReasonCode.CaptureMismatch,next(mismatch))
        val capture=BackendFailures.healthReason(observer,"capture","timeout")
        assertEquals(ReasonCode.ConnectivityUnknown,next(capture))
        assertEquals(capture,BackendFailures.healthReason(observer,"outbound","dns"))
    }
    @Test fun onlyTheFirstLiveRetryOnUnvalidatedBypassCanReserveSignIn() {
        var now=0L
        val m=RecoveryDecision({now})
        val link=Underlay.Unknown
        fun fail()=m.probe(1,link,ReasonCode.ProbeUnavailable)
        m.start(1,link,true)
        check(!m.reserveSignInRetry(1,link,true))
        m.probe(1,link,null)
        fail()
        check(fail().retry==1)
        check(m.reserveSignInRetry(1,link,true))
        check(!m.reserveSignInRetry(2,link,true))
        check(!m.reserveSignInRetry(1,link,false))
        for (other in Underlay.values().filter { it!=link })
            check(!m.reserveSignInRetry(1,other,true))
        for (n in 2..PeregrineSpec.RETRY_CAP) {
            now=checkNotNull(m.current.due)
            check(fail().retry==n)
            check(!m.reserveSignInRetry(1,link,true))
        }
        now=checkNotNull(m.current.due)
        check(fail().retry==6 && m.current.state==VpnState.Reconnecting)
        now=1800000L
        check(m.expireIfDue(1) && m.current.state==VpnState.Paused)
    }
    @Test fun freshStreamAndObserverScope() {
        var now=0L
        val m=RecoveryDecision({now})
        val good=Underlay.Validated
        fun fail()=m.probe(1,good,ReasonCode.ProbeUnavailable)
        m.start(1,good,true)
        fail()
        check(!m.resumeFromTraffic(1,good,10,1))
        m.probe(1,good,null)
        fail()
        check(!m.resumeFromTraffic(2,good,100,8))
        check(!m.resumeFromTraffic(1,good,100,0))
        check(!m.resumeFromTraffic(1,good,20000,8))
        check(!m.resumeFromTraffic(1,Underlay.NoLink,100,8))
        check(m.resumeFromTraffic(1,Underlay.Offline,100,8))
        now+=20000L
        fail()
        fail()
        check(m.keepForRetry(1,true) && !m.keepForRetry(1,false) && !m.keepForRetry(2,true))
        fail()
        check(!m.keepForRetry(1,true))
        m.probe(1,good,null)
        m.probe(1,good,ReasonCode.CaptureMismatch)
        check(!m.resumeFromTraffic(1,good,200,8))
        m.cancel()
        check(!m.resumeFromTraffic(1,good,200,8) && !m.keepForRetry(1,true))
    }
    @Test fun fullWindowEndsWithoutAnotherProbe() {
        for (link in listOf(Underlay.Unknown,Underlay.Validated)) {
            var now=0L
            val m=RecoveryDecision { now }
            m.start(1,link,true)
            m.probe(1,link,ReasonCode.ProbeUnavailable)
            now=2000L
            for (i in 1..60) {
                val d=m.probe(1,link,ReasonCode.EndpointDial)
                check(d.due==i*30000L && d.retry==i)
                now=checkNotNull(d.due)-1
                check(!m.shouldProbe(1) && !m.expireIfDue(1))
                now++
                check(m.shouldProbe(1)==(i<60))
            }
            check(m.expireIfDue(1) && m.current.reason==ReasonCode.RetryExhausted)
            now+=3600000
            check(!m.shouldProbe(1) && !m.expireIfDue(1))
        }
    }
    @Test fun sameNetworkValidationEdges() {
        check(!restoredLink(Underlay.Validated,Underlay.Unknown))
        check(restoredLink(Underlay.Unknown,Underlay.Validated))
        check(!restoredLink(Underlay.Validated,Underlay.Validated))
        check(restoredLink(Underlay.Portal,Underlay.Unknown))
        check(restoredLink(Underlay.Offline,Underlay.Validated))
    }
    @Test fun sharedScenarios() {
        val cases=mutableSetOf<String>()
        var now=0L
        var fsm=RecoveryDecision({ now })
        javaClass.getResourceAsStream("/recovery-cases.txt")!!.bufferedReader().useLines { lines->
            lines.filterNot { it.startsWith("#") }.forEach { line->
                val v=line.split(" ")
                if(cases.add(v[0])) fsm=RecoveryDecision({ now })
                now=v[1].toLong()
                val epoch=v[3].toLong()
                val link=Underlay.valueOf(v[4])
                when(v[2]) {
                    "start","retry"->fsm.start(epoch,link,v[2]=="retry")
                    "observe"->fsm.observe(epoch,link)
                    "probe"->fsm.probe(epoch,link,if(v[5]=="-") null else ReasonCode.valueOf(v[5]))
                    "payload"->fsm.payload(epoch)
                    "expire"->fsm.expireIfDue(epoch)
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
        assertEquals(9,cases.size)
        cases.forEach { println("PASS $it") }
    }
}
