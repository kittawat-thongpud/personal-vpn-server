# Hysteria UDP receive budgets · Phase 6.4

**Keep the deployed configuration unchanged.** Prioritize 512 KiB per forwarding socket for a controlled follow-up with the existing 416 KiB listener. Test 1 MiB forwarding as a throughput-oriented alternative only where longer tail delays are acceptable. Evaluate the listener separately.

[Method and reproduction](METHOD.md) · [All offers](summary.csv) · [Paired changes](paired.csv) · [Individual trials](windows.csv) · [Phase 4 and 5 comparison](historical.csv)

## Forwarding

These results compare the same staging binary at different effective sizes. The shared QUIC listener stays at 416 KiB. Each cell shows **missing payload percentage / p95 / p99**. Times are one-way milliseconds for delivered frames. Counts pool all four repeats. Timing uses the median of the per-window percentile.

| Accounts and payload | 208 KiB | 512 KiB | 1 MiB |
|---|---:|---:|---:|
| 1 · 4.85 Mbps · 250 ms | 16.39% / 137 / 279 | 0% / 161 / 287 | 0% / 161 / 287 |
| 1 · 22.8 Mbps · 250 ms | 80.74% / 150 / 276 | 61.35% / 174 / 380 | 28.64% / 167 / 477 |
| 1 · 56.5 Mbps · 40 ms | 38.10% / 65 / 117 | 7.54% / 63 / 169 | 7.10% / 67 / 280 |
| 5 · 56.5 Mbps · 140 ms | 26.49% / 85 / 235 | 2.53% / 110 / 288 | 0.41% / 236 / 330 |
| 20 · 56.5 Mbps · 140 ms | 0% / 77 / 119 | 0% / 77 / 119 | 0% / 77 / 119 |

At 4.85 Mbps grouped every 250 ms, the upstream release binary lost 2,301 of 14,548 frames in these four trials. The reference staging binary lost 2,385. Both larger sizes delivered all 14,548 in that scenario. The earlier Phase 5 stock run lost 2,446 of 18,185, with p95 increasing from 135 to 156 ms after raising the forwarding budget to 1 MiB. This experiment repeats the direction of that change and shows the smaller 512 KiB option.

Across the balanced forwarding grid each arm offered 2,568,208 frames. Staging lost 333,067 at 208 KiB, 193,576 at 512 KiB and 119,734 at 1 MiB. These totals overweight the high-rate stress cases. They do not predict a live loss rate. With 20 or 45 evenly loaded accounts, all four arms delivered every offered frame at every tested rate. The fixed aggregate rate makes each individual burst smaller as more sockets share the load.

## One busy flow and 16 interactive peers

The test uses 20 s offers. When the busy flow offered 28 Mbps in 40 ms bursts downstream, moving from 512 KiB to 1 MiB reduced missing frames from 6,793 to 5,451 of 280,000. Its p99 delay increased from 158 to 297 ms. At the same rate with 250 ms grouping, 1 MiB still lost 106,658 frames. Increasing the buffer alone does not solve severe bursts.

All 19,456 small UDP checks from other accounts succeeded in the downstream experiment. The per-case median p95 round trips for those peers stayed close to 113 ms. These checks run on separate sessions. They cannot rule out head-of-line delay for interactive traffic sharing a busy session.

## Shared listener

Forwarding stays at 208 KiB. The existing listener size is 416 KiB. The table uses staging controls and six trials per size. Each cell shows **listener socket drops / missing application frames (%)** out of 254,250 offered application frames per case. These are different counters. Only the percentage uses the application-frame denominator.

| Accounts at 56.5 Mbps | 208 KiB | 416 KiB | 512 KiB | 1 MiB | 2 MiB |
|---|---:|---:|---:|---:|---:|
| 1 · 40 ms | 35,519 / 60.08% | 6,565 / 58.48% | 749 / 58.52% | 0 / 58.57% | 0 / 58.64% |
| 20 · 40 ms | 80,148 / 31.83% | 16,247 / 6.38% | 2,872 / 1.13% | 0 / 0% | 0 / 0% |
| 45 · 40 ms | 102,799 / 39.83% | 40,084 / 15.65% | 17,867 / 6.98% | 0 / 0% | 0 / 0% |
| 20 · 140 ms | 57,912 / 57.02% | 55,652 / 39.71% | 55,599 / 35.31% | 27,829 / 12.38% | 1,202 / 0.65% |
| 45 · 140 ms | 111,777 / 43.37% | 93,172 / 36.11% | 85,347 / 33.10% | 41,521 / 16.09% | 174 / 0.06% |

For 20 accounts and 40 ms grouping, 1 MiB cleared loss in every repeat. Its p95 stayed near 98 ms. Under 140 ms grouping at 45 accounts, jitter p95 fell from 130.2 ms at 416 KiB to 6.4 ms at 1 MiB and 6.5 ms at 2 MiB. At 20 accounts in the same stress pattern the move from 1 to 2 MiB reduced loss further but raised delay p95 from 235 to 327 ms.

For one account and 40 ms grouping, 1 MiB cleared the listener's own drops yet 148,925 payloads were missing. The local client relay also recorded 27,638 drops. The counters cannot explain every missing frame. Another sign of this limitation is the uneven-load experiment. With 28 Mbps grouped at 250 ms, the 1 MiB listener recorded zero drops and the local relay recorded 365,268. The busy stream still missed 372,341 of 420,000 payloads. Trace relay input, QUIC datagrams and receiver deadlines separately before drawing conclusions about an upstream path.

## Resources and recovery

- Across the balanced forwarding grid the highest sampled server cgroup memory at 208, 512 and 1,024 KiB was 28.11, 28.43 and 27.71 MiB. The largest per-window CPU means were 40.18%, 40.21% and 40.26% of one core. These maxima occur on different runners. They cannot establish a memory saving. At 45 simultaneously full forwarding queues, 512 KiB adds about 13.36 MiB of configured capacity over 208 KiB. At 1 MiB the increment is 35.86 MiB. Actual charges depend on occupancy and kernel accounting.
- The balanced listener grid peaked at 32.57 MiB sampled and 53.48% window-mean CPU. All 16,640 TCP checks across both suites succeeded. Of 37,128 UDP checks after the load, 37,125 succeeded. All three misses occurred in the reduced 208 KiB listener arm at 20 accounts and 140 ms grouping.
- The 16 small peers completed 7,295 of 7,296 scheduled slots on the 416 KiB upstream control, versus 6,660 at 208 KiB (66 timeouts and 570 skipped slots). The 512 KiB, 1 MiB and 2 MiB listener arms each completed 7,296. Avoid reducing the listener. If repeated listener pressure warrants a separate validation, start at 1 MiB, keeping forwarding fixed. Reserve 2 MiB for the heaviest shared bursts.

## Qualification

| Hosted run | Tested commit | Jobs including preparation | Measurement windows | Load frames |
|---|---|---:|---:|---:|
| [Balanced grid](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/52086304417) | `54b01de9bf548b0a31b1cdce65f04146851e854b` | 41/41 | 2,080 | 33,386,704 |
| [Uneven load](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/52086707789) | `cf6f78f700a6bf647ba43da93e53bb2ca57113f9` | 11/11 | 208 | 11,550,500 |

All 50 measurement ZIPs matched GitHub digests and declared the expected SHA and binary pair. Both runs used the same staging binary. There were zero duplicate application frames, socket counter resets, untracked socket observations or qdisc drops. A successful CI job means the measurement completed with its controls intact. Loss and timeouts are outcomes. [Grid audit](grid-audit.json) · [Uneven audit](busy-audit.json) · [Checksums](SHA256SUMS)

The experiments left production, deployment defaults, release artifacts and clients unchanged. The benchmark branch contains only disposable lab support and its evidence. The next decision is a separate controlled staging validation under a representative load distribution. Do not infer a safe joint configuration from independent tests.
