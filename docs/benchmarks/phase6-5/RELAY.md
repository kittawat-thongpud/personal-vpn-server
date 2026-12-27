# Where upstream UDP stalls

[Findings](README.md) · [Method and excluded attempt](METHOD.md) · [512 trials](relay-windows.csv) · [Paired changes](paired.csv) · [Actions](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/52094850087)

**Keep the current client receive size.** The SOCKS relay is a measurable bottleneck under some loads. Extra space at this socket can also hold frames in the queue long enough to miss the delivery deadline. With many evenly loaded sessions, the server's shared listener becomes much more important.

## One variable at a time

The listener is 416 KiB throughout. The table holds forwarding at 208 KiB and changes the **client** UDP relay from 208 KiB to 1 MiB. Each cell shows the smaller and then the larger queue. Timing columns are medians of four one-way percentiles in ms, for delivered frames only.

| Accounts · Mbps · grouping | Missing by deadline | Relay drops | Listener drops | p95 | p99 |
|---|---:|---:|---:|---:|---:|
| 1 · 28 · smooth | 2.55% → 2.74% | 4,281 → 4,598 | 0 → 0 | 56 → 59 | 108 → 316 |
| 1 · 56.5 · 40 ms | 59.18% → 59.25% | 31,512 → 28,629 | 22,744 → 24,527 | 98 → 150 | 182 → 465 |
| 5 · 56.5 · 40 ms | 8.73% → 6.94% | 14,800 → 2,524 | 14,756 → 18,017 | 98 → 263 | 267 → 372 |
| 20 · 56.5 · 40 ms | 7.45% → 7.16% | 975 → 0 | 24,330 → 24,318 | 101 → 102 | 353 → 335 |
| 45 · 56.5 · 40 ms | 17.31% → 18.80% | 0 → 0 | 58,917 → 63,922 | 97 → 98 | 288 → 290 |

- **One sender at 28 Mbps.** The relay counters match every missing application frame in aggregate for both sizes. Server forwarding, listener and test endpoint counters were zero. The larger queue increased tail delay. A repeat with paced traffic and instrumentation between SOCKS receive and QUIC send would help separate queuing from transport backpressure.
- **Five senders at 56.5 Mbps in 40 ms groups.** More payloads arrived on time in 4/4 paired trials at each server forwarding size. Under the 208 KiB server control, median p95 increased by about 165 ms and the listener accumulated additional drops. This illustrates how a local improvement can shift pressure downstream.
- **Forty-five senders at the same rate.** Each sender has a smaller share. The client relay had zero drops at both sizes under the 208 KiB control. The shared server listener still dropped tens of thousands of encrypted datagrams. The listener was held constant here. Its size sensitivity was measured in [Phase 6.4](../phase6-4/README.md).
- **Severe one-sender bursts.** The individual socket counters do not explain all missing frames. This test does not observe every transport queue or identify every expired datagram. In particular, a clean listener counter alone cannot prove complete delivery.

## Pooled stress mix

Both server forwarding sizes contribute equally to the following totals. High-rate offers have more frames. This is a lab stress mix, with no estimate of how often these conditions occur in the field.

| Metric | Relay 208 KiB | Relay 1 MiB |
|---|---:|---:|
| Offered frames | 12,633,600 | 12,633,600 |
| Verified within the deadline | 9,488,754 | 9,540,521 |
| Missing at the deadline | 3,144,846 (24.89%) | 3,093,079 (24.48%) |
| Additional datagrams seen in the next second | 2,183 | 29,088 |
| Relay socket drops | 1,778,920 | 1,663,669 |
| Listener socket drops | 959,385 | 965,570 |
| Forwarding socket drops | 0 | 0 |
| Test reader socket drops | 13,671 | 13,865 |
| Successful TCP checks | 3,072 / 3,072 | 3,072 / 3,072 |

The larger relay improved delivery in 120 of 256 matched pairs, tied in 76 and regressed in 60. Five-account cases contributed 48,961 of the 51,767 net extra verified payloads. The delayed count rose 13.3-fold. Changing **server forwarding alone** in the upstream workload improved delivery in 84 pairs, tied in 81 and regressed in 91. Nothing in this upstream experiment supports increasing forwarding to fix the upstream path.

## Accounting boundaries

The two socket decoders agreed on the measured role counters in the replacement run. There were no observed client transport socket drops outside the relay, qdisc drops, IPv4 send-buffer errors or verified duplicates. The extended drain captured 2,370 more socket drops. In 511/512 trials the full socket count matched the broader IPv4 namespace receive-buffer error delta. The remaining trial (20 accounts, repeat 1, forwarding 512 KiB, relay 1 MiB, 56.5 Mbps, 140 ms) had 40,255 namespace errors and 40,220 attributed socket drops including the extra drain. The **35 unassigned** are reported separately. The wider read interval and the individual socket intervals have different boundaries. This difference cannot be assigned to a particular socket.

These are Linux sing-box SOCKS measurements. They do not measure an Android VpnService or Windows Wintun receive queue, and they do not justify changing client defaults on those platforms.
