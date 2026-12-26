# Personal VPN server benchmark · Phase 4

[All measurements, workflows and exact revisions](MEASUREMENTS.md) · [Phase 1](../phase1-103/README.md) · [Phase 2](../phase2-103/README.md)

## Decision

**Keep production unchanged.** The best server candidate for a separate trial is a 1 MiB receive budget on Hysteria forwarding sockets. First confirm where the real drops occur. Raising the receive ceiling alone leaves the forwarding sockets at 208 KiB in this lab. A global increase in the default would affect unrelated sockets on a small host.

Treat application traffic as additional health evidence, measure RTT on recently active sockets, and distinguish a dead client process from a lost path before restarting. The tests cover Ubuntu runners and the project's pinned transports. No service, client app, live machine or release was modified.

## What the field data changes

The Phase 3 read-only observation supplied the baseline. The Linux lab reproduces the settings below with disposable accounts and local endpoints. The private snapshot and any connection details stay outside this repository. This report includes only numeric calibration inputs and lab results.

| Field measurement | Lab use |
|---|---|
| One vCPU, 1 GiB VPS | Both VPN server processes share one CPU and a combined 1 GiB cgroup. The OS and clients run outside that limit. |
| BBR on active REALITY sockets, FQ-CoDel on the actual interface | Keep BBR and FQ-CoDel. The system default queue setting alone would have suggested FQ. No aggregate link rate is assumed. |
| 212,992-byte receive and send ceilings | Check effective sizes with kernel socket counters. QUIC starts with 425,984 bytes for each direction. The UDP forwarding flows start with 212,992 bytes. |
| 112.6 ms recent and 355.8 ms idle median RTT | Delay encrypted packets by 56.3 ms per direction. Give the 15 idle REALITY streams a 112.6 or 356 ms path history. |
| Host transmit median and high five-second rate, plus longer-term high | Test 1.05, 12.76 and 56.50 Mbps. Use the last as a stress point. It does not establish a link capacity. |
| Hysteria transmit rates during three receive-error intervals | Compare 2.47, 3.54 and 4.85 Mbps with smooth and grouped traffic. The sub-second burst timings are synthetic. |

The observation recorded UDP receive-buffer errors, with no new drops observed on the encrypted listener in the follow-up. Other sockets had elevated counters. The samples cannot identify the exact original socket, direction or burst. Rates are payload targets derived from averages across interfaces and protocols. No production traffic was replayed. The lab cannot infer the actual mobile path, the number of subscribers or the deployed binary digests.

## Hysteria 2 · two independent receive paths

The [primary matrix](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51927340235) pairs five sizes across 1, 5 and 20 accounts, two directions and five load patterns. The [follow-up](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51928283579) changes both kernel knobs separately at the field rates. All comparisons rotate order over five jobs. Every arm verifies actual socket sizes before and after the measurement.

### One downstream flow

For the same 4.85 Mbps average, all arms delivered every frame under smooth pacing. Under synthetic 250 ms arrival groups, the baseline missed frames in all five repeats. The table shows the [follow-up](cross.csv), pooled over five repeats per arm. Latency is the median of the per-window p95 for received frames.

| Maximum | Default | Actual listener / forwarding receive KiB | Missing / 18,185 | Miss % | p95 ms |
|---|---|---:|---:|---:|---:|
| 208 KiB | 208 KiB | 416 / 208 | 2,465 | 13.555 | 133.04 |
| 1 MiB | 208 KiB | 2,048 / 208 | 2,502 | 13.759 | 132.40 |
| 1 MiB | 1 MiB | 2,048 / 1,024 | 0 | 0.000 | 157.11 |
| 4 MiB | 208 KiB | 8,192 / 208 | 2,469 | 13.577 | 130.75 |
| 4 MiB | 4 MiB | 8,192 / 4,096 | 0 | 0.000 | 162.28 |

The independent primary test held the listener at baseline and changed the forwarding budget only. Misses fell from **2,797/18,185 to 0/18,185** with 1 MiB. The baseline forwarding drop counter increased by exactly 2,797. The listener counter stayed flat. The pattern is repeatable for that workload. At 3.54 Mbps the follow-up baseline dropped frames in just one of five repeats. At 2.47 Mbps no drops occurred. The lab reproduces a possible mechanism for the field observations without proving why they occurred.

Larger queues can delay delivered traffic. In the primary 56.50 Mbps, 40 ms downstream burst test on one account, 1 MiB missed 6.96% with p95 **69.8 ms**. At 4 MiB this became 6.74% and **280.6 ms**. At 8 MiB it became 4.15% and **454.9 ms**. Each delay distribution excludes lost frames. Increasing every socket to 4 or 8 MiB would carry a latency and memory risk.

### Shared listener and multiple users

The [main experiment](udp.csv) uses a fixed aggregate offer. Twenty accounts split that traffic across twenty forwarding sockets but share a single listener. Upload burst grouping happens after encryption. The lab uses ephemeral service ports with the same roles as the public listeners.

| 56.50 Mbps scenario | Accounts | Frame misses, 208 KiB → 1 MiB | One-way p95 ms | Adjacent variation p95 ms |
|---|---:|---:|---:|---:|
| Encrypted upstream, 40 ms groups | 5 | 12.58% → 3.72% | 142.8 → 130.3 | 0.73 → 0.74 |
| Encrypted upstream, 40 ms groups | 20 | 9.52% → 0% | 97.6 → 97.6 | 3.01 → 36.00 |
| Encrypted upstream, 140 ms groups | 20 | 43.64% → 0.40% | 796.1 → 284.1 | 2.86 → 2.85 |
| Forwarding downstream, 140 ms groups | 5 | 23.45% → 0.32% | 84.7 → 240.2 | 1.29 → 1.15 |
| Forwarding downstream, 140 ms groups | 20 | 0% → 0% | 75.6 → 76.1 | 2.44 → 2.46 |

The 20-account, 40 ms upstream case had 20,238 listener drops at baseline and zero at 1 MiB. More frames survived, including adjacent pairs across a burst boundary. Conditional variation can therefore rise even when delivery improves. With 140 ms grouping there were 384 listener drops at 1 MiB and zero at 2 MiB, where 0.26% of end-to-end frames were still missing. In the single-account 4.85 Mbps upstream burst case, all 12,066 baseline misses coincided with client relay drops and zero listener drops. Increasing the server ceiling cannot correct every source of loss.

Across 925 UDP trials all 5,550 concurrent stream checks returned data, including during high datagram loss. HTTP or stream liveness alone cannot certify UDP delivery. No duplicate frames or qdisc drops were recorded. Maximum observed per-window average server CPU was 52.1% of one core and the highest sampled cgroup charge was 30.74 MiB. These six-second offers do not measure long-term capacity or allocator behavior across many idle users.

## REALITY · current latency versus idle history

In [96 measurement windows](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51927504320), the five-second activity filter was closer to the independent echo in all 48 trials with slow idle history. The median absolute error fell from **233.19 to 0.66 ms**. With matching history the improvement was smaller, 4.89 to 0.59 ms, and occurred in 39 of 48 trials. This improves reporting only.

| 12.76 Mbps, slow history | Retransmitted per 100 outgoing segments | All TCP p50 ms | Recent TCP p50 ms | Interactive echo p95 ms | Delivered Mbps |
|---|---:|---:|---:|---:|---:|
| No induced loss | 0.00 | 345.95 | 114.33 | 112.96 | 12.64 |
| 0.55% per direction | 0.47 | 345.97 | 113.60 | 112.91 | 12.60 |
| 1.10% per direction | 1.01 | 349.74 | 113.18 | 113.02 | 12.47 |
| 3.00% per direction | 2.71 | 345.99 | 113.27 | 427.64 | 12.36 |

Monitor recent TCP RTT alongside retransmission deltas and an application tail-latency measure. All 1,920 established sockets survived their observation windows. Retaining a connection says little about stalls. The field retransmission ratio near 1.11% uses outgoing segments as the denominator. The injected per-direction loss probabilities provide sensitivity checks only. There is no direct conversion between the two.

## Health and recovery

The [64 health scenarios](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51927253389) paired monitor-only decisions with decisions that also see two user challenges. A third user was held out. In all eight selective observer failures the monitor-only method raised an alarm while the held-out user still succeeded. The combined method identified all eight observer failures and all eight single-user faults. When all user paths failed but monitors succeeded, the combined method reported unavailability in 8/8 trials. Without recent user evidence and with failed monitors it correctly left the cause unknown. Simulated challenge results are stronger evidence than raw byte counters. No rule initiated a restart. Preserve process-exit recovery and keep these signals advisory.

The [recovery comparison](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51926965532) mixed REALITY and Hysteria 2 at two and twenty accounts. It measured time from path restoration to the first verified response.

| Scenario | Existing process, new stream first | Immediate client restart |
|---|---:|---:|
| 5, 15 and 60 second outages, success | 264/264 | 264/264 |
| Combined median | 345.64 ms | 642.87 ms |
| Combined p95 | 353.12 ms | 759.77 ms |
| Dead client process, eventual success | 88/88 after fallback | 88/88 |
| Dead client process, p95 | 3,743.70 ms | 730.87 ms |

After a minute offline, 44/44 previous REALITY streams and 0/44 previous Hysteria streams worked. Opening a new stream on the running process restored service for all 88. A stopped process instead needs immediate recreation. A blind three-second trial delays that recovery. The benchmark starts with a known fault and uses group fallback. Device network detection, OS capture, DNS and the shipping reconnect timers need separate client validation.

## Scope of the evidence

The six accepted CI workflows completed 60 jobs, including one calibration job. The [measurement appendix](MEASUREMENTS.md) includes pilot exclusions, paired results, compressed records, SHA-256 checksums and the offline replay command. The test changes are confined to benchmarks and their workflows. All reported increases and decreases describe this bounded lab workload. Measurements within one runner share the same CPU and kernel. Treat the job repeat as the comparison unit.

## Before any production change

1. Observe more busy periods. Correlate new receive errors with listener and forwarding socket counters using a stable socket identity. Retain only aggregated counts. Record active flows and dropped sockets that closed between samples.
2. If forwarding pressure recurs, test a scoped 1 MiB receive target on a staging service with the exact deployed build and a verified effective socket budget. Measure memory at the observed flow count, interactive p95, jitter and delivered frames. Leave global defaults alone. Consider a listener-only trial separately if listener drops are confirmed.
3. Validate fresh-stream recovery in the real clients with process-state checks, handovers, cancellation and existing leak protection. Keep monitor decisions advisory until they agree with application-level observations.
