# Personal VPN server benchmark · Phase 1

[Detailed results and Actions runs](MEASUREMENTS.md) · [2,400 measured windows](matrix.csv) · [Earlier loopback and WAN baseline](../server-1.0.3/README.md)

## Decision

The nine runs used for the report completed all 96 jobs successfully. Three earlier runs recorded failed UDP integrity checks and are linked under data quality. A completed test can still contain a failed connection or a missed packet.

Keep the current server settings and VPS size while validating the bottleneck on the actual route. Test fair sharing of spare capacity in a lab next. The evidence supports separating congestion from server failure and checking new application traffic after a network interruption. There was no production deployment, traffic to the live VPS, change to the shipped server or client, or release.

The lab used the server configuration generator, distinct temporary credentials and real Xray and Hysteria processes on one logical CPU with a 1 GiB combined limit. Clients and echo endpoints ran on other CPUs in disposable Linux namespaces. The results cannot estimate an internet speed or maximum safe subscriber count for a specific VPS. A first echo measures a usable new tunnel stream. It does not exercise desktop or mobile TUN, app rules, DNS resolution, OS handover or the app recovery state machine.

## What changed when 20 accounts downloaded at once

Four repetitions with the project's Linux sing-box transport, ten accounts on each protocol, nominal 100 ms RTT, 20 ms variation per direction and 0.3% configured loss. Each 30-second trial had one interactive TCP stream and a UDP echo stream. The account carrying those probes alternated. These results come from the [access link experiment](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51850538931).

| Access model | Total Mbps | TCP p95 ms | UDP Δ p95 ms | Missed frames | Jain fairness | Server CPU |
|---|---:|---:|---:|---:|---:|---:|
| Shared 50 Mbps | 47.08 | 648.4 | 40.0 | 0.27% | 0.907 | 7.3% |
| 20 independent 2.5 Mbps caps | 46.31 | 365.3 | 29.6 | 0.23% | 0.999 | 7.9% |
| 20 independent 50 Mbps caps | 486.96 | 242.9 | 31.2 | 0.33% | 0.585 | 49.2% |

- Independent queues and equal caps at the same total capacity lowered TCP p95 in four of four pairs. The pooled p95 fell by 43.7% at a 1.6% cost in median throughput. This intervention changes both scheduling and rate limits. At two accounts the equal split reduced throughput from 45.07 to 26.51 Mbps. Fixed quotas can leave bandwidth idle. No fixed quota is recommended.
- The third case increases aggregate capacity twentyfold. With independent links the median individual protocol means were 3.85 Mbps for REALITY and 44.86 Mbps for Hysteria 2. This gap remains even without a common access cap. Uneven throughput alone does not prove that one protocol starves the other. Synthetic delay variation can reorder TCP packets.
- With a common 50 Mbps bottleneck the two other Linux sing-box controls produced 620.6 and 917.8 ms pooled TCP p95. The broad spread across runner sets makes the absolute value unsuitable as a production threshold. In the [queue sensitivity experiment](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51848926367), moving the simulated limit from 10,000 to 512 packets lowered TCP p95 from 620.6 to 594.8 ms, while doubling UDP Δ p95 from 40.0 to 81.3 ms. Missed frames rose from 10 to 272 of 3,000. Avoid translating a netem queue length directly to a VPS interface.

## Recovery and connection

- [Peregrine's pinned sing-box transport](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51848314624) and [standalone clients](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51847119412) each succeeded on 452 of 452 first attempts in simultaneous reconnects of up to 20 accounts. The maximum time to the first verified payload was under one second for both sets.
- Across complete bidirectional interruptions of 5, 15 and 60 seconds, each set passed 675 of 675 fresh connection probes after the path returned. Linux sing-box needed at most 320 ms after restoration. The previous stream survived the 5 and 15 second interruptions. After 60 seconds, 113/113 pre-existing REALITY streams and 0/112 Hysteria 2 streams responded within 15 seconds in each set. Existing clients could open new streams. Recovery in the app also depends on its own detection and retry timers.
- In [container fault injection](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51847119538), Docker restarted the targeted process once in each of six crashes. A paused process did not restart before the harness unpaused it after 12 seconds. The unaffected service kept responding to the sampled probes during each test. The standalone Hysteria clients missed the 30-second recovery window after a crash. The [120-second cross-check](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51847758748) places their median at about 30.6 seconds. The matching Linux sing-box test returned data on a new stream on all 15 existing clients in at most 611 ms. A process restart alone cannot characterize the user-visible recovery time.

## Complete screening matrix

[All 52 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51850385209) produced the required measurements. The grid crosses 1, 2, 5, 10 and 20 accounts, nominal RTTs of 30, 100, 200 and 300 ms, 0, 0.3, 1, 3 and 5% configured loss per direction, delay variation of 5, 20 and 50 ms and caps of 10, 50, 100 and 500 Mbps. Each protocol has 1,200 ten-second windows and 9,120 account attempts. Another 112 longer controls compare standalone clients at a fixed operating point. The [recovery](MEASUREMENTS.md) and access-link controls also use Linux sing-box.

- All 9,120 Hysteria 2 account trials returned a startup echo and then downloaded verified data. For REALITY, 9,106 achieved both. Another eight returned the first echo and then delivered zero bytes. Six missed the first check and subsequently downloaded data. All fourteen REALITY cases had 200–300 ms nominal RTT and 3–5% configured loss. These are separate application streams. A one-time health check can misrepresent subsequent usability in either direction.
- At 5% configured transport loss per direction, the median aggregate download across the 240 affected windows was 3.17 Mbps for REALITY and 42.36 Mbps for Hysteria 2. UDP echo frame misses were 4.34% and 11.26% respectively, including return-path loss and late packets. The median of each window's p95 absolute difference between consecutive UDP RTTs was 163.4 ms for REALITY and 40.0 ms for Hysteria 2. Jitter excludes missing pairs. Evaluate delay and loss together.
- The highest observed combined server memory reading in the grid was 173.16 MiB. Per-window CPU p95 was 3.58% for REALITY and 33.77% for Hysteria 2. A 10-second window can hide short peaks. Memory is a high-water mark across a shard. Neither figure includes the whole operating system.
- The original UDP receiver caught an unexpected packet during a first run. A focused check reproduced a packet from another source. Further diagnostics also caught an unexpected inner address or port on a reply from the relay. The accepted matrix reran every combination with distinct probe ports and strict sender and content checks. [Repeats with separate socket ranges](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51850731626) delivered 20,000 valid replies from 20,000 transmitted frames. The earlier events are recorded in [data quality](MEASUREMENTS.md#data-quality-and-repeat-tests). Their exact origin remains unconfirmed.

## Session longevity

[Two completed jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51846562875) provided 350 minutes plus 15 minutes on separate runners. Ten clients in each segment exchanged 16 KiB payloads every five seconds and probed a new stream once a minute. All 43,800 payload echoes and all 3,650 fresh stream probes succeeded. No persistent stream had to reopen. The server pair had 29 descriptors at every one-minute sample. On the longer run median charged memory moved from 14.30 MiB in the first five minutes to 15.59 MiB in the last five, peaking at 16.30 MiB.

The measured workload was light and steady. The longest uninterrupted lifetime tested was 5 h 50 min. [GitHub's hosted job limit](https://docs.github.com/en/actions/reference/limits) includes setup and artifact upload. Neither a continuous six-hour session nor a 24-hour soak has been demonstrated.

## Recommended next measurements

1. In the isolated lab, compare a shared queue, per-account sharing that can borrow unused capacity and an unchanged baseline at the same aggregate cap. Measure the slowest active user, total goodput, TCP p95, UDP variation, frame loss and CPU together. Repeat at low concurrency and with independent access links.
2. Test a local authenticated payload check in the lab during a paused process and a blocked path. Require repeated failures and service-specific evidence before considering an automated restart. Include false restarts during path loss in the evaluation.
3. With separate approval for field validation, collect passive per-service CPU, memory, retransmissions, drops and queue occupancy alongside time-stamped client observations. Compare the same route idle and loaded. Keep the client and server versions fixed.

## Reproduction

The benchmark workflows and test fixtures are on this branch only. The [evidence section](MEASUREMENTS.md#evidence) identifies every measured revision. The calibration and failed diagnostic attempts are outside the performance aggregates. The raw archives contain metrics keyed by artifact name. To reproduce the report from these archives, run the following in a temporary checkout at the repository root with Python 3.12. No credentials, server, network changes or downloads are required.

```bash
python - <<'PY'
import gzip, json, pathlib, sys
sys.path.insert(0, 'tests')
from phase1_report import IDS
for suite, (run, _) in IDS.items():
    root = pathlib.Path('.cache/replay') / str(run)
    root.mkdir(parents=True, exist_ok=True)
    data = pathlib.Path('docs/benchmarks/phase1-103') / (suite + '.json.gz')
    for name, obj in json.loads(gzip.decompress(data.read_bytes())).items():
        (root / (name + '.json')).write_text(json.dumps(obj), encoding='utf8')
PY
python tests/phase1_report.py .cache/replay .cache/report
```

The validator checks the benchmark revision in each artifact, full grid membership, counts, verified byte totals, outage controls and long-session durations. Gzip file bytes may differ by compression library. Compare decoded JSON, CSV values and measurements in that case.
