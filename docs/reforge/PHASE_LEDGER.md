# Peregrine 1.0.0 • Phase 1

**Gate 1 • GO for Phase 1 only** · [24 of 24 passed](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51637132105) on [8be0321096de7bcc409ed41d1134599e5908e02b](https://github.com/kittawat-thongpud/personal-vpn-server/commit/8be0321096de7bcc409ed41d1134599e5908e02b). Phase 2 awaits separate authorization.

Owner authorization ends at Gate 1. No public release, main update or VPS operation.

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

**Stop at Gate 1.** Await owner approval before Phase 2.
