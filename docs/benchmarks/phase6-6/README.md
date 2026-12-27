# Hysteria UDP deadlines and account churn · Phase 6.6

**Keep 208 KiB on the live server for now.** It gave the best aggregate interactive performance on sockets carrying bulk transfers. **384 KiB is the best candidate for mixed traffic** in a follow-up. It captured 89.8% of the extra bulk deliveries seen with 512 KiB while giving up only 0.10 percentage points of interactive delivery by 100 ms in the main matrix. That small aggregate difference hides worse performance during synchronized bursts. Avoid a global move to 512 KiB for latency-sensitive users.

[Method](METHOD.md) · [Pooled counts](pooled.csv) · [Paired comparisons](pooled-pairs.csv) · [Every workload](summary.csv) · [RAM](memory.csv) · [GitHub Actions](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/52102948035)

The listener stayed at **416 KiB**, the local SOCKS UDP relay at **208 KiB**, and the client QUIC socket at **416 KiB**. The lab used Linux Hysteria 2.13.0 and sing-box with a fixed 56.3 ms delay per direction. Each VM ran all three profiles. The six permutations covered 1, 5, 20 and 45 accounts plus a separate 1-to-45-account churn test. No changes were made to the VPS, deployed defaults, releases or clients.

## Which payload arrives on time?

The steady-account comparison counts 180,000 small messages **per size** on sockets that also carried bulk traffic. This excludes idle controls and quiet peers. Each small message was scheduled on a 20 ms cadence. Rates include missing messages in the denominator. Percentiles below are medians of per-stream window percentiles over delivered frames, in one-way ms. They are not pooled frame percentiles.

| Forwarding | ≤100 ms | ≤150 ms | ≤200 ms | Missing at drain | p95 | p99 | Jitter p95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 208 KiB | 96.976% | 98.122% | 98.554% | 0.697% | 57.80 | 72.66 | 2.49 |
| 384 KiB | 96.877% | 98.067% | 98.463% | 0.641% | 57.79 | 77.03 | 2.41 |
| 512 KiB | 95.989% | 97.511% | 98.083% | 0.863% | 57.98 | 84.51 | 2.65 |

At 384 KiB, **101 more** small messages eventually arrived than at 208 KiB, yet **178 fewer** arrived within 100 ms. The 100 ms rate improved on 11 of 24 paired VMs and regressed on 13. At 512 KiB, 1,775 fewer messages arrived by 100 ms, with regressions on 19 of 24 VMs. Median sender dispatch p99 was about 0.2 ms for all sizes. Dispatch timing alone cannot identify where each delayed message waited.

| Accounts | 208 KiB by 100 ms | 384 KiB by 100 ms | 512 KiB by 100 ms |
|---|---:|---:|---:|
| 1 | 98.062% | 98.385% | 98.017% |
| 5 | 97.415% | 96.835% | 95.476% |
| 20 | 95.966% | 95.861% | 95.214% |
| 45 | 96.925% | 97.071% | 96.119% |

**Quiet peer control.** In the single-heavy-account scenarios, the sampled peer with no bulk traffic delivered 21,600/21,600 messages by 100 ms at each size. All 25,200 idle messages per size also met 100 ms. This points to pressure along the busy flow. It does not isolate a single internal queue or rule out shared contention on a real link.

### Bulk traffic moves in the other direction

| Forwarding | Offered | Received | ≤100 ms | ≤150 ms | ≤200 ms | Missing at drain |
|---|---:|---:|---:|---:|---:|---:|
| 208 KiB | 11,147,400 | 9,424,666 | 82.252% | 83.479% | 83.876% | 15.454% |
| 384 KiB | 11,147,400 | 10,413,925 | 90.529% | 92.194% | 92.632% | 6.580% |
| 512 KiB | 11,147,400 | 10,526,258 | 90.966% | 92.925% | 93.461% | 5.572% |

Both larger sizes improved bulk delivery by 100 ms on all 24 VMs compared to 208 KiB. Moving from 384 to 512 KiB improved that measure on 15 VMs and regressed on nine. The 384 KiB arm delivered 989,259 additional frames compared to control. The 512 KiB arm added another 112,333. These totals weight high-rate offers more heavily. They describe the test mix, not a live loss forecast.

Forwarding socket drops across these offers fell from 1,723,677 to 733,071 and 619,498. Test-reader drops increased from 303 to 1,503 and 2,967 respectively. There were no measured drops at the listener, client relay, client QUIC socket or qdisc in these downstream windows. Kernel totals include multiple payload classes. Do not assign all these drops to the small messages or add them to application-frame losses.

## What changes when users join and leave?

A persistent user stayed connected as the number of accounts went 1 → 5 → 20 → 45 → 20 → 5 → 1. Six waves per size on each of six VMs yielded **108 waves and 4,752 individual joins plus 4,752 departures**. Each wave used a fresh set of client processes and the same running server within the arm.

- The persistent stream delivered **153,979/153,979** scheduled messages within 150 ms. Five exceeded 100 ms, all while clients joined in the 208 KiB arm. Some sender scheduling delay was observed during joins. No sentinel packet exceeded 100 ms in the departure stages.
- Median time to launch, authenticate and seed the group taking occupancy from 20 to 45 was 836 / 839 / 838 ms at 208 / 384 / 512 KiB. This includes client startup. It is not a server-only handshake measurement.
- At peak occupancy, five clients shared a 56.5 Mbps burst train grouped every 140 ms. Each size contributed 10,800 small messages on a busy socket and 10,800 on a quiet peer. The latter met 100 ms every time. Both larger profiles reduced the busy stream's delivery by 100 ms on **all six paired VMs**.

| Peak occupancy, busy stream | ≤100 ms | ≤150 ms | ≤200 ms | Missing at drain | p95 / p99 ms | Bulk ≤100 ms |
|---|---:|---:|---:|---:|---:|---:|
| 208 KiB | 94.407% | 95.685% | 96.722% | 1.935% | 69 / 224 | 71.308% |
| 384 KiB | 93.074% | 94.500% | 95.417% | 1.694% | 109 / 347 | 91.589% |
| 512 KiB | 92.556% | 93.935% | 94.991% | 0.954% | 167 / 348 | 91.062% |

The full-occupancy observations above are separate from the balanced 45-user workload. Here five users drive the bulk traffic, so per-socket demand is much higher.

### RAM remains above startup after clients close

The server cgroup covers Hysteria and an idle REALITY service. Values below are medians across six VMs, in MiB. Peak is the median of kernel lifetime peaks. The two rest columns describe the one-account rest stages after earlier and later waves. Cooldown uses the final 30 seconds of a 90-second observation after closing all clients.

| Forwarding | Initial 1 user | Rest waves 1–2 | Rest waves 5–6 | Peak | Cooldown | Cooldown anonymous |
|---|---:|---:|---:|---:|---:|---:|
| 208 KiB | 9.54 | 23.36 | 23.22 | 26.16 | 23.35 | 22.34 |
| 384 KiB | 9.42 | 24.00 | 24.56 | 27.92 | 24.25 | 23.37 |
| 512 KiB | 9.57 | 24.84 | 25.61 | 27.94 | 25.40 | 24.62 |

The largest single peak was **29.43 MiB**. None of the 18 server cgroups recorded memory high, limit, OOM or kill events. All recorded a cooldown median of seven Hysteria descriptors. Median socket charge during cooldown was about 4 KiB at each size. Hysteria RSS went from about 20.35 MiB to 34.33 / 35.38 / 36.77 MiB. RSS and cgroup charge count shared pages differently and must not be added.

The increase is mostly in anonymous memory. The observations are consistent with process memory retention after load, with no evidence of a growing backlog of open forwarding sockets. They do not identify whether retained memory is reusable heap space, live objects or a leak. Six waves and a 90-second cooldown do not settle that question. The median within-run change in rest charge was −0.06 / +0.56 / +0.65 MiB. One 384 KiB run rose by 4.80 MiB, and another fell by 3.52 MiB.

## Decision and evidence

For an interactive default, retain 208 KiB until there is a way to reduce burst loss without increasing missed deadlines on a busy flow. For a mixed-workload candidate, test 384 KiB next with longer, randomized bursts and a longer idle period. Compare heap in-use and released memory during churn before attributing the elevated floor to a leak. The fixed loopback delay and Linux client transport limit extrapolation to mobile and Windows. There is no evidence here for changing the listener or client relay.

[Run 52102948035](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/52102948035) · [Tested commit 9086aadb30790a89150dabc20a95be044c0b4927](https://github.com/kittawat-thongpud/personal-vpn-server/commit/9086aadb30790a89150dabc20a95be044c0b4927) · [Audit](audit.json) · [Checksums](SHA256SUMS)

31/31 jobs passed, including preparation. Thirty measurement ZIPs were verified against GitHub digests. The two short pilot checks are excluded from all results. Across 756 load windows, 8,424/8,424 TCP and 16,254/16,254 post-load UDP checks succeeded. The churn monitor recorded 4,830 samples over 18 runs. CI validates the experiment, not a production rollout.

[Workload pairs](paired.csv) · [Per VM](per-runner.csv) · [Frame distributions](windows.csv) · [Socket counters](offers.csv) · [RAM stages](stages.csv) · [Join timings](joins.csv) · [Archived measurements](measurements.json.gz)
