package dev.personalvpn.client

import org.junit.Assert.*
import org.junit.Test
import androidx.compose.ui.graphics.luminance

class SurfaceTest {
    @Test fun wifiTrialExportIsAllowlisted() {
        val fields="protocol=hysteria2 generation=4 reason=wifi_check retry_ms=60000 target=primary"
        val safe=BackendEvent(1,0,"INFO","network.selection","$fields protocol=secret ssid=private key=private").safe()
        assertEquals(fields,safe.detail)
    }
    @Test fun exportRemovesIdentitiesAndRetainsMeasurements() {
        val line=BackendEvent(42,0,"WARN","health.trace","id=abc 192.0.2.1 test.example 2001:db8::1 C:/Users/private trigger=explicit_user bypass_mode=policy_direct failed_stage=ttfb elapsed_ms=301 stages_ms={\"tls\":4,\"ttfb\":297}")
        val safe=line.safe()
        for(item in listOf("abc","192.0","test.example","2001:","private")) assertFalse(safe.detail.contains(item))
        for(item in listOf("explicit_user","policy_direct","ttfb","elapsed_ms=301","tls:4")) assertTrue(safe.detail.contains(item))
    }
    @Test fun safeNetworkEventsKeepOnlyDiagnosticMetadata() {
        val safe=BackendEvent(1,1,"INFO","network.changed",
            "generation=42; transport=wifi; validated=false; change=handover; trigger=validation_returned; ssid=example; address=192.0.2.1").safe()
        assertEquals("generation=42 transport=wifi validated=false change=handover trigger=validation_returned",safe.detail)
    }
    @Test fun privateAndVpnRadiosRemainDistinctInSafeExport() {
        val expected="generation=20 transport=cellular private_transport=wifi link_dns=cellular " +
            "wifi_state=portal mobile_state=validated reason=wifi_cooldown"
        val event=BackendEvent(1,1,"INFO","network.radios",
            "$expected ssid=private wlan0 10.0.0.2 private_transport=secret reason=example")
        assertEquals(expected,event.safe().detail)
        assertEquals("network.radios",event.safe().code)
        assertEquals("policy.owner_unresolved",event.copy(code="policy.owner_unresolved").safe().code)
        assertEquals("event",event.copy(code="policy.private").safe().code)
    }
    @Test fun contrastInBothThemes() {
        for(key in VpnState.values()) for(light in listOf(true,false)) {
            val colors=powerAppearance(TunnelState(key.name),light)
            for(end in listOf(androidx.compose.ui.graphics.Color.White,androidx.compose.ui.graphics.Color.Black)) {
                val paint=androidx.compose.ui.graphics.lerp(colors.tint,end,.12f)
                val a=paint.luminance()+.05f
                val b=colors.content.luminance()+.05f
                assertTrue("$key light=$light",maxOf(a,b)/minOf(a,b)>=4.5f)
            }
        }
    }
    @Test fun ruleAndCaptionContrast() {
        for(theme in listOf(VpnScheme,DayScheme)) {
            val inks=listOf(theme.onSurface,theme.onSurfaceVariant,theme.primary,theme.secondary,theme.error)
            for(ink in inks) for(base in listOf(theme.surface,theme.background,theme.surfaceVariant)) {
                val a=ink.luminance()+.05f
                val b=base.luminance()+.05f
                assertTrue("Insufficient contrast for $ink on $base",maxOf(a,b)/minOf(a,b)>=4.5f)
            }
        }
    }
    @Test fun checkEveryState() {
        for(key in VpnState.values()) {
            val s=TunnelState(status=key.name,active=true,profileName="Applied",protocol="REALITY",uploadRate=111)
            assertEquals(key.name in listOf("Connected","Connecting","Verifying"),s.tileActive)
            assertEquals(key.name=="Connected",s.rateCaption(0).contains("/s"))
            assertTrue(s.cause.isNotBlank())
            assertEquals("Applied",s.profile(Config()))
            assertEquals("REALITY",s.appliedProtocol(Config()))
            assertFalse(s.cause.contains("reconnect to apply"))
        }
    }
    @Test fun rateLimitAndCountdown() {
        val cadence=NotificationCadence()
        val up=TunnelState("Connected",active=true)
        assertTrue(cadence.accept(up,20))
        assertFalse(cadence.accept(up.copy(uploadRate=4),2019))
        assertTrue(cadence.accept(up.copy(uploadRate=4),2020))
        assertFalse(cadence.accept(up.copy(uploadRate=4),5020))
        val down=TunnelState("Reconnecting",active=true,retryAt=8022)
        assertTrue(cadence.accept(down,5022))
        assertTrue(down.rateCaption(5022).endsWith("3s"))
        assertFalse(cadence.accept(TunnelState("Error"),5023))
    }
}
