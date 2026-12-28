# Connection recovery · Peregrine 1.0.6

| Observation | Next step |
| --- | --- |
| Connecting or Verifying | Wait for authenticated HTTPS and capture verification, or use Cancel. |
| Degraded | Read the last failed stage and time in Inspector. A successful TCP latency check alone does not prove DNS, QUIC, TLS or authenticated HTTPS works. |
| Waiting for network or Internet | Restore the physical connection. The client listens for network changes. A working VPN or recent verified receive activity can outweigh an OS validation failure. |
| Captive portal | Open network settings to complete sign-in. Use Diagnose only if you accept direct testing. |
| Reconnecting | Check the countdown. After the first failed check, the client confirms the failure and retries every 30 seconds for up to 30 minutes. A usable network change can wake the client sooner. |
| Paused | Cancel keeps protection active until you choose Retry or Disconnect. After the 30-minute limit, Retry or a network recovery event can restart verification. |
| Action required | Repair permissions, the server IP, credentials or the certificate pin before retrying. |

Automatic external health checks go through the VPN. The physical transport must reach the configured VPS IP. **Diagnose** is an explicit user action that tests the physical path outside the VPN. A direct test can expose your real IP to the test host. Review the prompt first. No automatic external direct diagnosis runs in the background.

On Windows, WFP holds active TunnelOnly locks across a core restart. The policy_direct recovery budget after a core crash is 10 s. The service reconciles runtime filters after an unexpected service exit. Disconnect tears down session resources and returns the installed service to idle. On [Android](client/android/RECOVERY.md), VPN permission, OS process lifetime and foreground service restrictions determine how long protection can be retained.

Open Inspector to start at the latest log entry. The session log is bounded at 1000 entries and 1048576 bytes. Save a redacted export before exiting. Report build, protocol, capture mode, action and timing without sending the device profile.

## Smart recovery in 1.0.6

After a monitor failure, fresh tunnel receive activity within the 15-second window can recover a previously verified session on the same network generation. The counter baseline is taken after the checks. Direct traffic cannot qualify. A capture failure, rejected credentials or cancellation prevents that recovery. The first eligible retry can open a fresh verification stream on the live core. A persistent failure follows the bounded retry and transport replacement policy. A direct path for Wi-Fi sign-in still requires an applicable Bypass rule.

The initial 2-second confirmation checks whether protected traffic has resumed. Subsequent retry slots use elapsed time since the first failure. Probes that took time or a sleeping device cannot queue catch-up attempts. The 30-minute boundary ends timed checks. A verified exit or an explicit Retry clears the budget. With no physical link the client waits for the network. Invalid credentials, a failed pin, revoked access or invalid configuration require action.

The separate worker and crash safeguards still limit restart attempts. A network outage never grants direct access to TunnelOnly apps. Inspector records the network type, validation changes and recovery trigger without recording network addresses or Wi-Fi names.
