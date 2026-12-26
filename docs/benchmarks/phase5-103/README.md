# Personal VPN server and client · Phase 5

[All measured comparisons, original CI runs, revisions and checksums](MEASUREMENTS.md) · [Phase 4 reference](../phase4-103/README.md)

**Decision. Keep the live VPS and both distributed clients unchanged.** The staging profile for Hysteria forwarding is worth a controlled trial if fresh telemetry confirms drops on those sockets. The listener has a separate workload and requires separate evidence. The client recovery changes warrant device trials before rollout. No changes were applied to the live host, Compose services, published images or release channels.

## Implementation order

| Priority | Server | Windows and Android |
|---|---|---|
| P0 | Attribute UDP drops by socket lifetime. Compare stock with a source-pinned staging build and an opt-in 1 MiB effective receive budget on forwarding sockets. | Use new protected traffic after a failed monitor to recover an already verified session. Check ownership and try a fresh stream on a running core once before discarding a viable transport. |
| P1 | Test the shared QUIC listener separately and together with forwarding. Split recent TCP RTT from idle history and classify monitor faults with independent application evidence. | Verify bounded fallback and handover, cancellation, authentication failures and capture protection. Compare live-process and dead-process recovery against both Phase 4 policies. |

The primary comparison uses a fresh stock control on the same runner as the candidate. The historical reference comes from the Phase 4 archives and is shown separately. Runner scheduling and CPU model can change across jobs. Each UDP workload has five independent jobs with a rotated arm order. The timing and health workloads have four repeats, with both protocols where applicable. Measurements from accounts in the same run are correlated.

## P0 · Hysteria 2 downstream

The one-account 4.85 Mbps workload sends synthetic groups every 250 ms. The primary stock control missed 2,446 of 18,185 application frames. The forwarding drop counter rose by exactly 2,446. The listener-only treatment missed 2,458, and the staging build with its feature off missed 2,368. The scoped forwarding treatment delivered all 18,185 frames, at a cost of 20.36 ms in median per-window p95 delay versus stock. The delay metric describes received frames only.

An independent downstream repeat at 4.85 Mbps went from 2,826 missing frames to zero. With smooth pacing at 2.47, 3.54 and 4.85 Mbps, stock and F already delivered every frame. Enlarging a socket is therefore unlikely to lower ordinary path latency. All five repetitions of both 4.85 Mbps burst workloads favored F for delivery. The 250 ms grouping is synthetic. No live burst profile was captured.

### Scope of the staging build

[Build recipe](../../../server/staging/build.sh) · [Linux socket hook](../../../server/staging/budget_linux.go) · [Exact upstream edits](../../../server/staging/prepare.py)

The experimental build uses Hysteria 2.13.0 at revision `ca8fbd874fd6ca82413948de6dc5924405e103e1`. The patch requires a clean pinned checkout. It covers the direct, bound and dual-stack UDP constructors and the default server outbound. The lab exercises IPv4 forwarding. It verifies actual listener and outbound sizes with kernel counters. It also checks that independent target sockets retain their original budget. IPv6 forwarding and other outbound implementations require separate qualification.

| Arm | Hysteria executable | PVPN_RX_PROFILE | Listener effective KiB | Forwarding effective KiB |
|---|---|---|---:|---:|
| A | Stock | Unset | 416 | 208 |
| R | Rebuilt | Unset | 416 | 208 |
| F | Rebuilt | forward | 416 | 1,024 |
| L | Rebuilt | listener | 2,048 | 208 |
| FL | Rebuilt | both | 2,048 | 1,024 |

The disposable VMs allow a larger receive ceiling during socket creation while keeping the default at 212,992 bytes. The listener is checked after QUIC initialization. Linux doubles the receive request on readback. The field ceiling of 212,992 bytes cannot support F, which needs at least 524,288, or L, which needs 1,048,576. Clamping fails startup or socket creation. This build must stay off production with the current limits. No global default increase is proposed. The opt-in profile does not change the OS limits itself.

## P1 · Shared listener, jitter and contention

A and B share the same load. F changes forwarding receive size. L changes encrypted ingress. Wins and losses count repeats with more or fewer delivered frames than A. Delay, jitter and stream echo are medians of per-window p95s. Adjacent variation uses only delivered pairs on the same user flow. Grouping and the distribution of missing frames affect that measure.

| Path | Users | Mbps | Batch ms | P4 miss % | A miss % | B miss % | p95 ms A → B | Jitter p95 A → B | Echo p95 A → B | Wins / losses |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Down · F | 1 | 4.85 | 0 | 0.000 | 0.000 | 0.000 | 56.71 → 56.69 | 0.09 → 0.10 | 118.38 → 122.26 | 0 / 0 |
| Down · F | 1 | 4.85 | 250 | 15.381 | 13.451 | 0.000 | 135.28 → 155.64 | 1.10 → 1.09 | 125.57 → 125.67 | 5 / 0 |
| Repeat · F | 1 | 2.47 | 250 | 0.000 | 0.000 | 0.000 | 138.03 → 138.98 | 2.22 → 2.23 | 126.72 → 125.95 | 0 / 0 |
| Repeat · F | 1 | 3.54 | 250 | 0.904 | 1.168 | 0.000 | 107.15 → 106.10 | 1.10 → 1.12 | 126.82 → 123.08 | 3 / 0 |
| Repeat · F | 1 | 4.85 | 250 | 13.555 | 15.540 | 0.000 | 135.68 → 158.43 | 1.09 → 1.10 | 122.03 → 125.95 | 5 / 0 |
| Down · F | 1 | 56.5 | 40 | 41.594 | 38.546 | 7.163 | 65.08 → 67.23 | 0.76 → 0.18 | 122.72 → 128.95 | 5 / 0 |
| Down · F | 1 | 56.5 | 140 | 85.770 | 85.177 | 43.740 | 85.05 → 85.70 | 1.08 → 0.97 | 122.54 → 125.90 | 5 / 0 |
| Down · F | 5 | 56.5 | 140 | 23.450 | 25.027 | 0.222 | 85.09 → 236.67 | 1.30 → 1.13 | 122.37 → 125.50 | 5 / 0 |
| Down · F | 20 | 56.5 | 140 | 0.000 | 0.000 | 0.000 | 76.03 → 76.08 | 2.11 → 2.12 | 126.36 → 122.36 | 0 / 0 |
| Up · L | 1 | 4.85 | 250 | 66.351 | 61.353 | 61.342 | 1064.54 → 1065.51 | 1.65 → 1.65 | 406.61 → 406.57 | 1 / 4 |
| Up · L | 5 | 56.5 | 40 | 12.583 | 7.016 | 3.653 | 138.59 → 133.46 | 0.73 → 0.73 | 155.71 → 156.16 | 5 / 0 |
| Up · L | 20 | 56.5 | 0 | 0.000 | 0.000 | 0.000 | 56.47 → 56.47 | 0.08 → 0.09 | 114.48 → 114.44 | 0 / 0 |
| Up · L | 20 | 56.5 | 40 | 9.522 | 3.907 | 0.000 | 97.67 → 97.64 | 35.00 → 36.30 | 158.78 → 159.08 | 5 / 0 |
| Up · L | 20 | 56.5 | 140 | 43.640 | 34.928 | 0.497 | 622.88 → 326.59 | 2.86 → 2.86 | 291.20 → 263.92 | 5 / 0 |

The 20-account upstream 140 ms burst illustrates a possible improvement to both delivery and delay. At 40 ms, delivery improved but conditional jitter went from 35.00 to 36.30 ms. The fresh control itself differed from Phase 4. Compare against A to estimate the treatment effect. On five downstream accounts at 140 ms, improved delivery cost over 150 ms of additional p95 delay.

The one-account upstream 4.85 Mbps burst had 11,157 stock misses and 11,157 client relay drops with no listener drops. At 56.5 Mbps with 140 ms grouping and 20 accounts, L still showed 668 listener drops, 290 relay drops and 96 reader drops. Packets at these layers do not correspond one-to-one to unique application frames. Across the sweep, 83 of 925 windows showed reader drops. The [per-window file](udp.csv) keeps those counters separate. These stress losses cannot all be attributed to the server.

All 5,550 concurrent stream checks returned data even with datagram losses. No duplicate application frames or qdisc drops were observed. All 925 listener and 6,675 forwarding socket observations matched by identity. Peak sampled server memory reached 32.75 MiB and the highest mean CPU over a window was 50.22% of one core. Six-second offers do not predict sustained memory or maximum subscriber capacity.

## P1 · REALITY and the passive observer

[Observer](../../../server/observe.py) · [All TCP comparison cells](tcp-comparison.csv)

The activity selector estimates RTT from established sockets with a send or receive in the last five seconds. The independent reference is the median interactive echo on the same trial. The table shows the median absolute difference in ms. The estimator changes reporting only.

| Run | Idle RTT ms | All sockets error ms | Recent error ms | Recent closer |
|---|---:|---:|---:|---:|
| Phase 4 | 112.6 | 4.89 | 0.59 | 39/48 |
| Phase 4 | 356 | 233.19 | 0.66 | 48/48 |
| Phase 5 | 112.6 | 4.86 | 0.53 | 36/48 |
| Phase 5 | 356 | 233.12 | 0.54 | 48/48 |

For 12.76 Mbps offered and 356 ms of idle history, the table shows Phase 4 → Phase 5. Retransmissions are measured per 100 outgoing segments. The simulated loss is a probability in each direction.

| Injected % | Retrans /100 | Recent p50 ms | Echo p95 ms | Delivered Mbps |
|---|---:|---:|---:|---:|
| 0 | 0.00 → 0.00 | 114.33 → 114.15 | 112.96 → 112.93 | 12.64 → 12.64 |
| 0.55 | 0.47 → 0.41 | 113.60 → 113.35 | 112.91 → 112.89 | 12.60 → 12.57 |
| 1.1 | 1.01 → 0.94 | 113.18 → 113.13 | 113.02 → 112.96 | 12.47 → 12.14 |
| 3 | 2.71 → 2.78 | 113.27 → 113.22 | 427.64 → 271.94 | 12.36 → 12.35 |

All 1,920 TCP sessions survived the 96 windows. The 3% loss case still had long interactive delays despite a near-baseline recent p50. The lower echo tail versus the historical run does not demonstrate a faster TCP stack. Neither the congestion controller nor the queue settings changed.

### What can be measured safely

The read-only observer accepts a listener port, sample interval and sample count in one Linux service network namespace. It runs `ss` locally and emits aggregate JSON only. TCP and UDP deltas use both inode and socket cookie, report opened, closed, reset and untracked sockets, and never transfer counters to a new socket using the same port. Short-lived sockets can still open and close between observations. Consumer output has no addresses, ports, socket IDs, user identifiers or process names. Without an exact forwarding map, a non-listener socket stays in `other`. A forward match in the lab uses the known fixture mapping. The previous VPS snapshot alone cannot attribute the observed receive errors to a particular process or flow.

The advisory consumes three recent samples of independent monitor and verified user outcomes. Only the test harness generates challenges. The observer itself makes no network requests and cannot restart services. Actual use of the advisory requires a trusted source of application outcomes. Do not infer a successful challenge from aggregate byte counts.

Across 128 scenarios, the monitor-only rule alarmed on all 16 selective observer failures while all 64 held-out challenges succeeded. The combined rule identified all 16 observer faults and all 16 single-user faults. With monitors working and all user paths down, it marked 16/16 as unavailable. It returned unknown when both monitors and active user evidence were absent. [Per-fault decisions](health.csv).

## Client recovery

Both apps restrict passive recovery to the same verified generation in Degraded after ProbeUnavailable, with a positive tunneled receive delta measured after the probes within the existing 15-second window. Traffic from verification and policy-direct routes cannot supply the evidence. Cancellation, changed network, missing capture, authentication failures and exit mismatch cannot qualify. Android checks the current VPN capture and keeps a capture failure from being overwritten by a later monitor failure. The first eligible reconnect can try a fresh verification stream on the same living core. A failed retry returns to the existing protected recovery sequence. Android also verifies the compiled plan, network path and excluded UIDs before retaining a core.

Linux transport timings start when the simulated path returns or after a dead process is confirmed. Each row combines two and twenty accounts split between REALITY and Hysteria 2. Live results pool 5, 15 and 60 second outages. Cold restarts all clients. Retain opens a fresh stream and waits for a bounded trial even when the client is dead. Smart inspects process handles before choosing. The comparison uses group fallback, while the apps retain their platform-specific state machines, retry schedules and protection. These Linux p95s exclude outage detection and app backoff.

| Run | Server | Policy | Live /264 | Live p50 ms | Live p95 ms | Dead /88 | Dead p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Phase 4 | stock | cold | 264 | 642.87 | 759.77 | 88 | 730.87 |
| Phase 4 | stock | retain | 264 | 345.64 | 353.12 | 88 | 3743.70 |
| Phase 5 | stock | cold | 264 | 594.96 | 690.05 | 88 | 664.02 |
| Phase 5 | stock | retain | 264 | 345.11 | 350.46 | 88 | 3677.97 |
| Phase 5 | stock | smart | 264 | 345.14 | 350.99 | 88 | 674.29 |
| Phase 5 | forward | smart | 264 | 344.65 | 350.96 | 88 | 660.01 |

The smart policy preserved the fast recovery of the retained process and avoided the three-second dead-process penalty. On stock with 20 mixed users, p95 after path restoration moved from 690.00 to 351.53 ms for REALITY and from 690.24 to 350.17 ms for Hysteria 2. After a 60-second outage, old streams survived on 44/44 REALITY accounts and 0/44 Hysteria accounts in the smart stock arm. All 88 could use fresh streams. The forwarding option made little difference in this stream test.

The [Windows x64 job](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51938001795/job/160581912596) exercised both uplinks with the live service and OS protection. Protected traffic restored the session without another probe or a new core. Forced service termination restored policy_direct in 3.404 s during verification and 3.421 s while paused, within the existing 10 s budget. Guard and teardown checks passed. Windows x86 was a build and native qualification target. The live WFP test ran on x64.

The [Android JVM build](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51938001795/job/160581912617) passed 68 tests across 12 suites. The [Android emulator job](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51938001795/job/160582572907) passed all 11 instrumented tests. Both protocols recovered separate-UID HTTPS on Wi-Fi loss and returned to Wi-Fi with the original TUN. The interrupted-monitor test saw Hysteria traffic resume without tearing down capture. The backoff test stopped probes after five retries. No physical device, real carrier path, signed upgrade or public release was part of this benchmark.

## Verification and exclusions

The [measurement index](MEASUREMENTS.md) identifies the exact commits. The runs cover the calibration, 35 UDP jobs plus build, 28 systems jobs plus build, and five platform jobs. The offline replay uses the committed archives without any service credentials. The separate [evidence audit](../../../tests/phase5_evidence.py) requires temporary access to the original GitHub Actions artifacts and verifies the measured revisions, job names, conclusions and JSON equality. Excluded runs are listed below.

- [Initial UDP matrix](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51935493093) failed the mock destination receive check. The old fixture keyed readings by port across different addresses. The replacement reserves a disjoint destination range and requires its file-descriptor readback to agree with the kernel snapshot. All original windows were excluded.
- [Initial systems run](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51936367971) was superseded and stopped after a 19-versus-20 TCP attribution mismatch. [iproute2](https://github.com/iproute2/iproute2/blob/main/misc/ss.c#L2538-L2543) omits zero-valued send and receive timers. The revised reader requires TCP counters and treats omitted zero ages correctly. The full replacement uses the same strict estimator and counter parity checks.
- [First client build](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51935916489) preceded the Android capture refinement. The [second build](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51936990866) restored cached Windows distribution files without the separate uplink test executable. The final workflow builds x64 from source and verifies both required test executables before running the guard suite.

### Next decision

1. With separate approval, collect a busy-period read-only observation in the relevant service namespace. Check stable socket deltas and concurrent flows before assigning the production error to forwarding or ingress.
2. If the attribution holds, isolate the exact deployment image and its resource limits on a staging host. Verify the effective receive sizes and measure sustained memory, jitter, tail delay and retransmissions. Keep the original artifact available for rollback.
3. Time actual app recovery on Windows and Android hardware across Wi-Fi loss, mobile handover and a stalled monitor. Keep device timing separate from the transport measurement. Do not release from the benchmark branch.
