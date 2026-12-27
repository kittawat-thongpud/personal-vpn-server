# Phase 6.7 · Hysteria UDP pacing, same-account latency and Go heap recovery

**Decision — keep production unchanged.** Reject the tested 80 Mbps per-session pacer in the receive loop. Keep unpaced 384 KiB as a staging candidate. It improved delivery in several tests, but bulk traffic on the same socket can still hurt interactive users. The memory results give no reason to schedule forced GC or periodic restarts.

[GitHub Actions · 19/19](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/52106010936) · [Tested commit](https://github.com/kittawat-thongpud/personal-vpn-server/commit/21d4bb34a927224d87bf5189c96b8135150f7897) · [Method](METHOD.md) · [Summary](summary.csv) · [Paired results](paired.csv) · [Heap and OS](memory.csv)

The CI run prepared one set of Linux binaries, then ran six paired latency jobs and twelve independent heap jobs. The offline audit verified all 18 result ZIPs against the run and commit. There were 504 fixed-population windows, 288 churn waves, 53,301,270 scheduled frames, 17,892 Go samples and 17,885 OS samples. The server group used one CPU and 1 GiB of RAM. We kept the listener at 416 KiB, the client relay at 208 KiB and the client QUIC socket at 416 KiB. The change was confined to a temporary Hysteria server build and the benchmark. No VPS, production defaults or deployed clients were changed.

**Reading the tables.** Unqualified sizes refer to forwarding receive buffers in KiB. “Paced” means 384 KiB plus an 80 Mbps downstream UDP payload budget per session, with 10,000 bytes of credit. Each latency VM ran all three variants in a different order for 1, 5, 20 and 45 accounts. Times are one-way milliseconds with 56.3 ms of simulated delay each way. P99 is the median of runner medians of delivered-message window percentiles. Rates pool counts over all scheduled messages, including misses. Missing means absent after a one-second drain. A lower delivered p99 can coincide with more missing messages.

## What happens to a second flow on a busy account?

The first account received a 56.5 Mbps download alongside 50 interactive messages per second on the same UDP socket and another 50 per second on a separate socket on the same account. Below, the download arrived in 140 ms groups. Each arm had 14,400 messages per interactive flow and 2,034,000 bulk messages over 24 windows.

| Forwarding | Same socket ≤100 ms | Same p99 | Same jitter p95 | Second socket ≤100 ms | Second p99 | Bulk missing | Forwarding drops |
|---|---:|---:|---:|---:|---:|---:|---:|
| 208 | 98.597% | 56.92 | 0.22 | 98.785% | 142.68 | 1.332% | 27,258 |
| 384 | **99.062%** | 57.03 | 0.23 | **99.188%** | **88.70** | **0.848%** | 17,318 |
| Paced | 98.014% | 71.57 | 12.81 | 98.361% | 194.84 | 16.232% | 330,394 |

The slowdown persisted with **just one account connected**. Same-socket p99 moved from 56.83 to 71.55 ms and bulk missing rose from 0.855% to 16.889% with pacing. Both metrics regressed on all six paired runners. The second socket received every message, but only 3,526 of 3,600 met 100 ms versus 3,574 without pacing. Its p99 varied widely, so use the deadline counts alongside the tail estimates. In the multi-account hot140 windows the quiet account met 100 ms every time.

Across all populations, 17,255 bulk and 116 shared small messages went missing without pacing in hot140. These counts reconcile to 17,318 forwarding drops plus 53 test-reader drops. With pacing, 330,151 bulk and 243 small messages were missing, matching 330,394 forwarding drops. Neither the QUIC listener nor the client relay recorded drops in any measured window. The drop counts are supporting evidence and must not be added to the missing counts.

The pacer waited 3,723,517 times in the latency jobs. It sleeps after a forwarding read and before handing a message to QUIC. This delays the next read on that socket. The loss location and same-socket delay are consistent with receive queue pressure during bursts. We did not measure individual QUIC queue residence times or prove why a second flow sometimes waited. This result applies to this implementation and rate.

### Four fixed heavy workloads

| Workload | Shared p99 at 208 / 384 / paced | Second p99 at 208 / 384 / paced | Bulk missing at 208 / 384 / paced |
|---|---:|---:|---:|
| Smooth | 95.90 / 96.66 / 95.53 | 196.74 / 195.19 / 195.37 | 3.514 / 3.339 / 3.212% |
| 40 ms groups | 57.04 / 56.99 / 65.11 | 151.77 / 101.53 / 196.79 | 1.306 / 1.137 / 1.560% |
| 140 ms groups | 56.92 / 57.03 / 71.57 | 142.68 / 88.70 / 194.84 | 1.332 / 0.848 / 16.232% |
| 140 ms across up to five accounts | 57.61 / 103.39 / 155.35 | 183.60 / 185.87 / 177.77 | 1.447 / 1.179 / 4.762% |

Across these four loads, pacing reduced the fraction of shared messages delivered by 100 ms from 97.995% to 97.727% and increased shared jitter p95 from 0.25 to 8.30 ms. Bulk missing rose from 1.626% to 6.442%, worse on all six VMs. The small benefit in smooth traffic did not carry over to concentrated arrivals. Idle interactive controls all met 100 ms.

## Does a changing traffic mix alter the decision?

Each arm replayed the same **48 seeded synthetic traces**, each lasting 30 seconds. Half varied the first account alone. The rest shifted load across up to five accounts. Segments changed rate and burst spacing every 0.35–2.2 seconds. The highest scheduled rate was 65 Mbps. These traces test variability only. They contain no user captures, Internet congestion, Wi-Fi handovers or induced packet loss.

| Forwarding | Shared ≤100 ms | Shared p99 | Shared jitter p95 | Second ≤100 ms | Second p99 | Bulk missing | Forwarding drops |
|---|---:|---:|---:|---:|---:|---:|---:|
| 208 | 98.174% | 66.10 | 0.21 | 98.465% | 133.74 | 1.588% | 79,921 |
| 384 | **98.365%** | 102.97 | 0.21 | **98.685%** | 115.40 | **1.178%** | 59,147 |
| Paced | 98.282% | 80.75 | 1.58 | 98.612% | 114.94 | 2.195% | 110,059 |

- **First account only.** Pacing raised shared p99 from 66.49 to 75.59 ms and second-socket p99 from 94.02 to 115.03 ms. Both flows missed 100 ms more often on five of six VMs. Bulk missing rose from 1.138% to 1.944%.
- **Mixed traffic.** Shared p99 fell from 171.98 to 116.71 ms and second-socket p99 fell from 135.04 to 120.58 ms. The 100 ms result split three wins and three losses on both flows. Bulk missing rose from 1.197% to 2.315%.
- **Across the 48 traces.** Pacing delivered 60 fewer shared messages and 52 fewer second-socket messages by 100 ms out of 72,000 each. It lost an additional 50,796 bulk messages out of 4,992,287. The bulk missing rate worsened on six of six VMs. Quiet peers met 100 ms on every scheduled message.
- **Unpaced 384 versus 208.** At 384 KiB the shared flow delivered 138 more messages by 100 ms, improving on five of six VMs. The second flow gained 158, improving on all six. Yet shared p99 was higher on four VMs. The delivery and tail-latency tradeoff remains relevant to the [Phase 6.6 decision](../phase6-6/README.md). Different workload mixes preclude a direct comparison of aggregate scores across phases.

### TCP and sender cross-checks

The [TCP probes](tcp-probes.csv) opened a connection and checked a request on the busy account once a second. For hot140, p95 stayed near 115 ms. P99 increased from 115.92 to 170.14 ms with pacing. In mixed traffic p99 fell from 164.11 to 122.91 ms. These are pooled nearest-rank times for successful two-way checks. With only 288 probes per arm in hot140, three slow samples can move p99. Treat these as corroborating observations.

Bulk batches are scheduled together but transmitted over time. For hot140 the median of the 24 bulk sender p99 offsets was 68.81 / 69.18 / 67.68 ms. The corresponding values for the mixed trace were 88.67 / 88.76 / 87.50 ms. Thus the planned traces match across variants but exact arrival instants can differ. Small-message dispatch p99 in hot140 was below 0.25 ms in the shared-flow summary for all three variants. Both [sender offsets](offers.csv) and [wire-only latency](frames.csv) are available for inspection.

## Does Go return memory after 24 waves?

Each heap VM ran 24 cycles between 1 and 45 users over 11.8–12.0 minutes, followed by 12 minutes of natural idle and two 30-second intervention windows. There were four separate VMs per arm. The server stayed up throughout. The table shows medians in MiB, with peak reported as the median of per-VM maxima.

| Server cgroup | Initial | Peak | Closed | 90 s | 180 s | 300 s | 600 s | 720 s | After GC | After FreeOSMemory |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 208 | 11.78 | 27.63 | 24.67 | 24.56 | 16.22 | 14.11 | 13.44 | 13.47 | 13.47 | 13.26 |
| 384 | 10.92 | 29.29 | 26.34 | 26.29 | 16.49 | 14.32 | 13.53 | 13.46 | 13.46 | 13.31 |
| Paced | 10.28 | 29.94 | 26.96 | 26.73 | 15.75 | 14.64 | 13.66 | 13.67 | 13.68 | 13.45 |

The first observed natural collection came **107.5–108.7 seconds** after closure in these runs. A 90-second observation would have missed it on all 12 VMs. Each recorded six natural collections during the full idle period. Ten VMs were within 1 MiB of their final 30-second cgroup median from the block ending at 270 seconds onward. The other two reached that point by 390 seconds. These are [observed timings](sessions.csv), not a Go scheduling guarantee.

| 384 KiB without pacing | HeapAlloc | HeapReleased | Idle heap still held | Sys − HeapReleased | Hysteria RSS | Cgroup |
|---|---:|---:|---:|---:|---:|---:|
| 90 s | 9.52 | 3.67 | 4.47 | 21.96 | 37.44 | 26.29 |
| 180 s | 1.82 | 14.26 | 2.61 | 11.99 | 27.92 | 16.49 |
| 300 s | 1.26 | 15.76 | 1.23 | 9.86 | 25.79 | 14.32 |
| 720 s | 1.32 | 16.78 | 0.22 | 8.93 | 24.90 | 13.46 |

The three measures have different accounting boundaries. The cgroup includes kernel charges and both services. RSS covers resident mappings in Hysteria. The Go estimate covers runtime-managed memory. At 384 KiB the cgroup median fell 12.83 MiB between 90 and 720 seconds. It stayed 2.54 MiB above the initial window. The manual GC window had the same cgroup median to two decimals. The subsequent FreeOSMemory window was only 0.15 MiB lower. The latter window includes a second collection and further elapsed time.

During churn at 384 KiB, early, middle and late one-user rest medians were 25.33, 25.63 and 25.85 MiB. Hysteria had 17 goroutines and 9 descriptors at each of these rest windows, then 9 and 8 after closure. The highest cgroup reading across all runs was 30.16 MiB. No cgroup OOM, kill, high or max events were observed. The observed return is substantial, but this test cannot rule out a slow multi-day leak or predict idle behavior under continuous background traffic.

### Delivery during churn

The server handled 12,672 additional client joins and as many departures across all arms. The continuing user received every interactive probe. Across the join windows, the number that missed 100 ms was 0 at 208 KiB, 4 at 384 KiB and 12 with pacing. All 9,936 TCP and 22,122 subsequent UDP checks across both suites succeeded.

During the five-user bursts at peak population, bulk missing was 24.434%, 3.071% and 3.889% respectively. The simultaneous small messages sharing a loaded socket met 100 ms at 94.531%, 93.052% and 92.976%. Their delivered p99 was 225.31, 347.22 and 347.35 ms. Preserving bulk data can come at the expense of real-time delivery. These churn runs used independent VMs and a different load duration from the paired tests.

## Before any production change

Retain 208 KiB on the live server. The next staging comparison should keep an unpaced baseline and separate socket draining from scheduling. Test a bounded queue with explicit limits on age and memory, and fairness between flows of one account. Report both late and missing traffic, queue residence time, and the cost of dropping old messages. Verify longer continuous low-level traffic before drawing a long-term memory conclusion. No such scheduler or operational change was deployed here.

### Evidence

[Run identities and hashes](audit.json) · [Compressed measurements](measurements.json.gz) · [SHA-256](SHA256SUMS) · [Frame counters](frames.csv) · [Offered loads and kernel drops](offers.csv) · [Pacer activity](pacing.csv) · [Individual runner comparisons](per-runner.csv) · [Per-VM memory windows](periods.csv) · [Reproduce offline](METHOD.md#reproduce-the-analysis)
