## Android 1.0.7-rc.2 · Peregrine

- After a failed Wi-Fi return, Android checks that network through the selected VPN protocol while keeping a verified mobile connection available. Checks back off to once every five minutes.
- Slow Wi-Fi has more time to finish the HTTPS check through TUN. The full request still has a nine-second deadline. Inspector exports identify the protocol and next Wi-Fi check.
- Keep the same profiles and Bypass / Tunnel Only rules. A successful trial still requires verification through TUN after the switch. No server update is needed.

## Android 1.0.7-rc.1 · Peregrine

- When Wi-Fi login finishes, the VPN can return from mobile data without disconnecting first. The client checks Wi-Fi readiness even when mobile verification and sign-in overlap.
- Inspector shows Wi-Fi and mobile status separately, along with the connection used for private sign-in and the source of link DNS settings.
- Existing Tunnel Only and Bypass rules still apply during handover. No server changes are required.

## Client 1.0.6 · Peregrine

- Android and Windows retry a lost VPN connection every 30 seconds for up to 30 minutes. Signing in again on the same Wi-Fi can restore the VPN without switching networks.
- Cancel still pauses automatic retries. After the time limit, use Retry or wait for the network to recover.
- TunnelOnly protection and configured Bypass routes stay active during recovery. Inspector now shows network changes and what triggered a retry.
- Update over 1.0.5 with the signed Android APK or the Windows x64 or x86 installer. Existing profiles and server settings continue to work.

## Client 1.0.5 · Peregrine

- Windows and Android can recover a verified session when new protected traffic arrives after a failed health check. Bypass traffic cannot clear that warning.
- Both protocols can retry a fresh stream on the running VPN core before rebuilding the connection. Stopped transports still take the restart path.
- Wi-Fi sign-in can recover on the same link while configured Bypass rules remain available. Android clears stale connection status during handover.
- Install over your existing client using the matching Windows x64 or x86 installer or the signed Android APK. No server upgrade or profile change is required.

## Client 1.0.5-rc.1 · Peregrine

This release candidate is for testing Wi-Fi sign-in and session renewal on Windows and Android.

- After Wi-Fi sign-in, the client retries the VPN connection even if the system still reports that the network needs a login.
- Android keeps matching Bypass rules available during retries and can reach a sign-in IP over Wi-Fi while mobile data is active.
- If a connection still fails after an in-place retry, Android restarts the VPN transport while keeping the system VPN interface active.
- Tunnel Only and Block rules stay enforced. Keep your existing Site Bypass entries for the sign-in page.

Install over 1.0.4 using the signed Android APK or the Windows x64 or x86 installer. Android requires a newer build to update again without uninstalling.

## Client 1.0.4 · Peregrine

- Android keeps matching App and Site Bypass rules available while Wi-Fi requires sign-in. Tunnel Only and Block rules stay enforced.
- Private IP addresses covered by Bypass use Wi-Fi when available, even with mobile data enabled.
- Android refreshes Bypass DNS results sooner after network or rule changes. Eligible public domains can retry through VPN DNS if the local resolver cannot find the name.
- Open **Settings → Inspector → Routes** to check the active Bypass mode, DNS policy and network interface.
- Windows x64 and x86 keep the features of 1.0.3 under the shared client version.

## Client 1.0.4-rc.1 · Peregrine

Android release candidate for testing on Wi-Fi networks that require sign-in. Install the signed APK over 1.0.3 to keep your profiles.

- App and Site Bypass rules can now reach the sign-in page while the VPN waits for Wi-Fi login. Tunnel Only and Block remain enforced.
- Private IPs covered by Bypass use Wi-Fi when available, even with mobile data enabled.
- Switching networks or editing rules refreshes DNS answers for bypassed sites sooner. Eligible public domains can retry through VPN DNS when the local resolver cannot find the name.
- Open **Settings → Inspector → Routes** to check the active Bypass mode, DNS policy and network interface.

Some services may still reject requests when their DNS and web traffic use different regions. This preview contains the Android APK only.

## Client 1.0.3 · Peregrine

- Android Home shows server latency before you connect and while settings are pending. Tap a saved profile's latency to check that server.
- App Tunnel on Android opens directly to installed apps. Search, filter and edit multiple apps in one place. The app no longer collects recent app names for this screen.
- Tap **Review** to find missing or disabled packages and conflicting rules. You can repair an exception without changing unrelated rules.
- The Android traffic graph now uses elapsed time so readings from before a long sleep drop out of the last minute.
- Windows keeps the same features as 1.0.2 under the shared client version.

## Client 1.0.2 · Peregrine

- The Windows traffic graph keeps a full minute of readings, including when you return to Home.
- Scroll anywhere in the Windows Open apps list, including over app names and action buttons.
- App Tunnel marks missing files and conflicting helper rules in red. Open the affected rule to see a fix or select the installed executable.
- Windows keeps server latency visible before connecting and while changes are pending. Apply asks before disconnecting when a rule change requires it.
- Windows and Android now show a subtle Peregrine falcon in the background. The Power icon stays in place.

## Client 1.0.1 · Peregrine

- Windows TUN prepares Ethernet and Wi-Fi before REALITY or Hysteria 2 opens a connection. This addresses immediate outbound dial failures on adapters with IP forwarding or weak-host sending enabled.
- The Windows service records the changed fields, keeps them while paused or restarting the VPN core, and restores them on disconnect. Inspector identifies adapter preparation failures.
- Windows Setup verifies the service and adapter before reporting success during an upgrade from an earlier release.
- Android keeps the existing VPN behavior and signing identity. This release shares the Windows version number.

## Client 0.9.8

- Windows rechecks the current VPN path when the physical network changes.
  A ready TUN adapter stays active while verification runs. A new path can
  interrupt retry backoff, and previous results cannot mark it connected.
- Windows HTTPS checks apply their deadline to the response body as well as
  the headers. A failed check can try the secondary endpoint, and Cancel
  stops pending verification.
- Android keeps a working Wi-Fi or cellular path when the system's internet
  validation fluctuates. A lost or suspended network triggers a handover.
  After two failed VPN health checks, the app can try another available path.
- Backend logs identify the verification stage, retry wake-up reason and
  cleanup outcome. Android also records its network selection reason and
  time to verify the recovered connection. Logs remain scoped to the current
  app session and can be cleared or exported.
- Includes the signed Android APK (version code 90800), Windows x86 and x64
  installers and portable packages, and SHA-256 checksums.

## Client 0.9.8-dev.1

- Windows Backend logs show the result and duration of each HTTPS health
  target, including whether its fallback succeeded. Entries distinguish the
  VPN outbound path from Windows TUN capture.
- Hysteria 2 logs distinguish an authenticated connection from QUIC,
  authentication, and certificate failures. Windows also records its route
  lookup to the VPN endpoint during TUN health failures. Route lookup reads
  the system table and sends no additional traffic.
- Export Backend logs while an incident is still present to retain its
  diagnostic events. The published test bundle includes a signed Android APK
  and Windows x86/x64 packages. The Android APK has version code 90701.

## Client 0.9.7

- Windows and Android use shared theme roles for the existing Home connection
  controls. Long button captions can wrap, and enlarged text can use more room
  in the original layout.
- Recovery logs record timing for individual phases. Windows clears the retry
  backoff after verifying the current connection. Android emulator qualification
  checks HTTPS and Hysteria 2 UDP after network changes.
- Backend logs start at the latest entry when opened and keep the current
  scroll position as new events arrive.
- Includes a signed Android APK, Windows x86/x64 installers and portable
  packages, Windows UI previews, a release manifest and SHA-256 checksums.

Android 0.9.6 and 0.9.7-dev.1 can update in place. This APK has version code
90700. Export your profiles and Site Tunnel rules before switching from the
higher-version 0.10.0-alpha.1 or rolling back to 0.9.6.

## Client 0.9.6

- Android keeps an in-progress tunnel check when internet validation changes
  on the same network path. It retries transient HTTPS failures with the
  current core and stops recovery when Android revokes VPN permission.
- Backend logs open at the newest event. Entries show millisecond timestamps,
  the failing check phase, timing, network changes and recovery outcomes.
  Export captures the session log when you tap the button.
- This Stable release includes a signed Android APK and Windows x86 and x64
  installers.

Android can update in place from 0.9.5. If you are switching back from
0.10.0-alpha.1, export your profiles before removing the Alpha app.
Android blocks installing a lower version code over a higher one.

## Earlier client releases

Client 0.9.5 aligns the Windows and Android connection controls. Windows Home
and the notification-area menu offer Cancel during connection, verification,
and automatic recovery. Stopping stays readable while the app releases capture.
An active protocol change asks before reconnecting. Windows TUN keeps a working
session when a network change notification arrives and rechecks the existing
path before restarting.

Site Tunnel → Import / Export shares one JSON format between Windows and
Android. It contains the default action and named Domain/IP groups with their
actions. Import validates every group and asks before replacing the current
rules. Profiles, credentials, and App Tunnel settings stay in the app. A live
connection uses the imported rules when the user applies and reconnects.

Client 0.9.4 shows automatic Android background guidance only for restrictions
that are actually detected. Manufacturer-specific manual tips appear once, with
display remembered automatically: no confirmation is needed, and app updates do
not reset this flag. Configured/unavailable checks and old exit records do not
trigger or fill recurring startup pop-ups.
Returning from Settings or checking again dismisses the automatic sheet when its
detected issues are fixed.

Instructions are short numbered steps. After the one-time display, the optional
device checklist stays available in Settings → Background reliability. Remembering
display is separate from VPN configuration and never hides a detected restriction.
Configured items,
unavailable readings and last-exit evidence remain available in collapsed sections.

Previous baseline (0.9.3): Android pending connections are cancellable and VPN stops when
the app task is removed from Recent Apps.

Protocol options align names/descriptions at the left. A fresh Launcher entry
can show background reliability guidance with current Android checks, separate
Samsung/Xiaomi manual instructions and Settings buttons. It distinguishes
Unavailable from safe status and reads the previous own process-exit reason,
including Android 17's documented memory-limit marker. The sheet waits while
connection work is busy so Cancel stays accessible. Recents/notification/widget
entries do not request startup guidance. No device settings are changed silently.

Connecting, Verifying and recovery now show an enabled Cancel button, even with
edited settings. Pending colors use a blue surface and readable light text;
Stopping remains readable during teardown. Cancellation stops pending work,
releases core/capture and removes the foreground notification/service. Command
generations prevent an older Stop from interfering with a newer Connect.

Home and switching to other apps retain the VPN. Removing the Personal VPN task
stops it through the same cleanup path. Android's managed Always-on setting
retains its existing system-policy behavior. Android 14 regression qualification
uses real stalled HTTPS, both protocols, dirty settings, rapid command changes,
task removal and independent physical-network HTTPS after cleanup.

The shared release includes the 0.9.2 shared-UID fix and the existing Windows
LAN/Wi-Fi recovery changes. Windows runtime, VPS and paused P2P are unchanged.
All platform installers are built and qualified in GitHub Actions. Android
framework qualification is configured for both API 34 and API 37; physical
Samsung/Redmi acceptance remains separate.

Previous fix baseline (0.9.2): Android App Tunnel shared-UID connections.

With App rules enabled, a UID associated with several packages previously became
an unresolved owner and was rejected even with Tunnel by default. Known shared
UIDs now keep all package names for normal App matching. Conflicting exceptions
on the same UID use Block > Tunnel > Bypass, independent of edit order. App
exceptions still precede Site rules. Android identifies these sockets by UID;
packages sharing it cannot be routed independently.

Genuinely missing owners remain rejected while App rules are enabled. Bounded
backend notices distinguish shared ownership from a failed owner lookup, with
at most one notice of each kind per minute. Existing session log limits remain.
Android 14 regression qualification uses two actual shared-UID companion apps,
both VPN protocols and default Tunnel with unrelated App/private-IP Bypass.

Windows includes the existing 0.9.1 LAN/Wi-Fi and recovery fixes below; its VPN
runtime is unchanged in 0.9.2. The shared release contains the signed Android APK
and Windows x86/x64 installers, built and qualified in GitHub Actions. The VPS
and P2P sector are unchanged. YouTube login/data loading on the physical Redmi
still needs acceptance with the user's saved rules after updating the APK.

Previous fix baseline (0.9.1): Windows LAN / Wi-Fi Direct egress and capture recovery.

Direct sockets now choose the longest matching destination route on connected
Ethernet / Wi-Fi, then route + interface metric. A fixed default-interface bind
no longer sends another link's local destinations to the wrong adapter. Unsafe
Forwarding / WeakHostSend bindings fail visibly instead of recursing into TUN.

An independent guard durably journals the physical GUID / address-family flags
needed for strong-host binding before changing them. It restores only those
fields on stop, mode change or abrupt GUI / native-core death, preserving DNS,
DHCP, MTU, metrics and unrelated settings. Active Internet sharing / routing is
reported as a conflict, rather than silently disabling it. Missing USB interfaces
retain recovery metadata until they return; plaintext runtime configs are removed.
The native core no longer makes unjournaled physical-interface changes.

Capture reset verifies routes, addresses and DNS even when the capture address
has disappeared already. Cleanup steps run independently; failed cleanup retains
recovery data and prevents a fresh capture until recovery succeeds. Windows proxy
restoration is read back before its recovery record is deleted. Metric changes
are checked while connected, alongside address / availability events.

App rules still precede Site rules; Site Bypass does not create global host-route
exclusions. Existing ZeroTier / Tailscale prefixes and interfaces are preserved.
New isolated Windows CI cases cover destination selection, physical flag recovery,
forced owner death and App Block over Site Bypass. A university captive portal
still requires its own sign-in; successful recovery does not authenticate it.

The 0.9.1 Windows fix did not change Android VPN behavior. All binaries are built
in GitHub Actions.

Previous feature baseline (0.9.0):

Windows App Tunnel shows the executable icon, filename and action in one row,
with Edit and Delete controls at the end. Icons are extracted from local files
on two background workers, cached in a bounded session cache, and loaded only
for realized list rows. Missing executables have a fallback icon. Android App
Tunnel retains its installed-app selector and batch actions.

Site Tunnel shows a domain or network icon, an optional group name (otherwise
the target list), and the action before Edit/Delete. Long summaries ellipsize;
all targets remain available in the editor. A group uses one target type and
one action. Separate domains or IPs with commas or new lines, for example:
www.google.com,www.youtube.com or 2.2.2.*,10.46.136.6,2.2.2.2.
Trailing IPv4 wildcards compile to CIDR (2.2.2.* is 2.2.2.0/24). IPv6 and CIDR
remain supported. Validation rejects malformed members and duplicate canonical
targets across groups before saving the whole edit; at most 500 effective site
targets may be stored. Existing single-target rules need no migration.

Explicit App exceptions retain precedence over Site rules. Windows keeps its
existing Block-first site order; Android keeps insertion order. Group names
are presentation metadata and never affect routing. This release does not
change VPN transport, recovery, adapters, tray behavior or the VPS.

All installers and native packages are built and qualified in GitHub Actions.
The client version is shared by the signed Android APK and Windows x86/x64
Setup and portable packages. P2P development remains paused.
