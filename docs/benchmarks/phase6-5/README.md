# Hysteria UDP forwarding under sustained load · Phase 6.5

**Keep production unchanged.** The strongest candidate for the next latency test is 512 KiB per forwarding socket with the shared QUIC listener at 416 KiB. It delivered 5,509,865 additional downstream payloads within the test deadline. Some workloads had much longer tail delay, especially with five active accounts. Keep the existing client relay size. A larger client queue helped selected upstream loads but delayed more datagrams.

[Method and reproduction](METHOD.md) · [Client relay diagnosis](RELAY.md) · [Summary](summary.csv) · [Paired changes](paired.csv) · [Session RAM](memory.csv) · [Per-cycle trends](cycles.csv)

## Long-lived downstream sessions

Sixteen hosted VMs each ran both profiles in balanced order. Each arm used **30 minutes of offered traffic**, ten cycles of nine loads, persistent flows and 120 seconds of cooldown after client shutdown. Together the 32 independent session starts account for 16 hours of offered load. The longest continuous offer sequence per session covers about 32 minutes including drain intervals. The server had one CPU and a 1 GiB memory limit. The listener was **416 KiB in every case**, verified at the socket.

| Outcome across 16 sessions per size | 208 KiB | 512 KiB |
|---|---:|---:|
| Offered payloads | 93,976,000 | 93,976,000 |
| Verified by the deadline | 83,915,115 | 89,424,980 |
| Missing by the deadline | 10,060,885 (10.706%) | 4,551,020 (4.843%) |
| Forwarding socket drops | 10,060,443 | 4,549,132 |
| Test reader socket drops | 297 | 1,408 |
| Shared listener / client relay drops | 0 / 0 | 0 / 0 |
| TCP checks during load | 28,800 / 28,800 | 28,800 / 28,800 |
| UDP checks after load | 25,560 / 25,560 | 25,560 / 25,560 |

Missing payloads fell by **54.77%** relative to the 208 KiB control. The ratio pools a stress mix weighted by frame count. It is not an estimate of live loss. Socket counters measure different layers and are reported separately. No qdisc drops, socket replacements or duplicate payloads were observed in these sessions. Lifetime socket deltas agreed with the sums over the measured windows.

| Accounts | Missing at 208 KiB | Missing at 512 KiB | More / same / fewer delivered at 512 KiB, by paired VM |
|---|---:|---:|---:|
| 1 | 8,009,915 | 4,388,151 | 4 / 0 / 0 |
| 5 | 2,050,800 | 162,869 | 4 / 0 / 0 |
| 20 | 170 | 0 | 2 / 2 / 0 |
| 45 | 0 | 0 | 0 / 4 / 0 |

Each row offered 23,494,000 frames per size. The same aggregate rate is shared among active accounts, so the pressure on one forwarding socket falls as concurrency increases. The 45-account result does not establish capacity for 45 individually saturated users. Across the 144 within-VM, per-load pairs, 512 KiB improved 51, tied 92 and regressed once (one account, 28 Mbps smooth, repetition 3, 7,424 → 11,151 missing). By whole paired session the result was 10 improvements and 6 ties.

## Tail delay and jitter

Each cell shows **missing percentage / p95 / p99 / jitter p95**. Timing is one-way ms for delivered frames, with the median taken first across cycles then across four runners. The rates are aggregate payload Mbps.

| Accounts · Mbps · grouping | 208 KiB | 512 KiB |
|---|---:|---:|
| 1 · 4.85 · 250 ms | 2.076% / 67 / 67 / 1.03 | 0.041% / 59 / 170 / 0.19 |
| 1 · 22.8 · 250 ms | 70.146% / 68 / 71 / 1.04 | 45.029% / 65 / 66 / 0.20 |
| 1 · 56.5 · 40 ms | 34.785% / 68 / 69 / 1.01 | 1.779% / 62 / 62 / 0.21 |
| 1 · 56.5 · 140 ms | 75.956% / 68 / 69 / 1.04 | 55.798% / 66 / 66 / 0.21 |
| 5 · 56.5 · smooth | 1.536% / 56 / 78 / 0.05 | 0.977% / 56 / 241 / 0.06 |
| 5 · 56.5 · 40 ms | 1.288% / 71 / 73 / 1.15 | 0.807% / 67 / 260 / 1.16 |
| 5 · 56.5 · 140 ms | 30.644% / 98 / 104 / 1.17 | 0.840% / 99 / 185 / 1.18 |
| 20 · 56.5 · 140 ms | 0.00032% / 77 / 184 / 1.91 | 0% / 78 / 184 / 1.89 |
| 45 · 56.5 · 140 ms | 0% / 72 / 157 / 7.08 | 0% / 72 / 154 / 6.78 |

Five-account sessions show the clearest trade-off. Using 200 ms as a descriptive threshold, p99 crossed it in 8/360 windows at 208 KiB and 79/360 at 512 KiB. With 40 ms grouping the p99 increased in all four paired runs. Some additional delivered frames may have been discarded in the smaller queue. These percentiles alone cannot determine the number of payloads that met a specific interactive deadline.

The direction of the burst benefit persists from [Phase 6.4](../phase6-4/README.md). At one account and 56.5 Mbps in 40 ms groups, the earlier short trials improved from 38.10% missing to 7.54%. With five accounts and 140 ms groups the earlier change was 26.49% to 2.53%. Fresh and long-lived transports differ. [All 76 historical matches](historical.csv) are context only.

**Recovery after pressure.** Both sizes delivered the entire initial low-rate stage and the entire low-rate stage after the stress sequence, 988,000 payloads per stage per size. The median of per-window post-load UDP p95 round trips was 113.56 vs 113.55 ms. All probes used the running transport. This tests recovery from traffic bursts, without inducing a network outage or process failure.

## Continuous memory and CPU

There were 65,483 samples. The largest interval was 1.037 s. No memory high, maximum, OOM or OOM-kill events occurred. The table distinguishes actual per-cgroup peaks from per-session medians. The cooldown value uses the final 30 samples with the server running and clients closed.

| Server cgroup, MiB | 208 KiB | 512 KiB |
|---|---:|---:|
| Median of 16 lifetime peaks | 19.82 | 20.48 |
| Largest lifetime peak | 36.17 | 35.25 |
| Median change, cycles 3–4 to 9–10 | +0.036 | +0.080 |
| Median trend from cycles 3–10, MiB/min | +0.0031 | +0.0034 |
| Median change in Hysteria RSS | +0.138 | +0.129 |
| Median charge after cooldown | 15.03 | 15.19 |
| Largest window-mean CPU, % of one core | 63.34% | 58.64% |

The median **paired** difference in lifetime peaks was +0.72 MiB (range −2.50 to +2.73). The paired change in late-session charge was +0.083 MiB. Comparing only the largest peak per arm would be misleading. At 45 fully occupied forwarding sockets the nominal additional budget would be 13.36 MiB. This is capacity, not preallocated memory.

| Accounts | 208 KiB early → late → cooldown, MiB | 512 KiB early → late → cooldown, MiB |
|---|---:|---:|
| 1 | 14.27 → 14.30 → 13.73 | 14.22 → 14.32 → 13.625 |
| 5 | 14.38 → 14.59 → 13.89 | 14.47 → 14.70 → 13.76 |
| 20 | 18.33 → 18.36 → 16.31 | 18.33 → 18.47 → 16.39 |
| 45 | 24.51 → 24.53 → 21.98 | 24.64 → 24.65 → 21.76 |

Hysteria's median file descriptor count held steady within every session and returned to seven during cooldown. There was no evidence of large sustained server memory growth in the observed interval. The median increase in **summed client RSS** for 45 separate sing-box processes was 6.40 vs 7.22 MiB. These processes run outside the server cgroup. Summed RSS counts shared pages more than once. Longer runs with repeated account churn would be needed to evaluate slow leaks.

## Upstream diagnosis and decision

The [separate relay experiment](RELAY.md) recorded zero forwarding drops upstream. Increasing the Linux client relay from 208 KiB to 1 MiB reduced missing payloads only from 24.89% to 24.48% in the pooled stress mix. Datagrams observed during the extra second after the deadline increased from 2,183 to 29,088. With 45 clients at 56.5 Mbps in 40 ms groups under the 208 KiB server control, the relay had zero drops at either size while the shared listener dropped 58,917 and 63,922 datagrams respectively.

Before a production change, compare 208, an intermediate forwarding size and 512 KiB under mixed interactive and bulk traffic. Record delivered payloads against fixed one-way deadlines and include account churn. Keep the listener fixed and instrument the client relay separately on real client platforms. Nothing in this phase changes the live VPS, server defaults, client code or releases.

## Evidence

| GitHub Actions | Tested commit | Jobs including preparation | Measurement windows |
|---|---|---:|---:|
| [Paired soak](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/52093386355) | `01a1408ab590ab89f7625fccac85f7c731aae3dc` | 17/17 | 2,880 |
| [Relay sensitivity](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/52094850087) | `25d1d65ff709210160206eeb5b7fca6f63453773` | 17/17 | 512 |

Both final matrices completed with the same staging binary and client build. The 32 measurement ZIPs matched GitHub digests and the expected commits. CI success verifies fixture execution and controls. Loss and delay are measured outcomes. The first relay attempt was cancelled and entirely excluded after a counter timing discrepancy. In the replacement run, 35 additional IPv4 errors in one wider namespace interval remain unassigned. See [timing and exclusions](METHOD.md#counter-timing-and-exclusions).

[Soak audit](soak-audit.json) · [Relay audit](relay-audit.json) · [Soak windows](soak-windows.csv) · [Relay windows](relay-windows.csv) · [Per runner](per-runner.csv) · [Checksums](SHA256SUMS)
