# Peregrine 1.0.0 • Phase ledger

## Phase 1

**Gate 1 • GO for Phase 1 only** · [24 of 24 passed](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105) on [8be0321096de7bcc409ed41d1134599e5908e02b](https://github.com/kittawat-thongpud/personal-vpn-server/commit/8be0321096de7bcc409ed41d1134599e5908e02b). The owner approved Gate 1.

The initial authorization ended at Gate 1. No public release, main update or VPS operation.

- Base commit `f536226ed9264ec9c32eedd220a06a830ee56898` (server 0.1.1 and client 0.9.8). Clean detached worktree verified before creating `reforge/v1-peregrine`. Original worktree and untracked files left in place.
- Local `legacy/v0.x` and annotated tags `legacy-client-v0.9.8` (object c6c948cbaf77b961643267379a826d002db40853) and `legacy-server-v0.1.1` (d651fce8d4beab7786839fa3a5e37cbe6ee64729) all peel to the base. No tag push.
- Preflight. Metadata for both Android signing secrets exists. The public client-v0.9.8 ANDROID-SIGNATURE.txt SHA-256 is f3b001e35be832185f44fa115dccc3033cfbff0b7bb91f2cae819b7608abe896. Compare the CI private key entry certificate on trusted push only. Do not expose signing material or claim an install test until P4.
- Windows DPI. Probe GetDpiForWindow on every available monitor in a per-monitor-aware thread. If the hosted image lacks 96, 144 or 192, use isolated, ephemeral self-hosted interactive Windows sessions preconfigured at those DPIs. Measure each HWND again before UI Automation. No simulated substitute or untrusted PR on a privileged runner.

## Scope and evidence

Only 1.1–1.8 are authorized. Server and client are both 1.0.0-dev.1. No release or real VPN change. All refs above were checked using git cat-file and rev-parse. The base-to-candidate file inventory is reproducible with git diff --name-status f536226ed9264ec9c32eedd220a06a830ee56898 HEAD. Every run below is an intermediate result until the full run is recorded.

| Work | Files | Evidence |
|---|---|---|
| 1.1, 1.2 | VERSION, client/VERSION, scripts/ci/dpi.ps1, this ledger | [1b29d02868f07c6038c36a502c7c52c13ff928b4](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51633343680) passed. The 0.9.8 PrivateKeyEntry certificate matches the published fingerprint. Hosted windows-2025 returned 96 DPI with an interactive desktop. 144/192 were unavailable. |
| 1.3 | spec/*.json, generated Go, Python, C#, Kotlin and SVG, scripts/gen_spec.py, scripts/ci/validate.py | Byte reproducibility, drift, malformed inputs, registry override, token and version checks. Override scanning covers named definitions, excluding the synthetic physical adapter fixture. Legacy runtime replacement remains P2–P4. |
| 1.4, 1.5 | vpnctl.py, scripts/deployment.py, Dockerfile, compose.yaml, scripts/container_smoke.py, tests/compose_lifecycle.py, scripts/vps_egress_firewall.nft | [057b8f31f22f89f896f0ad8e696166c9bb9e25b2](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51635659113/job/159605579866) passed mounts, ports, live termination, denial, positive controls and rollback. Bob reconnected within 887 ms for Xray and 940 ms for Hysteria in the loopback fixture. nft harness failed at sysfs link lookup. |
| 1.5 correction 1 | scripts/ci/firewall.sh | [2da12bb5f8050d5016abf50a1593f2696d576b7d](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51635858584/job/159606243170) passed the entire Docker suite including namespace-local link lookup and packet counters. No checks removed. |
| 1.6 | SERVER_UPGRADE_v1.md, scripts/release_bundle.py, scripts/package.py | The CI fixture boots the 0.1.1 configuration with pinned binaries, migrates into the new containers and checks old client credentials, pin continuity and a rollback retaining revocation. ACME tests cover profile bindings, state permissions and CA import. No external CA issuance. |
| 1.7 | spec/golden, Windows ProfileReader, Model, TunSupport, PolicyIR and golden project, Android Imports, PhysicalNetworks, PolicyIR and GoldenTest | [cd73a0d1b58299b1b0c4d111ddb8cd3a4c14a715](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51635131271) passed Windows build, C# and JVM checks with 29 routing vectors (both input orders) and 21 import vectors. Android also checks links. The new decision compiler is a contract. Production capture, retained guards and Inspector integration are future work. |
| 1.8 | client/release, Android build, .github/workflows, scripts/ci | Strict package inventory, stage without publish, both ELF architectures in AAR and debug APK plus remove/swap negatives. Do not infer a signed update test. |

## Decisions before implementation

- 1.x requires a literal VPS IP and preserves independent TLS identity. No DDNS or physical DNS bootstrap, including Diagnose. Ordinary background health checks cannot send direct external probes. Physical diagnostics require explicit user action. OS disagreement cannot veto verified VPN or recent healthy passive RX.
- Planned Cancel, Paused, Reconnect and rule changes require zero TunnelOnly leakage and continuous policy_direct. A sole-core crash retains zero leakage and permits a bounded policy_direct outage. Proposed policy_direct_recovery_ms is 10000, measured from observed crash to a successful direct transfer. This budget is a design choice pending owner review.
- A switch to Proxy keeps TunnelOnly locked. Windows must prove DNS containment at the requesting app and the shared Dnscache broker without breaking unrelated apps. Test cached and uncached A/AAAA and direct DNS with independent controls. A filter on the requester alone cannot prove broker attribution. If this cannot be proven, refuse the transition and keep the protected TUN until a verified alternative is available. Never block all svchost. Process creation events with parent identity, creation time, PID reuse checks and snapshot repair precede family classification.
- Android automatic exclusion requires an identified unambiguous Bypass UID, no mandatory site restrictions or device-wide DNS Shield. Windows per-app Bypass remains policy_direct. Only verified route exclusions can report os_excluded. The Inspector must record the effective mode and reason.
- Windows F2 measures OS signal to UI, strictly below 3 seconds. Log NCSI observation delay separately. Before P4 use ephemeral isolated interactive Windows runners at 100/150/200 percent with HWND verification and no fork PRs. Do not count synthetic DPI. Recheck the Android signing identity and run an in-place signed 0.9.8 upgrade before P4 sign-off.

## Gate 1 procedure

Local Fast Gate passed. Checked both tag object types and all three peeled refs, python scripts/gen_spec.py --check, scripts/ci/validate.py specs and contrast, scripts/ci/test_scope.py (3), python -m unittest discover -s client/release (13), server unittest discovery (19 passed plus one Linux permission case deferred to Ubuntu), actionlint on all workflows with shellcheck and pyflakes disabled, git diff --check. The first registry scan also flagged a synthetic MTU and its own negative fixture. Scoped it to production assignments and kept the negative case. Local SDKs were unavailable. C# and JVM execution are hosted. No local Docker, device, adapter or package operations.

Only git push --no-follow-tags origin HEAD:refs/heads/reforge/v1-peregrine is used. A gate subject reforge(p1): gate 1 or a 1.0.0 candidate requests all 24 roles. Check gh run watch RUN_ID --exit-status, the complete jobs API and matching head SHA. A skipped, stale, cancelled or missing job invalidates the gate.

The 17 future-phase roles are regression checks only. Windows uses real builds, path and model fixtures, health and recovery mocks, and a monitor-aware HWND. Android roles check selected executed JVM test cases in the exact run's XML, tied to the source SHA. Other roles compile Go bindings, run loopback cores, verify design tokens and inspect synthetic release inputs. None certify production kill switches, actual UI clicks, ETW, network transitions, physical DPI switching, emulator behavior or installed upgrades.

## Gate 1 evidence • 25 December 2026 (Asia/Shanghai)

[Run 51637132105](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105) on 8be0321096de7bcc409ed41d1134599e5908e02b completed successfully on attempt 1. The watcher exited 0. The Actions jobs API returned all 24 distinct expected IDs on the same SHA with success and no missing, skipped or cancelled jobs. The following receipt is documentation only. [Changed files from the frozen base](https://github.com/kittawat-thongpud/personal-vpn-server/compare/f536226ed9264ec9c32eedd220a06a830ee56898...8be0321096de7bcc409ed41d1134599e5908e02b).

- Ubuntu ran all 20 server tests, including POSIX group enforcement. The actual scratch containers used separate read-only config directories. Hysteria switched from pinned UDP 443 to the ACME profile's UDP 443 plus TCP 80 and back to UDP 443. The test used ephemeral host loopback bindings.
- During revoke-device --apply, both service start timestamps advanced. The revoked device lost data transfer on both existing streams and could not authenticate again. Timed from the start of the command, the other device reconnected within **707 ms on Xray** and **759 ms on Hysteria**. These are upper bounds on this fixture, including client launch, with no production SLA implied. Rollback retained denial.
- Both tunnel cores denied a private mapped target and private IPv4 fixtures. Go normalizes mapped addresses. The raw mapped prefix is in DENY_CIDRS and the optional nft template, excluded from the core CIDR array to avoid blocking ordinary IPv4. The isolated ingress test recorded one drop for each of two mapped representations, ULA, LAN and metadata and zero drops for the allowed control. A normalized public IPv4 destination is subject to IPv4 rules. No claim of preserving its original address notation after normalization.
- The C# console exercised all shared cases on windows-2025. The Android job executed the JVM golden suite and built a debug APK. Each AAR/APK contained both ARM64 and x86_64 ELF objects. All eight missing/wrong-architecture negatives failed as expected. The signed 0.9.8 upgrade remains a separate device test. The preflight certificate and 96 DPI result repeated on this SHA.
- No manual production deployment, signed release or Phase 2 runtime changes. The first Gate 1 run passed with no gate retries after the development fixture correction documented above.

| Job and logs | Result | Scope |
|---|---|---|
| [p1-android-abi](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585246) | success | Phase 1 |
| [p1-baseline](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610498205) | success | Phase 1 |
| [p1-policy-import](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585274) | success | Phase 1 |
| [p1-release-policy](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585263) | success | Phase 1 |
| [p1-server-integration](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585136) | success | Phase 1 |
| [p1-server-unit](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585449) | success | Phase 1 |
| [p1-spec-version](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585388) | success | Phase 1 |
| [p2-android-runtime](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159611439234) | success | Baseline only |
| [p2-core-unit](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585437) | success | Baseline only |
| [p2-leak-cancel](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159611439273) | success | Baseline only |
| [p2-platform-unit](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585266) | success | Baseline only |
| [p2-windows-runtime](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585371) | success | Baseline only |
| [p3-android-uid](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159611439250) | success | Baseline only |
| [p3-app-family](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585661) | success | Baseline only |
| [p3-diagnostics](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585441) | success | Baseline only |
| [p3-failure-live](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585071) | success | Baseline only |
| [p3-recovery-unit](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585393) | success | Baseline only |
| [p4-android-ui](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159611439245) | success | Baseline only |
| [p4-click-cancel](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159611439213) | success | Baseline only |
| [p4-docs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585682) | success | Baseline only |
| [p4-stage](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585762) | success | Baseline only |
| [p4-token-surface](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585651) | success | Baseline only |
| [p4-upgrade-package](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585614) | success | Baseline only |
| [p4-windows-ui](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105/job/159610585605) | success | Baseline only |

## Phase 2 • 1.0.0-dev.2 • historical NO-GO

The owner authorized continuous work through Gate 4 subject to the two-fix stop rule. No deployment, main or legacy changes, public release or version promotion. Phase 1 notes above describe the original scope. Updated decisions follow.

- LocalSystem owns the core, adapter and WFP. The standard UI owns only HKCU proxy changes. No token impersonation. The crash-only policy_direct recovery budget is approved at 10,000 ms with zero TunnelOnly leakage. Planned transitions still require uninterrupted policy_direct. No automatic external off-tunnel probes. Report the actual bypass_mode.
- Keep x86 as well as x64. Both pinned Windows builds succeeded. Gate 4 must test WPF 100/150/200% scaling and per-monitor-v2 at hosted 100% OS DPI. Native 150/200% visual checks are optional. The real signed 0.9.8 APK upgrade remains mandatory.
- Local Fast Gate before the native change and again before the second targeted retry passed. Commands and scope match the Phase 1 local list, including 3 scope tests, 13 release tests, 19 server passes and one Linux-only skip. The fast checks do not execute the privileged guard. No local network mutations, packaging, Docker or device tests.
- Development runs below are path-scoped. None is a 24-job Gate 2 pass.

| Check | Commit and hosted evidence | Result |
| --- | --- | --- |
| 2.1 shared wrapper | [768349744f2be7fd757eaeb0075e2f5261a43752](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51639001931) | 11 selected jobs succeeded. [Windows](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51639001931/job/159616798588) built both GOARCH targets with with_gvisor,with_quic,with_utls and ran CloseDeadline, trace, anchor, Hysteria and route checks. [Android](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51639001931/job/159616798700) passed the pinned native build, JVM suite, debug APK and ELF checks. |
| Initial P2-11/P2-15 | [5ba49a1e5ed9915480d845dc3f2be2a482947534](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51639580707/job/159618750535) | Failed positive control. The isolated resolver received A/AAAA but the client returned IPv6 NoData before installation. No verdict on isolation from this run. |
| Fix 1 | [f74632badd01eea10849737bffb89da1783c69b9](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51639947190/job/159619946251) | Added an ephemeral documentation IPv6 prefix on loopback and explicit GetAddrInfoW family hints. Both controls passed. Two ALE_APP_ID filters denied TCP4/6 for locked.exe. Warm cache generated no packets. Fresh name still sent A/AAAA to the test resolver. P2-15 failed. |
| Fix 2 | [e59522990821acd41fbdedf6fcfa7fcfb09c5df9](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51640480863/job/159621699368) | **Failed P2-15** in p2-platform-unit at 2026-12-24 18:07:29 UTC. Added original ALE identity alongside current identity, recorded socket owner while answering, and added a refusal check before switching modes. Independent control remained usable. |

### Gate 2 escalation • stopped on the same required check after two fixes

The step “P2-11 and P2-15 · isolated Windows DNS Client with per-app WFP locks” failed on all three scoped runs above. The first retry corrected the positive control, the second addressed the exposed isolation failure. No third attempt, skipped assertion or full Gate 2 closure. Phase 3 and Phase 4 have not begun.

- [PhysicalGuard.cs L51–61](https://github.com/kittawat-thongpud/personal-vpn-server/blob/e59522990821acd41fbdedf6fcfa7fcfb09c5df9/client/windows/app/PhysicalGuard.cs#L51-L61) installed four ALE filters, APP_ID and ORIGINAL_APP_ID for IPv4 and IPv6. The locked caller (PID 4408) received AccessDenied on TCP4 and TCP6. On a new name the simulated resolver still recorded query types [1, 28]. Both UDP sockets belonged to the Dnscache service (PID 1448), also used by the allowed control. A warm cache hit had no new packet. After removing the guard, direct TCP and both DNS queries worked.
- [guard.py L84–97](https://github.com/kittawat-thongpud/personal-vpn-server/blob/e59522990821acd41fbdedf6fcfa7fcfb09c5df9/client/windows/guard-test/guard.py#L84-L97) stopped on Dnscache egress. These packets reached the isolated Windows runner's 127.0.0.53 resolver for a random .test namespace. They do not demonstrate public DNS or physical NIC leakage on a user device. They do invalidate assurance based solely on executable ALE blocks. No global block of svchost or Dnscache. The preflight refusal cannot certify simultaneous Proxy and TunnelOnly support.
- Decision required. Restrict Proxy while active or requested locks exist and preserve the previous TUN, with explicit disconnect to unlock, or require a separately isolated execution and DNS boundary for locked apps before allowing concurrent Proxy. The first option changes simultaneous mode support. The second requires a new isolation design and proof. Either needs full retained TUN and physical packet tests before GO. Do not infer a secure TUN from this preflight.
- The failing job is final even if the parallel Windows build finishes successfully. Only the ledger was updated after the stop.

Code paths under review include core/singbox, spec, scripts/ci/scope.py, client/android/build-native.sh, client/windows/{app,baseline,guard-test,build-tun-core.ps1,package.ps1} and .github/workflows. The new core package and the old desktop backend are not interoperable yet. Do not install this development snapshot. SessionChannel is a draft transport and ACL, not an integrated service.

## Phase 2 resumed • Option A • Gate 2 NO-GO

Owner decision after e595229. TunnelOnly requires TUN. The UI, imported configuration, service and running session must reject Proxy with a lock in either policy generation. While Proxy is selected the lock action is unavailable. The prior Proxy concurrency requirement in P2-15 is superseded by this rejection contract. No kernel callout or injection.

The LocalSystem PersonalVpnService owns the Wintun LUID and WFP session independently of the core. Before Connecting, block locked executable egress outside that LUID, confine the DNS Client service to 172.28.255.2 on Wintun, deny non-TUN 53/853 except the verified core, and flush the resolver cache. Keep the same filters through all recoveries, crash, Cancel and Paused. Flush on teardown and release only on explicit Disconnect. No shared svchost-wide block. Require zero physical A/AAAA, TCP and UDP deliveries with positive controls. Planned policy_direct traffic must continue. Unplanned recovery from core death must complete within policy_direct_recovery_ms, including a successful transfer. Distinguish OS routing from policy_direct in evidence. No Gate 2 GO until all 24 jobs succeed for one SHA.

### Option A qualification

Local Fast Gate passed before the first run and during the client migration. Scope and Linux-only skip match the earlier Phase 2 entry. No local adapter, WFP or proxy changes. Version 1.0.0-dev.3.

- [7a5628fd940af5f94fcc81b9443d799e90e4ce8f](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51648049595) ran 12 relevant jobs. 11 succeeded. The [P2 platform job](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51648049595/job/159646909156) passed the ProxySafety policy checks, built the native x64 core and started the LocalSystem service. The original GetAddrInfoW A/AAAA positive control worked. Before installing any guard, the separate non-TUN packet sink recorded all eight IPv6 cases and none of the eight required IPv4 cases. The test correctly rejected this invalid control. The real NIC was not tested.
- The hosted test uses production service, WFP, adapter and application classification code. LabNetwork limits the route to a synthetic prefix, replaces upstream DNS and the direct target with controlled local receivers, and suppresses external verification. A successful Verifying-state test would establish containment and local policy_direct reachability only. It cannot demonstrate a live VPS connection or certify full Gate 2.
- Fix 1 [eb70a56681bb7a20006736277b1c79961c2fbd08](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51648927675/job/159649879122) bound both controls to the isolated second link and added host routes on that link. The sink received 16/16 distinct TCP/UDP controls. Under LocalSystem PID 10028, Verifying PID 8404 and the crash sample both recorded zero sink packets and no forbidden A/AAAA. The authorized DNS path reached the mock via core PID 8404. After taskkill, generation 6 hit RetryExhausted at PersonalVpnService.cs L230. No recovery receipt, Paused or post-disconnect proof. Stop-Service also reported failure. There was no per-start native error in this build.
- Fix 2 addresses a possible restart conflict in the pinned Windows addRouteList path. Reuse only the same service-owned LUID, destination, gateway, metric and infinite lifetime. Preserve existing matching addresses and remove owned rows on graceful close. Trace core exit and synthetic startup failures, verify SCM shutdown and late resolver packets, round elapsed milliseconds up and keep the original 10,000 ms ceiling. The hypothesis requires runner verification.

### Gate 2 escalation • Option A • NO-GO after two targeted fixes

**Stop at d9cb2dd5818d77c48fc4a3c7d10955351541b2a9**. Local Fast Gate and docs passed (the existing Linux-only skip remains). [Scoped run 51650409532](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51650409532) completed with 8 succeeded, 1 failed and 15 out of scope. The [p2-platform-unit job](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51650409532/job/159654838001) failed in the same required P2-11 / P2-15 step for the third run. Windows x86 and x64 core builds, policy rejection and the Python assertions passed. The job did not. No third fix, full Gate 2 run, Phase 3, Phase 4 or promotion.

| UTC on 2026-12-24 | Evidence from the hosted Windows runner |
| --- | --- |
| 19:17:03–19:17:55 | LocalSystem service PID 896. Before protection, 16 distinct non-TUN packet controls and working A/AAAA. Verifying under PID 2552, lock count 1. Prewarmed and fresh locked lookups sent no queries to the forbidden resolver. The via-TUN control returned both families. |
| 19:17:56–19:18:46 | Forced child termination. Reconnecting reported zero core PID and one lock. Replacement PID 856, generation 2. First successful policy_direct round trip in **2,628 ms** of 10,000. The crash-spanning and post-restart samples saw no forbidden A/AAAA or IPv4/IPv6 TCP/UDP sink packets. |
| 19:18:46–19:19:13 | Cancel retained PID 856 and one lock in Paused, with working policy_direct and via-TUN control. Zero forbidden packets at the sink. Explicit Disconnect returned zero locks. Both GetAddrInfoW families and TCP controls worked again. Python printed PASS at 19:19:13.186 UTC. |
| 19:19:13–19:19:14 | [guard.ps1 L38–66](https://github.com/kittawat-thongpud/personal-vpn-server/blob/d9cb2dd5818d77c48fc4a3c7d10955351541b2a9/client/windows/guard-test/guard.ps1#L38-L66) reported Running, AcceptStop True, then ControlService FAILED 1061 at L50. About 691 ms later SCM reported Stopped with exit 0, PID 0. The restarted core exited 0. The pwsh step exited 1. |

The failed native stop was the last external command. Its status can propagate through the [GitHub Actions PowerShell wrapper](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#exit-codes-and-error-action-preference). The log does not identify the cause of the SCM discrepancy. Do not clear LASTEXITCODE or discard 1061 as a workaround.

These are scoped mock-link and resolver samples. They do not certify a physical NIC, every state, existing flows, child processes, live internet, or a service crash. The [current service guard](https://github.com/kittawat-thongpud/personal-vpn-server/blob/d9cb2dd5818d77c48fc4a3c7d10955351541b2a9/client/windows/app/PhysicalGuard.cs#L37-L52) outlives the child in a dynamic WFP session. It has not yet implemented [persistent WFP objects](https://learn.microsoft.com/en-us/windows/win32/fwp/object-management) and owner-only recovery across service loss. This remains open even if cleanup is fixed.

**Decision requested.** Authorize a fresh bounded investigation of the SCM control/status transition, require verified clean stop and cleanup without suppressing native errors, then complete service persistence and the remaining Phase 2 tests under Option A. Alternatively keep this snapshot stopped until the service and test teardown have been independently reviewed. Maintain the packet, recovery and 24-job requirements in either case. Only this ledger changed after the stop.
