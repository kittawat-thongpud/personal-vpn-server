# Personal VPN server performance · 26 December 2026

[Measured revision](https://github.com/kittawat-thongpud/personal-vpn-server/tree/dbf04b9370b1f780b3dc0e8f18fb16eb378d43dd) · [Benchmark run](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51844281540) · [Client 1.0.3](https://github.com/kittawat-thongpud/personal-vpn-server/releases/tag/client-v1.0.3)

## Decision

Keep the current VPS size pending measurements on the actual route. In this 100 ms laboratory link the highest median CPU reading across the four download conditions was 6.35% of one server CPU. Server-pair peak memory was 26.38 MiB across the primary suites. The CPU could saturate in the unrestricted loopback stress test. There is no consistent evidence that changing the server version or purchasing more RAM would fix a slow connection.

Hysteria 2 delivered the higher median download rate in the two simulated conditions. First downloads were substantially slower than later ones. Check session reuse and count transport restarts during network changes before adjusting congestion control. Compare both protocols on the actual access network before changing protocol defaults. If production traffic is slow, correlate verified throughput with CPU, memory pressure, retransmissions and packet drops on that path. No server change was deployed.

## Latency and loss on the Peregrine server

Linux netem added 50 ms per direction to the VPN transport. There was no configured bandwidth cap. Per-direction packet loss was set to 0% or 0.3%. The two processes shared a single logical CPU on AMD EPYC 7763 64-Core Processor. Each row aggregates 24 downloads of 4 MiB across four freshly initialized server and client pairs. Each protocol ran first in two of the four trials. The first download follows echo probes. Later downloads may reuse warmed connections. The clients launched separately after netem was active, immediately before their own 20 warm-up echoes. The initial measurements from the [three-transfer pilot](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51843514534) were excluded.

| Loss | Protocol | Idle median ms | Loaded median/p95 ms | Loaded n | First Mbps | Later Mbps | All Mbps median [p10, p90] | CPU % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 0.0% | REALITY | 100.4 | 100.4/103.6 | 316 | 25.74 | 27.59 | 27.59 [22.18, 30.24] | 1.1 |
| 0.0% | Hysteria2 | 100.6 | 100.6/102.4 | 104 | 36.64 | 143.42 | 143.35 [36.65, 143.73] | 6.3 |
| 0.3% | REALITY | 100.5 | 100.4/101.6 | 600 | 18.41 | 18.55 | 18.55 [7.27, 27.70] | 0.8 |
| 0.3% | Hysteria2 | 100.6 | 100.7/102.4 | 115 | 34.95 | 106.63 | 105.39 [36.40, 143.34] | 6.1 |

- Median download change when adding loss was -32.8% for REALITY and -26.5% for Hysteria 2. The p10–p90 spread describes observed samples. The trials share connections, so they should not be treated as independent users.
- RTT is measured by a separate TCP echo stream in the same tunnel. Loaded samples overlap the download windows, including their edges. Longer downloads contribute more RTT samples. The CPU column shows the median fraction of one server CPU used during a transfer.
- The loss percentages refer to configured probabilities in netem. Traffic-control counters recorded 0 dropped and 179,466 sent at 0% and 196 dropped and 177,243 sent at 0.3% across the two protocols. Loss affects transport packets. Every downloaded byte was checked.
- The benchmark does not model radio handovers, uplink congestion, IP blocking or the route from China to a specific VPS. The simulated WAN comparison is between protocols on Peregrine only.

### Sensitivity to startup order

The [previous run](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51843708197) launched both clients before applying network delay. The second client had more time before its first download. The main results above use a new client just before each protocol test. The table below groups downloads by which protocol ran first, pooling equal numbers of lossy and loss-free trials. Each first-download cell is the median of four observations and each later cell includes twenty.

| Client timing | Protocol | Tested first, first Mbps | Tested first, later Mbps | Tested second, first Mbps | Tested second, later Mbps |
|---|---|---:|---:|---:|---:|
| Both prestarted | REALITY | 22.00 | 27.73 | 22.63 | 27.71 |
| Both prestarted | Hysteria 2 | 2.47 | 36.02 | 39.17 | 106.78 |
| Started separately | REALITY | 19.05 | 25.66 | 25.79 | 25.32 |
| Started separately | Hysteria 2 | 36.52 | 143.10 | 36.57 | 126.83 |

The Hysteria 2 first-download difference fell from 2.47 versus 39.17 Mbps to 36.52 versus 36.57 Mbps after controlling client launch timing. Client startup and pre-connection network conditions changed together. This experiment cannot assign the difference to either factor alone. It does show that testing a pre-existing session and testing a new connection under the same network conditions can yield very different results.

## Server processing capacity on loopback

Both legacy and Peregrine used the same pinned Xray v26.10.31 and Hysteria v2.13.0 executables with their respective generated configurations. Both servers shared one logical CPU on AMD EPYC 9V45 96-Core Processor. The client and destination run on the other CPUs for both tunneled and direct measurements. All speeds here describe short transfers within the runner.

| Profile | Protocol | New p50/p95 | TCP p50/p95 | UDP p50/p95 | Down/up Mbps | CPU % down/up | CPU ms/MiB down/up |
|---|---|---:|---:|---:|---:|---:|---:|
| Direct | raw | 0.180/0.228 | 0.024/0.026 | 0.027/0.033 | 31711.46/37103.69 | — | — |
| 0.1.1 | REALITY | 1.457/2.056 | 0.074/0.086 | 0.100/0.128 | 6383.60/6371.85 | 67.09/98.13 | 0.87/1.29 |
| 0.1.1 | Hysteria2 | 0.578/0.808 | 0.103/0.122 | 0.118/0.138 | 3649.14/3728.56 | 98.73/96.58 | 2.27/2.17 |
| 0.1.1 | mixed | — | — | — | 4955.16/4590.83 | 99.51/98.54 | 1.69/1.80 |
| Peregrine | REALITY | 1.403/2.198 | 0.072/0.098 | 0.099/0.114 | 6473.27/6347.66 | 65.33/98.28 | 0.83/1.30 |
| Peregrine | Hysteria2 | 0.555/0.728 | 0.100/0.125 | 0.113/0.131 | 3798.89/3822.66 | 98.53/96.45 | 2.17/2.12 |
| Peregrine | mixed | — | — | — | 5161.21/4690.01 | 99.44/98.53 | 1.62/1.76 |

- Switching from legacy to Peregrine changed the median by +1.4% down and -0.4% up for REALITY, +4.1% down and +2.5% up for Hysteria 2, and +4.2% down and +2.2% up with both busy. The six REALITY download samples ranged from 5,667–6,647 Mbps for legacy and 5,487–6,858 Mbps for Peregrine. In the earlier measurement on an Intel Xeon 6975P-C, REALITY download was 6.6% slower for Peregrine, and mixed download differed by less than 0.1%. The REALITY change switched sign between runs. These results do not establish a reproducible version regression.
- With no artificial delay, Hysteria 2 used 2.6 times the server CPU time per downloaded MiB of REALITY. Server-pair memory peaked at 26.38 MiB across both suites. The measurement excludes the OS, containers, clients and other VPS services.
- Each configuration ran twice in legacy → Peregrine → Peregrine → legacy order. Each round contained three 64 MiB transfers per direction and scenario. Mixed runs used one stream per protocol and report aggregate rates. New stream timings include SOCKS setup and first echo with an already-running client. TCP and UDP each used 40 measured echoes per round after three warm-ups. Latencies are milliseconds, CPU cost is CPU milliseconds per MiB.

## Reproduction and raw samples

The [workflow](../../../.github/workflows/server-benchmark.yml) ran [the harness](../../../tests/server_benchmark.py) in fresh Linux network namespaces with only loopback. Both servers were pinned to the same logical CPU with `GOMAXPROCS=1`. They shared a 1 GiB memory limit with swap disabled. Client and echo processes ran on other CPUs. Downloaded executables were verified against repository hashes before isolation. The harness generated temporary identities and certificates. No production profile or live server was used.

The control used [legacy-server-v0.1.1](https://github.com/kittawat-thongpud/personal-vpn-server/tree/f536226ed9264ec9c32eedd220a06a830ee56898). The [Peregrine client revision](https://github.com/kittawat-thongpud/personal-vpn-server/tree/f0d791594bbeec638e3a48acc7cf62f4daea7551) supplied the server source being evaluated. The benchmark branch adds only the workflow, harness and measurements.

- [loopback-samples.json](loopback-samples.json) · SHA-256 `15fe5452e7d397c562638a08823e95fe67d490347064815f642514176aed0279`
- [wan-samples.json](wan-samples.json) · SHA-256 `159c9845e82bf3aa3b000ac35fc54742a32902da2d04aabeeb20ca15262adb33`
- [prestarted-wan-samples.json](prestarted-wan-samples.json) · SHA-256 `a2d5f1fd614d68523fe4ff76d78b8a1dcc066f45cb108c81a5ed3e31991a37b0`
- [earlier-loopback-samples.json](earlier-loopback-samples.json) · SHA-256 `7100d8dc3a29c4ef0e27c7a6b10849e2f15c3338527e1d16307c4524e0f03b8e`
