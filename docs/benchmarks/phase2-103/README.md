# Personal VPN server benchmark · Phase 2

[Measurements and job revisions](MEASUREMENTS.md) · [Phase 1](../phase1-103/README.md) · [2,400 matched comparisons](matrix.csv) · [Queue trials](queues.csv) · [Mixed transports](interaction.csv) · [Recovery by client](recovery.csv)

## Decision before deployment

Keep the current VPS, congestion defaults and Docker restart policy. The strongest candidate for another controlled trial is FQ-CoDel with rate shaping at a **known shared bottleneck**. Retain a running client core and try a new application stream first when connectivity returns. Keep authenticated health checks in observation mode. Automated restarts disrupted healthy users in every selective monitor failure.

The nine measurement workflows completed 134 jobs. This counts collection. Missed frames, failed streams, failed health deadlines and incorrect restart decisions remain in the results. The tests used disposable GitHub-hosted runners. No live server, client release or production setting changed.

| Question | Evidence | Recommendation |
|---|---|---|
| Can active users use spare capacity? | Two active users out of 20 received 3.93 Mbps combined with fixed shares and 42.64 Mbps with borrowing. | Reject hard quotas. Evaluate borrowing only with a reliable user identifier. |
| Can queuing reduce jitter? | With 20 users on 50 Mbps, shaping plus FQ-CoDel lowered TCP p95 in 4/4 pairs. Missed UDP frames increased in the harsh 10 Mbps case. | Validate the bottleneck and both directions before choosing any rate. |
| Should either congestion controller change? | TCP BBR improved REALITY throughput under loss and reduced the split between protocols. It also raised tail latency in those conditions. Hysteria’s conservative profile lost fairness under heavy loss. | Keep both defaults. Investigate REALITY BBR together with queue control. |
| Can a watchdog distinguish outages from process failure? | Selective loss of the three monitor paths caused 8/8 false restarts. The unaffected applications lost 40/40 established streams. | Observe and alert only. Keep Docker recovery for an exited process. |
| What restores communication after a path outage? | Opening a new stream on the retained client took 318 ms at p95. Cold restarting took 719 ms. Both achieved 900/900 successes. | Try a fresh stream before restarting. Measure detection delays separately in the actual clients. |

## How to interpret the comparisons

The [congestion matrix](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51910981347) matches every Phase 1 grid point to two new ten-second windows on the same runner. **A** repeats the released server configuration. **B** changes one congestion setting. Each protocol covers 1,200 conditions and 9,120 account attempts per arm. Alternate jobs reverse the block order. The matching variables are protocol, active accounts, nominal RTT, loss, jitter and rate. Individual packets experience independent random impairments.

The [queue](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51912252945) and [interaction](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51912458347) experiments use the project's pinned Linux sing-box client with four 30-second replicates per cell, alternating which protocol carries the interactive measurements in mixed groups. These and the fault tests target specific mechanisms. Only the congestion comparison spans the entire grid. Estimates are descriptive and short repeated windows can vary widely.

Servers share one logical CPU and a combined 1 GiB memory limit. Clients and test destinations use other CPU resources. The endpoints, temporary accounts, injected faults and traffic all stay inside the lab. A separate loopback address per account lets the scheduler classify hosts. A real public address can be shared or change. These trials cannot establish per-credential scheduling, a safe subscriber limit, or performance on an actual mobile route. They also exclude OS VPN capture, device DNS, handover detection and app recovery timers.

## Shared capacity and interactive latency

Twenty active accounts, ten per protocol, shared 50 Mbps, nominal RTT 100 ms, variation 20 ms and configured loss 0.3% per direction. Higher Jain values mean more equal shares. TCP p95 pools successful interactive echoes. UDP variation is the median trial p95 of absolute changes between adjacent echo RTTs. Missing replies do not contribute a jitter sample. Read the missed frame rate alongside jitter.

| Configuration | Total Mbps | Slowest Mbps | Jain | TCP p95 ms | UDP variation ms | Miss % |
|---|---:|---:|---:|---:|---:|---:|
| Phase 1 original | 47.08 | 1.06 | 0.907 | 648.4 | 40.0 | 0.27 |
| A, shared rerun | 46.78 | 1.22 | 0.898 | 827.2 | 38.9 | 0.17 |
| Placement control | 46.99 | 0.92 | 0.800 | 676.4 | 41.5 | 0.40 |
| HTB with FIFO | 44.56 | 0.33 | 0.523 | 371.8 | 62.8 | 0.10 |
| HTB with FQ-CoDel | 44.21 | 1.60 | 0.965 | 338.1 | 27.1 | 0.20 |
| Fixed shares | 40.10 | 1.56 | 0.988 | 310.1 | 23.3 | 0.43 |
| Shares with borrowing | 44.38 | 1.66 | 0.972 | 359.6 | 37.0 | 0.27 |
| CAKE | 44.26 | 1.38 | 0.930 | 382.0 | 30.6 | 0.23 |

For this workload the combined shaping and FQ-CoDel change cut TCP p95 by 59.1% and UDP variation by 30.3%, with 5.5% lower total throughput versus the new A. The original Phase 1 p95 was 648.4 ms and the placement control recorded 676.4 ms in this experiment. The managed queues use 95% of nominal capacity and a different link stage. Isolating the leaf queue at the same rate gives **371.8 to 338.1 ms** for TCP and **62.8 to 27.1 ms** for UDP variation, FIFO to FQ-CoDel. Much of the gross TCP improvement therefore precedes the leaf change.

Three conditions limit a deployment decision.

- With two active accounts and 20 provisioned shares, borrowing recovered 42.64 of the 44.36 Mbps unshaped throughput. Jain was 0.576 with borrowing. Spare capacity alone did not equalize access.
- With 20 independent 50 Mbps links, CAKE at the aggregate cap coincided with 95.14% median server CPU and 447.05 Mbps versus 56.43% and 491.45 Mbps in A. The accounting excludes kernel work outside the server cgroup. Total system cost needs separate measurement.
- With 20 users, 10 Mbps, 300 ms RTT, 50 ms variation and 5% configured loss, shaping plus FQ-CoDel cut TCP p95 from 2,621 to 1,299 ms. UDP misses rose from 14.20% to 23.93%. Moving the link alone produced 32.27% misses. The timing model is a major source of uncertainty here.

## Congestion and mixed traffic

| Protocol and arm | Median Mbps | TCP p95 ms | UDP variation ms | Miss % | Echo and download OK /9,120 |
|---|---:|---:|---:|---:|---:|
| REALITY, historical Phase 1 | 8.84 | 424.2 | 56.9 | 1.86 | 9,106 |
| REALITY A, CUBIC | 8.88 | 424.9 | 58.4 | 1.69 | 9,104 |
| REALITY B, TCP BBR | 45.20 | 631.2 | 43.9 | 1.63 | 9,103 |
| Hysteria 2, historical Phase 1 | 45.18 | 560.0 | 40.0 | 4.34 | 9,120 |
| Hysteria 2 A, standard | 45.02 | 564.1 | 40.0 | 4.33 | 9,120 |
| Hysteria 2 B, conservative | 37.78 | 426.5 | 40.0 | 4.15 | 9,120 |

These aggregate rates describe the selected mix of link speeds. The median of per-pair rate changes was +28.33 Mbps for REALITY and −4.51 Mbps for Hysteria. The direction held in both block orders. TCP BBR delivered more data in 1,021 of 1,200 pairs, and raised TCP p95 in 825 of 1,194 pairs with samples on both arms. REALITY's median paired change in UDP variation was just +0.02 ms despite the difference between aggregate medians. Conservative reduced TCP p95 in 935 of 1,200 pairs and total throughput in 1,064 of 1,200.

In the 240 conditions per protocol with at least 200 ms RTT and at least 3% loss, REALITY rose from 2.94 to 36.03 Mbps. TCP p95 increased from 698 to 972 ms and UDP misses from 3.78% to 6.96%. Hysteria's conservative profile reduced TCP p95 from 922 to 778 ms while the slowest account fell from 5.98 to 1.14 Mbps. The high-loss cases warrant a separate decision for interactive workloads.

In the [longer QUIC comparison](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51910981385) at 50 Mbps and 20 users on the 100 ms link, conservative reduced TCP p95 over Hysteria from 368.4 to 306.8 ms. Aggressive reached 509.1 ms. On the 300 ms link with 5% loss, conservative reduced Jain from 0.837 to 0.259 and the slowest user's rate from 1.23 to 0.54 Mbps. Reno delivered 7.97 Mbps versus 43.45 Mbps for standard. The [Hysteria server profile options](https://v2.hysteria.network/docs/advanced/Full-Server-Config/#congestion) and TCP settings were tested independently.

With one user per protocol on the 100 ms shared link and no additional scheduler, the median REALITY and Hysteria rates were 3.45 and 41.46 Mbps. TCP BBR moved them to 23.31 and 21.77 Mbps, while TCP p95 rose from 268.7 to 289.0 ms. At 20 users in the separate interaction run, moving from CUBIC and the original queue to BBR with shaped FQ-CoDel gave the following results.

| Measurement | Original | Shaped FQ-CoDel | BBR plus shaped FQ-CoDel |
|---|---:|---:|---:|
| Total Mbps | 47.05 | 44.26 | 43.99 |
| Slowest account Mbps | 1.08 | 1.58 | 2.09 |
| TCP p95 ms | 601.3 | 317.0 | 321.8 |
| UDP variation ms | 40.0 | 31.6 | 21.3 |
| Missed frames | 0.33% | 0.30% | 0.27% |

**Unresolved outlier.** At 300 ms RTT and 5% loss with BBR and FQ-CoDel on 50 Mbps, all 80 initial echoes passed. In one window, all ten Hysteria accounts downloaded zero bytes. [Sixteen additional repetitions at this setting](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51917104528) gave 160/160 Hysteria downloads with bytes and two empty REALITY transfers. Changing the test destination's wait for the first byte from 8 to 90 seconds did not reproduce the cluster. The original failures remain counted. There is insufficient evidence to assign a cause.

## Recovery and service health

- [Path interruptions](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51911266315) lasted 5, 15 or 60 seconds and blocked both directions. Timings begin once connectivity returns. The existing stream recovered after 60 seconds in 150/150 REALITY cases and 0/150 Hysteria cases. Both protocols opened fresh streams on the retained client. Simultaneous reconnect and a 250 ms spread each returned 452/452 first payloads on the first try. Their p95 times were 726 and 759 ms including the spread.
- [A real process exit](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51915545288) triggered a single Docker restart in each case. The watchdog added none. In 4/8 Hysteria crashes the confirming client missed the 10-second post-check deadline even though user probes were already succeeding. The post-check starts after the application probes.
- With a process suspended for up to 12 seconds, automatic restart reduced median recovery for fresh streams on existing REALITY clients from 12.19 to 5.21 seconds and destroyed all 20 previous streams. For Hysteria the median rose from 12.37 to 30.56 seconds. All 20 existing clients missed 30 seconds and succeeded by 60 seconds. A new process started 5.5 seconds after injection succeeded around 5.86 seconds from injection. The server was already available to new clients while existing transport state delayed recovery.
- The watchdog stayed quiet during a short stall, a user-path outage, total path loss or loss of only two witnesses. [Loss of all three witnesses to one healthy service](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51912583043) caused the false restarts. All 40 targeted users reached a fresh stream within two seconds before the decisions. Only observation mode preserved the 40 established streams.
- In [two one-hour sessions](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51911699829), all 14,400 application echoes, 1,200 fresh streams and 1,440 authenticated checks passed. The median server CPU increase in the two monitoring comparisons was 0.026 and 0.029 percentage points. This measures a light workload and excludes the health client processes.

## Next decision

Before considering a server change, collect passive traffic, drops, queue backlog, retransmissions and CPU by service on the actual route with separate authorization. Verify where congestion occurs and whether capacity is stable. If a shared bottleneck is confirmed, test shaping and FQ-CoDel alone before adding TCP BBR. Track the slowest user, frame misses, tail latency, zero-byte transfers and host CPU together. Leave automatic watchdog restarts disabled. A successful user payload during a probe failure should veto restart in any future design.

[Reproduce the analysis offline](MEASUREMENTS.md#offline-replay) from the committed archives. SHA-256 digests, exact job revisions, calibration failures and the original failed health checks are in the [evidence](MEASUREMENTS.md#evidence).
