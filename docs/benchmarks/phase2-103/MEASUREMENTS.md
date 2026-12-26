# Server A/B measurements · Phase 2

All runs use one logical CPU for the pair of VPN servers. The combined memory ceiling is 1 GiB. The container fault test caps each service at 512 MiB. All payloads stay inside a new Linux network namespace on a GitHub-hosted runner. The live VPS, real identities, DNS, OS packet capture, platform handover and UI state machines are outside these measurements.

In load tests, each user attempts a verified download. One client (alternating protocols in mixed repetitions) also exchanges interactive TCP payloads and a stream of 1,000-byte UDP echoes at 25 per second. Mbps is the median aggregate rate. Slowest is the median of the least-served account in each window, including zeros. Jain is the median per-window fairness index. TCP p95 pools completed round trips, giving more weight to faster trials. Incomplete streams are counted separately. UDP Δ p95 is the median of per-window 95th percentiles of absolute successive RTT changes between adjacent sequence numbers. Unreturned frames after the one-second drain are counted in Miss %. Jitter and loss settings apply per direction. CPU is the median usage of one server core unless stated otherwise.

Echo OK and With bytes refer to account attempts. Each arm can include timeouts or failed communication, even if the CI job completed. Tests preserve these observations.

## Frozen Phase 1 references

Original [Phase 1 evidence](https://github.com/kittawat-thongpud/personal-vpn-server/tree/f67039ec458131247817eb1d30cdff9ae953ac19/docs/benchmarks/phase1-103) was read from the committed archives and checked against the original digests and code revisions. Use the new paired A arms to estimate effects on the current runners. These historical values identify changes in the starting point.

| Users | Path | Trials | Total Mbps | Slowest Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Miss % | CPU % | TCP incomplete | Echo OK | With bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | shared | 4 | 45.07 | 3.58 | 0.586 | 280.3 | 23.4 | 0.33 | 6.05 | 0 | 8/8 | 8/8 |
| 2 | equal_total | 4 | 26.51 | 3.83 | 0.664 | 212.9 | 28.8 | 0.57 | 5.24 | 0 | 8/8 | 8/8 |
| 2 | per_user | 4 | 48.13 | 3.34 | 0.574 | 226.1 | 28.7 | 0.20 | 6.36 | 0 | 8/8 | 8/8 |
| 20 | shared | 4 | 47.08 | 1.06 | 0.907 | 648.4 | 40.0 | 0.27 | 7.26 | 0 | 80/80 | 80/80 |
| 20 | equal_total | 4 | 46.31 | 2.08 | 0.999 | 365.3 | 29.6 | 0.23 | 7.94 | 0 | 80/80 | 80/80 |
| 20 | per_user | 4 | 486.96 | 3.11 | 0.585 | 242.9 | 31.2 | 0.33 | 49.16 | 0 | 80/80 | 80/80 |


| Standalone client | Fault | Repeats | Restarts | OK by 30s | Probes | Median ms |
|---|---:|---:|---:|---:|---:|---:|
| REALITY | kill | 3 | 3 | 15 | 15 | 708.31 |
| REALITY | pause_12s | 1 | 0 | 5 | 5 | 12607.60 |
| Hysteria 2 | kill | 3 | 3 | 0 | 15 | — |
| Hysteria 2 | pause_12s | 1 | 0 | 5 | 5 | 12224.09 |

The historical pause was a Docker pause until the 12 s release. The new hang is a suspended server process, which Docker still reports as running. The historical standalone clients differ from the Linux sing-box monitor lab.

Phase 1 also measured a Hysteria 2 process crash with the pinned Linux core. Median fresh stream latency on existing clients was 608.75 ms. The long test recorded 0 missed payloads over 365 minutes across two independent runners. The new sessions measure incremental probe overhead and do not extend the maximum continuous lifetime tested.

## Server congestion control

The [paired CSV](matrix.csv) links each historical Phase 1 row to a new A and B on one runner. Each protocol crosses 1/2/5/10/20 users, 30/100/200/300 ms nominal RTT, 0/0.3/1/3/5% loss, 5/20/50 ms jitter and 10/50/100/500 Mbps. Each shard runs 30 shuffled conditions twice. The other half of each RTT/loss stratum reverses treatment order. Treat each 10-second trial as a screen. The two runs do not replay identical random packet drops.

REALITY uses Linux default CUBIC versus TCP BBR on the Xray inbound socket. The test inspects an established server socket after each switch. Hysteria 2 uses the server’s standard versus conservative BBR profile with client bandwidth hints ignored. The Hysteria tests verify the generated configuration and authenticated traffic, without runtime introspection of the QUIC controller. Each test uses standalone clients. Selective comparisons cannot establish performance in an app on a specific network.

| Transport | Subset | Arm | Trials | Total Mbps | Slowest Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Miss % | CPU % | TCP incomplete | Echo OK | With bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| REALITY | All | Phase 1 | 1200 | 8.84 | 1.10 | 0.935 | 424.2 | 56.9 | 1.86 | 0.68 | 9 | 9114/9120 | 9112/9120 |
| REALITY | All | A | 1200 | 8.88 | 1.13 | 0.940 | 424.9 | 58.4 | 1.69 | 0.63 | 12 | 9109/9120 | 9115/9120 |
| REALITY | All | B | 1200 | 45.20 | 5.03 | 0.960 | 631.2 | 43.9 | 1.63 | 1.43 | 7 | 9109/9120 | 9114/9120 |
| REALITY | No loss | Phase 1 | 240 | 44.82 | 4.04 | 0.926 | 646.1 | 40.0 | 2.26 | 1.33 | 2 | 1824/1824 | 1824/1824 |
| REALITY | No loss | A | 240 | 45.12 | 4.06 | 0.920 | 654.6 | 40.0 | 2.21 | 1.48 | 7 | 1824/1824 | 1824/1824 |
| REALITY | No loss | B | 240 | 46.36 | 7.78 | 0.992 | 536.2 | 39.7 | 0.00 | 1.57 | 0 | 1824/1824 | 1824/1824 |
| REALITY | High RTT/loss | Phase 1 | 240 | 2.59 | 0.30 | 0.900 | 716.4 | 209.4 | 4.67 | 0.42 | 3 | 1818/1824 | 1816/1824 |
| REALITY | High RTT/loss | A | 240 | 2.94 | 0.32 | 0.921 | 698.0 | 214.8 | 3.78 | 0.39 | 3 | 1816/1824 | 1820/1824 |
| REALITY | High RTT/loss | B | 240 | 36.03 | 4.27 | 0.944 | 972.3 | 227.2 | 6.96 | 1.11 | 4 | 1813/1824 | 1819/1824 |
| REALITY | 20 users | Phase 1 | 240 | 22.56 | 0.53 | 0.875 | 671.3 | 66.1 | 4.53 | 1.29 | 4 | 4796/4800 | 4796/4800 |
| REALITY | 20 users | A | 240 | 22.44 | 0.50 | 0.885 | 668.4 | 73.8 | 4.19 | 1.13 | 8 | 4797/4800 | 4796/4800 |
| REALITY | 20 users | B | 240 | 53.83 | 1.20 | 0.915 | 853.3 | 40.0 | 3.29 | 2.10 | 0 | 4799/4800 | 4797/4800 |
| Hysteria 2 | All | Phase 1 | 1200 | 45.18 | 4.26 | 0.982 | 560.0 | 40.0 | 4.34 | 6.42 | 2 | 9120/9120 | 9120/9120 |
| Hysteria 2 | All | A | 1200 | 45.02 | 4.33 | 0.983 | 564.1 | 40.0 | 4.33 | 6.07 | 1 | 9120/9120 | 9120/9120 |
| Hysteria 2 | All | B | 1200 | 37.78 | 1.83 | 0.872 | 426.5 | 40.0 | 4.15 | 5.35 | 4 | 9120/9120 | 9120/9120 |
| Hysteria 2 | No loss | Phase 1 | 240 | 45.45 | 4.71 | 0.981 | 541.6 | 40.0 | 0.26 | 6.76 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | No loss | A | 240 | 45.93 | 4.21 | 0.983 | 542.3 | 40.0 | 0.28 | 5.99 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | No loss | B | 240 | 42.52 | 2.50 | 0.884 | 414.5 | 39.9 | 0.23 | 5.82 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | High RTT/loss | Phase 1 | 240 | 41.50 | 5.84 | 0.985 | 931.8 | 40.0 | 10.17 | 5.37 | 1 | 1824/1824 | 1824/1824 |
| Hysteria 2 | High RTT/loss | A | 240 | 41.25 | 5.98 | 0.988 | 921.9 | 40.0 | 10.18 | 6.08 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | High RTT/loss | B | 240 | 31.37 | 1.14 | 0.679 | 778.4 | 40.0 | 9.88 | 4.50 | 4 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 20 users | Phase 1 | 240 | 58.58 | 1.60 | 0.976 | 965.4 | 40.6 | 4.09 | 9.61 | 2 | 4800/4800 | 4800/4800 |
| Hysteria 2 | 20 users | A | 240 | 59.25 | 1.51 | 0.976 | 1011.0 | 40.0 | 4.39 | 9.25 | 1 | 4800/4800 | 4800/4800 |
| Hysteria 2 | 20 users | B | 240 | 46.63 | 0.93 | 0.812 | 641.4 | 40.0 | 4.30 | 8.32 | 4 | 4800/4800 | 4800/4800 |

High RTT/loss means at least 200 ms and at least 3% configured loss. Subsets overlap. The following differences compare matched windows, B minus A, excluding unavailable pairs only for the relevant metric. For TCP these are differences of per-window p95 values. A positive throughput delta is favorable, a positive latency or CPU delta is a cost. The spread describes variation across conditions.

| Transport | Subset | Metric | Pairs | Δ p10 | Δ median | Δ p90 | Higher | Lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| REALITY | All | mbps | 1200 | -0.09 | 28.33 | 260.73 | 1021 | 179 |
| REALITY | All | slowest_mbps | 1200 | -0.12 | 2.72 | 40.12 | 1024 | 176 |
| REALITY | All | tcp_p95 | 1194 | -387.53 | 86.15 | 608.59 | 825 | 369 |
| REALITY | All | udp_delta_p95 | 1200 | -67.24 | 0.02 | 81.56 | 648 | 544 |
| REALITY | All | cpu | 1200 | -0.08 | 0.59 | 4.78 | 990 | 208 |
| REALITY | No loss | mbps | 240 | -0.72 | 0.15 | 76.90 | 137 | 103 |
| REALITY | No loss | slowest_mbps | 240 | -1.60 | 1.34 | 35.66 | 154 | 86 |
| REALITY | No loss | tcp_p95 | 240 | -1071.41 | -115.34 | 226.66 | 77 | 163 |
| REALITY | No loss | udp_delta_p95 | 240 | -40.72 | -0.99 | 7.03 | 68 | 169 |
| REALITY | No loss | cpu | 240 | -0.31 | -0.01 | 1.39 | 117 | 123 |
| REALITY | High RTT/loss | mbps | 240 | 4.25 | 32.09 | 182.83 | 235 | 5 |
| REALITY | High RTT/loss | slowest_mbps | 240 | 0.11 | 3.95 | 27.06 | 225 | 15 |
| REALITY | High RTT/loss | tcp_p95 | 238 | -274.21 | 254.39 | 1285.66 | 174 | 64 |
| REALITY | High RTT/loss | udp_delta_p95 | 240 | -156.87 | 10.19 | 122.57 | 130 | 110 |
| REALITY | High RTT/loss | cpu | 240 | 0.06 | 0.73 | 3.66 | 234 | 6 |
| REALITY | 20 users | mbps | 240 | -0.32 | 17.91 | 329.98 | 178 | 62 |
| REALITY | 20 users | slowest_mbps | 240 | -0.16 | 0.45 | 4.81 | 180 | 60 |
| REALITY | 20 users | tcp_p95 | 239 | -930.71 | 179.02 | 754.66 | 156 | 83 |
| REALITY | 20 users | udp_delta_p95 | 240 | -127.28 | 0.00 | 111.35 | 123 | 115 |
| REALITY | 20 users | cpu | 240 | -0.18 | 0.70 | 8.54 | 178 | 62 |
| Hysteria 2 | All | mbps | 1200 | -101.55 | -4.51 | 0.02 | 136 | 1064 |
| Hysteria 2 | All | slowest_mbps | 1200 | -22.97 | -1.53 | 0.20 | 230 | 970 |
| Hysteria 2 | All | tcp_p95 | 1200 | -272.38 | -55.84 | 56.56 | 265 | 935 |
| Hysteria 2 | All | udp_delta_p95 | 1200 | -22.97 | -0.84 | 11.86 | 457 | 740 |
| Hysteria 2 | All | cpu | 1200 | -6.49 | -0.31 | 0.93 | 444 | 754 |
| Hysteria 2 | No loss | mbps | 240 | -66.31 | -4.08 | 0.02 | 26 | 214 |
| Hysteria 2 | No loss | slowest_mbps | 240 | -23.56 | -1.52 | 0.25 | 49 | 191 |
| Hysteria 2 | No loss | tcp_p95 | 240 | -178.14 | -64.44 | 6.88 | 42 | 198 |
| Hysteria 2 | No loss | udp_delta_p95 | 240 | -21.02 | -0.39 | 8.82 | 96 | 144 |
| Hysteria 2 | No loss | cpu | 240 | -3.76 | -0.09 | 1.37 | 108 | 132 |
| Hysteria 2 | High RTT/loss | mbps | 240 | -190.55 | -8.45 | -0.05 | 22 | 218 |
| Hysteria 2 | High RTT/loss | slowest_mbps | 240 | -28.07 | -2.97 | -0.04 | 14 | 226 |
| Hysteria 2 | High RTT/loss | tcp_p95 | 240 | -634.23 | -86.85 | 222.49 | 78 | 162 |
| Hysteria 2 | High RTT/loss | udp_delta_p95 | 240 | -27.68 | -0.03 | 17.06 | 99 | 138 |
| Hysteria 2 | High RTT/loss | cpu | 240 | -11.82 | -1.31 | 0.29 | 45 | 195 |
| Hysteria 2 | 20 users | mbps | 240 | -147.77 | -2.37 | 0.05 | 40 | 200 |
| Hysteria 2 | 20 users | slowest_mbps | 240 | -6.22 | -0.18 | 0.14 | 63 | 177 |
| Hysteria 2 | 20 users | tcp_p95 | 240 | -443.81 | -78.84 | 189.73 | 59 | 181 |
| Hysteria 2 | 20 users | udp_delta_p95 | 240 | -28.46 | -0.59 | 18.88 | 83 | 157 |
| Hysteria 2 | 20 users | cpu | 240 | -18.30 | -0.09 | 1.37 | 107 | 132 |


| Transport | Block order | Pairs | Median Mbps Δ |
|---|---:|---:|---:|
| REALITY | A then B | 600 | 27.08 |
| REALITY | B then A | 600 | 29.04 |
| Hysteria 2 | A then B | 600 | -4.72 |
| Hysteria 2 | B then A | 600 | -4.37 |

### Initial connection and operating cost

Startup times include process launch and the first authenticated echo. Each failed echo or empty bulk transfer stays in the outcome counts. The two checks open different streams. Peak memory is the shared high-water mark for a whole shard, so its two arms cannot be separated. CPU p95 uses one sample per window.

| Transport | Arm | Both OK | Echo only | Bytes only | Both missed | Startup p95 ms | Idle median ms | Loaded TCP p99 ms | CPU p95 % | Shard peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| REALITY | Phase 1 | 9106 | 8 | 6 | 0 | 1556.9 | 175.0 | 897.9 | 3.58 | 98.86 |
| REALITY | A | 9104 | 5 | 11 | 0 | 1581.1 | 181.3 | 897.5 | 3.41 | 114.81 |
| REALITY | B | 9103 | 6 | 11 | 0 | 1540.4 | 178.5 | 994.5 | 10.54 | 114.81 |
| Hysteria 2 | Phase 1 | 9120 | 0 | 0 | 0 | 1607.0 | 173.0 | 995.3 | 33.77 | 173.16 |
| Hysteria 2 | A | 9120 | 0 | 0 | 0 | 1597.0 | 175.5 | 982.1 | 32.85 | 157.31 |
| Hysteria 2 | B | 9120 | 0 | 0 | 0 | 1600.3 | 170.9 | 778.5 | 24.18 | 155.19 |

### Outcomes by configured loss

Each bucket includes all account counts, nominal RTTs, jitter settings and bandwidth caps. Miss % is the share of missing application frames across both directions of an echo, including late arrivals.

| Transport | Loss % | Arm | Trials | Total Mbps | Slowest Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Miss % | CPU % | TCP incomplete | Echo OK | With bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| REALITY | 0 | Phase 1 | 240 | 44.82 | 4.04 | 0.926 | 646.1 | 40.0 | 2.26 | 1.33 | 2 | 1824/1824 | 1824/1824 |
| REALITY | 0 | A | 240 | 45.12 | 4.06 | 0.920 | 654.6 | 40.0 | 2.21 | 1.48 | 7 | 1824/1824 | 1824/1824 |
| REALITY | 0 | B | 240 | 46.36 | 7.78 | 0.992 | 536.2 | 39.7 | 0.00 | 1.57 | 0 | 1824/1824 | 1824/1824 |
| REALITY | 0.3 | Phase 1 | 240 | 13.37 | 2.05 | 0.911 | 391.9 | 40.0 | 1.29 | 0.93 | 0 | 1824/1824 | 1824/1824 |
| REALITY | 0.3 | A | 240 | 13.25 | 2.11 | 0.917 | 390.9 | 40.0 | 1.44 | 0.76 | 0 | 1824/1824 | 1824/1824 |
| REALITY | 0.3 | B | 240 | 45.64 | 5.57 | 0.966 | 600.8 | 40.0 | 0.04 | 1.33 | 0 | 1824/1824 | 1824/1824 |
| REALITY | 1 | Phase 1 | 240 | 8.58 | 1.16 | 0.940 | 376.5 | 40.1 | 0.94 | 0.69 | 0 | 1824/1824 | 1824/1824 |
| REALITY | 1 | A | 240 | 8.91 | 1.29 | 0.941 | 374.4 | 40.2 | 1.00 | 0.58 | 0 | 1823/1824 | 1824/1824 |
| REALITY | 1 | B | 240 | 45.68 | 6.05 | 0.948 | 616.0 | 40.0 | 0.26 | 1.55 | 1 | 1824/1824 | 1824/1824 |
| REALITY | 3 | Phase 1 | 240 | 4.82 | 0.58 | 0.944 | 390.6 | 147.0 | 0.49 | 0.55 | 1 | 1823/1824 | 1823/1824 |
| REALITY | 3 | A | 240 | 4.57 | 0.58 | 0.951 | 393.0 | 147.0 | 0.50 | 0.53 | 1 | 1821/1824 | 1820/1824 |
| REALITY | 3 | B | 240 | 43.58 | 4.23 | 0.936 | 677.7 | 151.0 | 1.71 | 1.59 | 1 | 1822/1824 | 1824/1824 |
| REALITY | 5 | Phase 1 | 240 | 3.17 | 0.39 | 0.958 | 448.3 | 163.4 | 4.34 | 0.46 | 6 | 1819/1824 | 1817/1824 |
| REALITY | 5 | A | 240 | 3.27 | 0.40 | 0.949 | 447.0 | 161.5 | 3.31 | 0.46 | 4 | 1817/1824 | 1823/1824 |
| REALITY | 5 | B | 240 | 41.84 | 3.31 | 0.920 | 741.7 | 210.5 | 6.11 | 1.16 | 5 | 1815/1824 | 1818/1824 |
| Hysteria 2 | 0 | Phase 1 | 240 | 45.45 | 4.71 | 0.981 | 541.6 | 40.0 | 0.26 | 6.76 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 0 | A | 240 | 45.93 | 4.21 | 0.983 | 542.3 | 40.0 | 0.28 | 5.99 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 0 | B | 240 | 42.52 | 2.50 | 0.884 | 414.5 | 39.9 | 0.23 | 5.82 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 0.3 | Phase 1 | 240 | 45.97 | 4.90 | 0.985 | 536.5 | 40.0 | 0.70 | 6.24 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 0.3 | A | 240 | 45.53 | 5.03 | 0.986 | 535.6 | 40.0 | 0.77 | 5.71 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 0.3 | B | 240 | 40.05 | 2.17 | 0.884 | 410.3 | 39.9 | 0.71 | 5.46 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 1 | Phase 1 | 240 | 45.53 | 4.19 | 0.984 | 538.0 | 40.0 | 2.41 | 7.56 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 1 | A | 240 | 45.06 | 4.56 | 0.981 | 552.8 | 40.0 | 2.37 | 7.19 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 1 | B | 240 | 38.77 | 1.83 | 0.875 | 416.6 | 40.0 | 2.25 | 5.82 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 3 | Phase 1 | 240 | 44.58 | 4.09 | 0.983 | 584.5 | 40.0 | 7.07 | 5.49 | 1 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 3 | A | 240 | 43.98 | 4.12 | 0.985 | 584.7 | 40.0 | 6.68 | 5.59 | 0 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 3 | B | 240 | 34.89 | 1.66 | 0.861 | 437.7 | 40.0 | 6.73 | 4.60 | 3 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 5 | Phase 1 | 240 | 42.36 | 3.80 | 0.979 | 622.1 | 40.0 | 11.26 | 6.01 | 1 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 5 | A | 240 | 42.46 | 4.04 | 0.981 | 617.1 | 40.0 | 11.56 | 7.10 | 1 | 1824/1824 | 1824/1824 |
| Hysteria 2 | 5 | B | 240 | 25.57 | 1.44 | 0.857 | 473.5 | 40.0 | 10.86 | 4.72 | 1 | 1824/1824 | 1824/1824 |

## QUIC profiles at 50 Mbps

Each of four runners used a different starting arm in a rotation. At 100 ms the link used 20 ms jitter and 0.3% loss. At 300 ms it used 50 ms and 5% loss. Each cell contains four 30-second runs.

| Users | RTT | Profile | Trials | Total Mbps | Slowest Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Miss % | CPU % | TCP incomplete | Echo OK | With bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 100 | default | 4 | 45.06 | 16.17 | 0.920 | 278.5 | 17.4 | 0.73 | 7.90 | 0 | 8/8 | 8/8 |
| 2 | 100 | conservative | 4 | 43.03 | 15.52 | 0.932 | 218.2 | 18.0 | 0.73 | 8.24 | 0 | 8/8 | 8/8 |
| 2 | 100 | reno | 4 | 7.97 | 3.70 | 0.990 | 159.0 | 39.7 | 0.50 | 2.62 | 0 | 8/8 | 8/8 |
| 2 | 100 | aggressive | 4 | 45.56 | 17.10 | 0.939 | 400.2 | 39.1 | 0.40 | 8.03 | 0 | 8/8 | 8/8 |
| 2 | 300 | default | 4 | 36.32 | 15.79 | 0.976 | 1808.6 | 114.2 | 35.43 | 6.56 | 0 | 8/8 | 8/8 |
| 2 | 300 | conservative | 4 | 22.00 | 2.41 | 0.706 | 1287.8 | 54.7 | 20.20 | 5.68 | 0 | 8/8 | 8/8 |
| 2 | 300 | reno | 4 | 0.69 | 0.25 | 0.945 | 976.8 | 202.4 | 9.23 | 0.72 | 0 | 8/8 | 8/8 |
| 2 | 300 | aggressive | 4 | 39.21 | 17.66 | 0.990 | 2021.9 | 85.5 | 33.17 | 7.77 | 0 | 8/8 | 8/8 |
| 20 | 100 | default | 4 | 46.52 | 1.89 | 0.982 | 368.4 | 40.0 | 0.67 | 9.49 | 0 | 80/80 | 80/80 |
| 20 | 100 | conservative | 4 | 46.47 | 1.47 | 0.968 | 306.8 | 28.5 | 0.77 | 10.94 | 0 | 80/80 | 80/80 |
| 20 | 100 | reno | 4 | 47.21 | 1.77 | 0.974 | 315.1 | 40.0 | 0.57 | 7.68 | 0 | 80/80 | 80/80 |
| 20 | 100 | aggressive | 4 | 46.56 | 1.45 | 0.920 | 509.1 | 40.0 | 0.43 | 9.72 | 0 | 80/80 | 80/80 |
| 20 | 300 | default | 4 | 43.45 | 1.23 | 0.837 | 1925.2 | 42.2 | 10.20 | 9.52 | 2 | 80/80 | 80/80 |
| 20 | 300 | conservative | 4 | 40.44 | 0.54 | 0.259 | 1140.7 | 40.0 | 10.03 | 9.53 | 0 | 80/80 | 80/80 |
| 20 | 300 | reno | 4 | 7.97 | 0.24 | 0.978 | 1180.9 | 177.3 | 11.87 | 2.06 | 0 | 80/80 | 80/80 |
| 20 | 300 | aggressive | 4 | 42.52 | 1.13 | 0.839 | 1700.1 | 56.2 | 10.97 | 9.60 | 3 | 80/80 | 80/80 |

## Access queues and spare capacity

All [queue trials](queues.csv) use the pinned sing-box core on Linux. Phase 1 is the original shared or independent netem path rerun here. Wire moves the netem stage to an IFB device after the traffic scheduler without adding a bandwidth limit before it. This is the placement control. FIFO, FQ-CoDel, fixed and borrow use HTB at 95% of nominal capacity, followed by the same simulated access link. FIFO versus FQ changes the leaf only. Fixed versus borrow changes only the per-user ceiling. CAKE uses its own shaper at the same 95% and directional host isolation. Compare against both the original and placement controls.

For borrower identification each test account has a dedicated loopback IP. This is an experimental label. Shared public IPs, roaming and multiple devices per account are not reproduced. These results cannot establish production per-credential attribution. The CPU column counts only the two server processes and excludes kernel scheduling overhead outside that cgroup.

Shared uses one 50 Mbps link per direction. Separate puts each account on its own 50 Mbps link. Spare provisions 20 classes with two active accounts. Stress uses 10 Mbps total, 300 ms RTT, 50 ms variation and 5% loss. Other rows use 100 ms RTT and 0.3% loss. The first account alternates between REALITY and Hysteria. Each group consists of four 30-second trials with test order reversed twice.
### Shared

Lower counts the paired trials with lower TCP p95 than their Phase 1 rerun.

| Active | Jitter | Policy | Trials | Total Mbps | Slowest Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Miss % | CPU % | TCP incomplete | Echo OK | With bytes | Lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 0 | phase1 | 4 | 45.74 | 5.06 | 0.623 | 175.7 | 20.1 | 0.23 | 7.52 | 0 | 8/8 | 8/8 | — |
| 2 | 0 | wire | 4 | 45.80 | 2.57 | 0.559 | 145.2 | 25.4 | 0.30 | 7.62 | 0 | 8/8 | 8/8 | 4/4 |
| 2 | 0 | fifo | 4 | 43.48 | 1.40 | 0.533 | 165.0 | 24.1 | 0.27 | 7.41 | 0 | 8/8 | 8/8 | 3/4 |
| 2 | 0 | fq | 4 | 43.36 | 3.34 | 0.583 | 194.6 | 26.2 | 0.30 | 7.17 | 0 | 8/8 | 8/8 | 3/4 |
| 2 | 0 | fixed | 4 | 25.45 | 3.73 | 0.667 | 176.1 | 10.8 | 0.27 | 5.58 | 0 | 8/8 | 8/8 | 3/4 |
| 2 | 0 | borrow | 4 | 43.20 | 3.92 | 0.599 | 197.2 | 25.7 | 0.43 | 7.26 | 0 | 8/8 | 8/8 | 2/4 |
| 2 | 0 | cake | 4 | 43.34 | 2.75 | 0.567 | 179.6 | 16.6 | 0.37 | 9.27 | 0 | 8/8 | 8/8 | 3/4 |
| 2 | 20 | phase1 | 4 | 45.11 | 2.79 | 0.566 | 269.1 | 32.1 | 0.37 | 4.48 | 0 | 8/8 | 8/8 | — |
| 2 | 20 | wire | 4 | 44.92 | 1.87 | 0.543 | 283.3 | 32.6 | 0.20 | 4.51 | 0 | 8/8 | 8/8 | 1/4 |
| 2 | 20 | fifo | 4 | 42.65 | 0.89 | 0.521 | 284.0 | 32.8 | 0.30 | 4.85 | 0 | 8/8 | 8/8 | 1/4 |
| 2 | 20 | fq | 4 | 42.48 | 2.53 | 0.563 | 258.9 | 30.6 | 0.27 | 4.91 | 0 | 8/8 | 8/8 | 3/4 |
| 2 | 20 | fixed | 4 | 23.54 | 2.25 | 0.605 | 255.2 | 31.7 | 0.27 | 4.15 | 0 | 8/8 | 8/8 | 3/4 |
| 2 | 20 | borrow | 4 | 42.53 | 2.43 | 0.561 | 248.1 | 19.4 | 0.23 | 5.02 | 0 | 8/8 | 8/8 | 3/4 |
| 2 | 20 | cake | 4 | 42.32 | 2.14 | 0.553 | 232.7 | 23.2 | 0.43 | 7.63 | 0 | 8/8 | 8/8 | 4/4 |
| 5 | 0 | phase1 | 4 | 46.42 | 3.17 | 0.694 | 237.6 | 28.3 | 0.27 | 7.60 | 0 | 20/20 | 20/20 | — |
| 5 | 0 | wire | 4 | 46.40 | 2.09 | 0.640 | 235.4 | 14.9 | 0.23 | 8.02 | 0 | 20/20 | 20/20 | 2/4 |
| 5 | 0 | fifo | 4 | 44.25 | 0.64 | 0.539 | 229.4 | 25.0 | 0.30 | 8.39 | 0 | 20/20 | 20/20 | 3/4 |
| 5 | 0 | fq | 4 | 43.79 | 2.59 | 0.669 | 213.3 | 12.5 | 0.40 | 9.23 | 0 | 20/20 | 20/20 | 4/4 |
| 5 | 0 | fixed | 4 | 29.66 | 2.86 | 0.820 | 210.7 | 26.6 | 0.43 | 7.50 | 0 | 20/20 | 20/20 | 4/4 |
| 5 | 0 | borrow | 4 | 43.84 | 2.61 | 0.696 | 227.7 | 16.1 | 0.13 | 9.17 | 0 | 20/20 | 20/20 | 4/4 |
| 5 | 0 | cake | 4 | 43.52 | 2.10 | 0.653 | 216.1 | 13.5 | 0.27 | 10.36 | 0 | 20/20 | 20/20 | 3/4 |
| 5 | 20 | phase1 | 4 | 45.92 | 1.93 | 0.591 | 301.3 | 30.2 | 0.57 | 6.21 | 0 | 20/20 | 20/20 | — |
| 5 | 20 | wire | 4 | 45.78 | 1.37 | 0.564 | 302.6 | 33.2 | 0.17 | 6.34 | 0 | 20/20 | 20/20 | 1/4 |
| 5 | 20 | fifo | 4 | 43.76 | 0.59 | 0.515 | 324.3 | 40.5 | 0.33 | 6.92 | 0 | 20/20 | 20/20 | 0/4 |
| 5 | 20 | fq | 4 | 43.48 | 2.22 | 0.647 | 269.8 | 27.9 | 0.37 | 7.28 | 0 | 20/20 | 20/20 | 4/4 |
| 5 | 20 | fixed | 4 | 27.50 | 2.12 | 0.757 | 278.7 | 29.6 | 0.20 | 5.97 | 0 | 20/20 | 20/20 | 4/4 |
| 5 | 20 | borrow | 4 | 43.30 | 1.86 | 0.645 | 268.0 | 28.6 | 0.23 | 7.11 | 0 | 20/20 | 20/20 | 4/4 |
| 5 | 20 | cake | 4 | 43.05 | 1.70 | 0.637 | 281.9 | 28.5 | 0.23 | 8.53 | 0 | 20/20 | 20/20 | 4/4 |
| 10 | 0 | phase1 | 4 | 46.98 | 1.81 | 0.786 | 305.7 | 25.4 | 0.27 | 8.22 | 0 | 40/40 | 40/40 | — |
| 10 | 0 | wire | 4 | 46.64 | 1.56 | 0.716 | 279.4 | 31.7 | 0.37 | 8.71 | 0 | 40/40 | 40/40 | 2/4 |
| 10 | 0 | fifo | 4 | 44.54 | 0.47 | 0.559 | 278.0 | 34.2 | 0.13 | 9.71 | 0 | 40/40 | 40/40 | 2/4 |
| 10 | 0 | fq | 4 | 44.11 | 2.40 | 0.868 | 231.0 | 16.2 | 0.30 | 10.13 | 0 | 40/40 | 40/40 | 3/4 |
| 10 | 0 | fixed | 4 | 34.34 | 2.27 | 0.927 | 222.8 | 13.6 | 0.20 | 7.86 | 0 | 40/40 | 40/40 | 3/4 |
| 10 | 0 | borrow | 4 | 44.18 | 2.26 | 0.866 | 248.8 | 16.8 | 0.10 | 10.13 | 0 | 40/40 | 40/40 | 2/4 |
| 10 | 0 | cake | 4 | 44.06 | 2.09 | 0.817 | 237.4 | 17.8 | 0.23 | 10.94 | 0 | 40/40 | 40/40 | 3/4 |
| 10 | 20 | phase1 | 4 | 46.63 | 1.46 | 0.753 | 360.4 | 35.0 | 0.23 | 6.33 | 0 | 40/40 | 40/40 | — |
| 10 | 20 | wire | 4 | 46.50 | 1.19 | 0.682 | 371.4 | 35.0 | 0.37 | 7.05 | 0 | 40/40 | 40/40 | 1/4 |
| 10 | 20 | fifo | 4 | 44.30 | 0.41 | 0.520 | 345.1 | 59.1 | 0.30 | 8.01 | 0 | 40/40 | 40/40 | 2/4 |
| 10 | 20 | fq | 4 | 43.78 | 1.64 | 0.790 | 281.0 | 28.8 | 0.27 | 8.86 | 0 | 40/40 | 40/40 | 3/4 |
| 10 | 20 | fixed | 4 | 33.13 | 1.91 | 0.908 | 292.1 | 16.0 | 0.60 | 6.17 | 0 | 40/40 | 40/40 | 4/4 |
| 10 | 20 | borrow | 4 | 44.00 | 1.79 | 0.784 | 335.9 | 23.5 | 0.33 | 8.15 | 0 | 40/40 | 40/40 | 2/4 |
| 10 | 20 | cake | 4 | 43.72 | 1.50 | 0.749 | 304.0 | 25.2 | 0.17 | 9.30 | 0 | 40/40 | 40/40 | 2/4 |
| 20 | 0 | phase1 | 4 | 47.20 | 1.36 | 0.967 | 391.8 | 36.8 | 0.23 | 6.59 | 0 | 80/80 | 80/80 | — |
| 20 | 0 | wire | 4 | 47.14 | 1.03 | 0.904 | 302.2 | 39.9 | 0.27 | 7.59 | 0 | 80/80 | 80/80 | 4/4 |
| 20 | 0 | fifo | 4 | 44.71 | 0.41 | 0.612 | 256.8 | 31.4 | 0.40 | 9.25 | 0 | 80/80 | 80/80 | 4/4 |
| 20 | 0 | fq | 4 | 44.34 | 1.79 | 0.986 | 272.9 | 14.3 | 0.53 | 8.08 | 0 | 80/80 | 80/80 | 3/4 |
| 20 | 0 | fixed | 4 | 41.72 | 1.80 | 0.995 | 257.6 | 29.6 | 0.27 | 7.33 | 0 | 80/80 | 80/80 | 4/4 |
| 20 | 0 | borrow | 4 | 44.39 | 1.82 | 0.993 | 279.3 | 21.5 | 0.33 | 8.02 | 0 | 80/80 | 80/80 | 4/4 |
| 20 | 0 | cake | 4 | 44.35 | 1.70 | 0.973 | 298.5 | 27.4 | 0.37 | 9.71 | 0 | 80/80 | 80/80 | 4/4 |
| 20 | 20 | phase1 | 4 | 46.78 | 1.22 | 0.898 | 827.2 | 38.9 | 0.17 | 6.46 | 0 | 80/80 | 80/80 | — |
| 20 | 20 | wire | 4 | 46.99 | 0.92 | 0.800 | 676.4 | 41.5 | 0.40 | 6.88 | 0 | 80/80 | 80/80 | 3/4 |
| 20 | 20 | fifo | 4 | 44.56 | 0.33 | 0.523 | 371.8 | 62.8 | 0.10 | 8.38 | 0 | 80/80 | 80/80 | 4/4 |
| 20 | 20 | fq | 4 | 44.21 | 1.60 | 0.965 | 338.1 | 27.1 | 0.20 | 7.31 | 0 | 80/80 | 80/80 | 4/4 |
| 20 | 20 | fixed | 4 | 40.10 | 1.56 | 0.988 | 310.1 | 23.3 | 0.43 | 5.90 | 0 | 80/80 | 80/80 | 4/4 |
| 20 | 20 | borrow | 4 | 44.38 | 1.66 | 0.972 | 359.6 | 37.0 | 0.27 | 7.10 | 0 | 80/80 | 80/80 | 4/4 |
| 20 | 20 | cake | 4 | 44.26 | 1.38 | 0.930 | 382.0 | 30.6 | 0.23 | 8.50 | 0 | 80/80 | 80/80 | 4/4 |

### Spare

Lower counts the paired trials with lower TCP p95 than their Phase 1 rerun.

| Active | Jitter | Policy | Trials | Total Mbps | Slowest Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Miss % | CPU % | TCP incomplete | Echo OK | With bytes | Lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 20 | phase1 | 4 | 44.36 | 3.47 | 0.585 | 263.5 | 31.9 | 0.27 | 7.06 | 0 | 8/8 | 8/8 | — |
| 2 | 20 | fixed | 4 | 3.93 | 1.72 | 0.985 | 320.7 | 40.0 | 0.27 | 1.74 | 0 | 8/8 | 8/8 | 2/4 |
| 2 | 20 | borrow | 4 | 42.64 | 3.03 | 0.576 | 268.6 | 32.0 | 0.27 | 7.22 | 0 | 8/8 | 8/8 | 3/4 |
| 2 | 20 | cake | 4 | 42.12 | 2.00 | 0.553 | 240.8 | 15.2 | 0.37 | 10.14 | 0 | 8/8 | 8/8 | 3/4 |

### Separate

Lower counts the paired trials with lower TCP p95 than their Phase 1 rerun.

| Active | Jitter | Policy | Trials | Total Mbps | Slowest Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Miss % | CPU % | TCP incomplete | Echo OK | With bytes | Lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 20 | phase1 | 4 | 48.73 | 3.70 | 0.581 | 232.1 | 29.9 | 0.37 | 6.93 | 0 | 8/8 | 8/8 | — |
| 2 | 20 | wire | 4 | 47.22 | 2.76 | 0.562 | 230.8 | 29.8 | 0.30 | 7.18 | 0 | 8/8 | 8/8 | 3/4 |
| 2 | 20 | borrow | 4 | 47.11 | 2.50 | 0.556 | 234.3 | 31.5 | 0.23 | 7.11 | 0 | 8/8 | 8/8 | 2/4 |
| 2 | 20 | cake | 4 | 47.58 | 3.22 | 0.572 | 212.6 | 27.5 | 0.37 | 10.46 | 0 | 8/8 | 8/8 | 4/4 |
| 20 | 20 | phase1 | 4 | 491.45 | 2.76 | 0.592 | 233.0 | 27.3 | 0.27 | 56.43 | 0 | 80/80 | 80/80 | — |
| 20 | 20 | wire | 4 | 473.33 | 2.07 | 0.559 | 215.1 | 27.1 | 0.33 | 58.50 | 0 | 80/80 | 80/80 | 2/4 |
| 20 | 20 | borrow | 4 | 474.70 | 2.00 | 0.561 | 220.2 | 30.7 | 0.23 | 61.98 | 0 | 80/80 | 80/80 | 3/4 |
| 20 | 20 | cake | 4 | 447.05 | 2.08 | 0.562 | 230.6 | 39.9 | 0.33 | 95.14 | 0 | 80/80 | 80/80 | 3/4 |

### Stress

Lower counts the paired trials with lower TCP p95 than their Phase 1 rerun.

| Active | Jitter | Policy | Trials | Total Mbps | Slowest Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Miss % | CPU % | TCP incomplete | Echo OK | With bytes | Lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 50 | phase1 | 4 | 7.82 | 0.26 | 0.534 | 882.0 | 160.4 | 19.57 | 2.97 | 0 | 8/8 | 8/8 | — |
| 2 | 50 | wire | 4 | 8.03 | 0.18 | 0.523 | 1114.2 | 212.9 | 29.23 | 3.29 | 0 | 8/8 | 8/8 | 1/4 |
| 2 | 50 | fifo | 4 | 7.10 | 0.19 | 0.528 | 1179.7 | 184.4 | 27.53 | 2.88 | 0 | 8/8 | 8/8 | 1/4 |
| 2 | 50 | fq | 4 | 7.15 | 0.21 | 0.530 | 1018.9 | 179.9 | 21.53 | 3.00 | 0 | 8/8 | 8/8 | 2/4 |
| 2 | 50 | fixed | 4 | 3.90 | 0.16 | 0.544 | 958.0 | 140.3 | 21.20 | 2.22 | 0 | 8/8 | 8/8 | 2/4 |
| 2 | 50 | borrow | 4 | 7.12 | 0.15 | 0.521 | 1011.8 | 178.5 | 22.67 | 2.88 | 0 | 8/8 | 8/8 | 1/4 |
| 2 | 50 | cake | 4 | 6.21 | 0.21 | 0.533 | 1023.0 | 169.4 | 22.77 | 2.94 | 0 | 8/8 | 8/8 | 1/4 |
| 20 | 50 | phase1 | 4 | 8.99 | 0.11 | 0.697 | 2621.1 | 133.2 | 14.20 | 2.80 | 1 | 79/80 | 79/80 | — |
| 20 | 50 | wire | 4 | 8.96 | 0.10 | 0.673 | 2026.3 | 314.6 | 32.27 | 2.92 | 0 | 79/80 | 80/80 | 3/4 |
| 20 | 50 | fifo | 4 | 8.09 | 0.08 | 0.620 | 2057.3 | 268.8 | 37.03 | 2.81 | 2 | 80/80 | 80/80 | 4/4 |
| 20 | 50 | fq | 4 | 8.04 | 0.13 | 0.737 | 1298.9 | 149.5 | 23.93 | 3.35 | 0 | 80/80 | 80/80 | 3/4 |
| 20 | 50 | fixed | 4 | 5.76 | 0.12 | 0.860 | 1563.5 | 195.3 | 24.07 | 2.26 | 1 | 80/80 | 80/80 | 4/4 |
| 20 | 50 | borrow | 4 | 8.06 | 0.13 | 0.760 | 1412.1 | 179.8 | 21.23 | 3.27 | 1 | 80/80 | 80/80 | 3/4 |
| 20 | 50 | cake | 4 | 7.99 | 0.11 | 0.714 | 1347.0 | 150.7 | 23.83 | 3.57 | 0 | 80/80 | 80/80 | 4/4 |

## Congestion and scheduling together

[Four matched repetitions](interaction.csv) with the pinned Linux sing-box client per arm. TCP is all REALITY without a scheduler. All other rows alternate REALITY and Hysteria 2 accounts. Phase1 is the original shared queue. FQ, borrow and CAKE are defined above. Only the Xray sender algorithm changes within each pair. Hysteria remains on standard BBR. Each account gets a distinct loopback IP. Each trial lasts 30 seconds. The cap is 50 Mbps, with 20 ms jitter and 0.3% loss at 100 ms RTT, or 50 ms and 5% loss at 300 ms. Per-protocol rates are the median over runs of each protocol’s mean per account.

| Users | RTT | Path | TCP | REALITY each | Hy2 each | Trials | Total Mbps | Slowest Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Miss % | CPU % | TCP incomplete | Echo OK | With bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 100 | tcp | CUBIC | 3.45 | — | 4 | 6.90 | 3.13 | 0.987 | 138.8 | 39.9 | 0.00 | 0.63 | 0 | 8/8 | 8/8 |
| 2 | 100 | tcp | BBR | 22.78 | — | 4 | 45.56 | 20.86 | 0.993 | 297.0 | 36.7 | 0.00 | 1.30 | 0 | 8/8 | 8/8 |
| 2 | 100 | phase1 | CUBIC | 3.45 | 41.46 | 4 | 44.73 | 3.45 | 0.583 | 268.7 | 34.8 | 0.30 | 5.55 | 0 | 8/8 | 8/8 |
| 2 | 100 | phase1 | BBR | 23.31 | 21.77 | 4 | 45.19 | 20.76 | 0.993 | 289.0 | 31.0 | 0.23 | 5.02 | 0 | 8/8 | 8/8 |
| 2 | 100 | fq | CUBIC | 2.08 | 40.32 | 4 | 42.56 | 2.08 | 0.551 | 257.4 | 19.3 | 0.17 | 5.78 | 0 | 8/8 | 8/8 |
| 2 | 100 | fq | BBR | 20.75 | 22.08 | 4 | 42.83 | 20.75 | 0.999 | 261.7 | 29.1 | 0.27 | 5.56 | 0 | 8/8 | 8/8 |
| 2 | 100 | borrow | CUBIC | 3.09 | 39.55 | 4 | 42.59 | 3.09 | 0.578 | 269.2 | 21.5 | 0.20 | 5.70 | 0 | 8/8 | 8/8 |
| 2 | 100 | borrow | BBR | 21.12 | 21.91 | 4 | 42.94 | 21.12 | 1.000 | 264.4 | 30.3 | 0.30 | 5.53 | 0 | 8/8 | 8/8 |
| 2 | 100 | cake | CUBIC | 2.43 | 39.82 | 4 | 42.24 | 2.43 | 0.561 | 242.0 | 20.7 | 0.37 | 8.70 | 0 | 8/8 | 8/8 |
| 2 | 100 | cake | BBR | 21.00 | 21.92 | 4 | 42.85 | 21.00 | 1.000 | 262.1 | 28.6 | 0.27 | 6.50 | 0 | 8/8 | 8/8 |
| 2 | 300 | tcp | CUBIC | 0.30 | — | 4 | 0.60 | 0.23 | 0.972 | 970.3 | 261.8 | 16.47 | 0.23 | 0 | 8/8 | 8/8 |
| 2 | 300 | tcp | BBR | 16.16 | — | 4 | 32.32 | 15.15 | 0.994 | 1127.7 | 371.7 | 22.17 | 0.73 | 1 | 8/8 | 8/8 |
| 2 | 300 | phase1 | CUBIC | 0.25 | 31.13 | 4 | 31.34 | 0.25 | 0.508 | 893.4 | 153.3 | 14.90 | 4.66 | 0 | 8/8 | 8/8 |
| 2 | 300 | phase1 | BBR | 16.94 | 15.79 | 4 | 32.74 | 13.18 | 0.954 | 1150.3 | 126.6 | 8.20 | 4.10 | 0 | 8/8 | 8/8 |
| 2 | 300 | fq | CUBIC | 0.21 | 31.92 | 4 | 32.13 | 0.21 | 0.507 | 982.5 | 164.1 | 22.87 | 4.38 | 0 | 8/8 | 8/8 |
| 2 | 300 | fq | BBR | 14.50 | 19.48 | 4 | 33.47 | 14.50 | 0.979 | 1031.3 | 154.5 | 12.10 | 4.38 | 0 | 8/8 | 8/8 |
| 2 | 300 | borrow | CUBIC | 0.16 | 21.12 | 4 | 21.34 | 0.16 | 0.509 | 853.1 | 178.9 | 18.77 | 4.34 | 0 | 8/8 | 8/8 |
| 2 | 300 | borrow | BBR | 15.86 | 16.00 | 4 | 30.29 | 13.14 | 0.988 | 1012.8 | 174.9 | 15.80 | 4.48 | 0 | 7/8 | 8/8 |
| 2 | 300 | cake | CUBIC | 0.18 | 24.68 | 4 | 24.83 | 0.18 | 0.508 | 1382.4 | 185.3 | 31.90 | 5.28 | 0 | 8/8 | 8/8 |
| 2 | 300 | cake | BBR | 4.30 | 14.91 | 4 | 24.14 | 4.30 | 0.728 | 995.3 | 174.0 | 9.33 | 4.52 | 0 | 8/8 | 8/8 |
| 20 | 100 | tcp | CUBIC | 2.35 | — | 4 | 47.04 | 1.39 | 0.945 | 432.7 | 40.0 | 0.00 | 1.58 | 0 | 80/80 | 80/80 |
| 20 | 100 | tcp | BBR | 2.32 | — | 4 | 46.31 | 1.66 | 0.960 | 415.0 | 40.0 | 0.00 | 1.54 | 0 | 80/80 | 80/80 |
| 20 | 100 | phase1 | CUBIC | 1.86 | 2.85 | 4 | 47.05 | 1.08 | 0.901 | 601.3 | 40.0 | 0.33 | 6.87 | 0 | 80/80 | 80/80 |
| 20 | 100 | phase1 | BBR | 2.67 | 2.01 | 4 | 46.79 | 1.52 | 0.901 | 436.6 | 40.0 | 0.40 | 5.76 | 0 | 80/80 | 80/80 |
| 20 | 100 | fq | CUBIC | 1.82 | 2.60 | 4 | 44.26 | 1.58 | 0.968 | 317.0 | 31.6 | 0.30 | 8.10 | 0 | 80/80 | 80/80 |
| 20 | 100 | fq | BBR | 2.19 | 2.21 | 4 | 43.99 | 2.09 | 1.000 | 321.8 | 21.3 | 0.27 | 7.06 | 0 | 80/80 | 80/80 |
| 20 | 100 | borrow | CUBIC | 1.85 | 2.58 | 4 | 44.32 | 1.60 | 0.970 | 362.3 | 30.2 | 0.43 | 8.01 | 0 | 80/80 | 80/80 |
| 20 | 100 | borrow | BBR | 2.20 | 2.21 | 4 | 44.14 | 2.01 | 1.000 | 345.3 | 34.1 | 0.37 | 7.28 | 0 | 80/80 | 80/80 |
| 20 | 100 | cake | CUBIC | 1.61 | 2.80 | 4 | 44.14 | 1.42 | 0.930 | 361.0 | 23.4 | 0.17 | 9.34 | 0 | 80/80 | 80/80 |
| 20 | 100 | cake | BBR | 2.19 | 2.21 | 4 | 44.06 | 2.10 | 1.000 | 370.4 | 30.6 | 0.30 | 8.42 | 0 | 80/80 | 80/80 |
| 20 | 300 | tcp | CUBIC | 0.27 | — | 4 | 5.49 | 0.17 | 0.923 | 976.7 | 271.4 | 18.33 | 0.41 | 0 | 80/80 | 80/80 |
| 20 | 300 | tcp | BBR | 2.09 | — | 4 | 41.72 | 0.64 | 0.754 | 2250.8 | 89.6 | 29.17 | 1.30 | 2 | 80/80 | 79/80 |
| 20 | 300 | phase1 | CUBIC | 0.21 | 4.06 | 4 | 42.66 | 0.14 | 0.483 | 1622.3 | 178.5 | 16.50 | 7.35 | 2 | 79/80 | 79/80 |
| 20 | 300 | phase1 | BBR | 1.83 | 2.12 | 4 | 40.21 | 0.70 | 0.819 | 1628.0 | 271.7 | 32.33 | 6.94 | 4 | 79/80 | 80/80 |
| 20 | 300 | fq | CUBIC | 0.18 | 3.73 | 4 | 39.10 | 0.06 | 0.547 | 1336.0 | 186.8 | 22.93 | 10.13 | 0 | 79/80 | 78/80 |
| 20 | 300 | fq | BBR | 1.95 | 2.06 | 4 | 39.70 | 1.05 | 0.980 | 1655.4 | 182.3 | 14.40 | 7.22 | 1 | 80/80 | 70/80 |
| 20 | 300 | borrow | CUBIC | 0.20 | 3.69 | 4 | 38.84 | 0.12 | 0.549 | 1140.4 | 188.8 | 24.87 | 9.53 | 0 | 80/80 | 80/80 |
| 20 | 300 | borrow | BBR | 1.91 | 2.12 | 4 | 40.21 | 1.39 | 0.990 | 1411.3 | 179.7 | 11.97 | 7.72 | 0 | 79/80 | 79/80 |
| 20 | 300 | cake | CUBIC | 0.17 | 3.66 | 4 | 38.27 | 0.11 | 0.546 | 990.8 | 195.6 | 30.57 | 12.54 | 1 | 78/80 | 79/80 |
| 20 | 300 | cake | BBR | 1.82 | 2.13 | 4 | 39.48 | 1.01 | 0.981 | 1347.2 | 184.9 | 22.97 | 9.09 | 0 | 80/80 | 80/80 |

## Receiver sensitivity at high loss

In one mixed BBR plus FQ-CoDel window from the previous section, all ten Hysteria downloads closed without bytes. This follow-up separately instruments the test destination. It compares the original eight-second wait for the first payload with a 90-second allowance. After data starts the original handler is unchanged. All trials here have the REALITY account carrying the interaction probe, matching the affected window. Each cell has eight trials on four runners, 20 accounts, 300 ms nominal RTT, 50 ms delay variation, 5% loss and 50 Mbps. A counted idle close concerns a waiting receiver, with no per-connection attribution to a specific missing download. The close counter covers observations through the end of the trial. Original failures remain included above.

| TCP | Path | Wait s | Idle closes | Peer closed first | Errors | Max first-byte wait ms | REALITY empty /80 | Hy2 empty /80 | Worst Hy2 empty /10 | Mbps |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| default | phase1 | 8 | 1 | 0 | 0 | 7966.41 | 2 | 1 | 1 | 42.06 |
| default | phase1 | 90 | 0 | 0 | 0 | 7734.98 | 1 | 0 | 0 | 42.48 |
| default | fq | 8 | 0 | 0 | 0 | 6282.71 | 0 | 0 | 0 | 38.52 |
| default | fq | 90 | 0 | 0 | 0 | 6759.32 | 0 | 0 | 0 | 39.29 |
| default | borrow | 8 | 0 | 0 | 0 | 7575.58 | 1 | 0 | 0 | 39.14 |
| default | borrow | 90 | 0 | 0 | 0 | 7547.38 | 1 | 0 | 0 | 38.84 |
| bbr | phase1 | 8 | 0 | 0 | 0 | 6826.90 | 0 | 0 | 0 | 40.01 |
| bbr | phase1 | 90 | 0 | 0 | 0 | 7307.62 | 0 | 0 | 0 | 39.66 |
| bbr | fq | 8 | 0 | 0 | 0 | 7131.93 | 1 | 0 | 0 | 39.89 |
| bbr | fq | 90 | 0 | 1 | 0 | 7152.00 | 1 | 0 | 0 | 39.70 |
| bbr | borrow | 8 | 0 | 0 | 0 | 7082.98 | 0 | 0 | 0 | 39.91 |
| bbr | borrow | 90 | 0 | 0 | 0 | 6780.15 | 0 | 0 | 0 | 39.74 |

## Recovery and synchronized reconnects

Same pinned sing-box core on Linux as in Phase 1. [Per-client times](recovery.csv) include the first verified payload after path restoration. Outage scenarios block both transport directions for 5, 15 or 60 seconds. Every authentication probe during blackout must fail. The stable link has a nominal 100 ms RTT and 100 Mbps. A retains the running core and checks a fresh stream concurrently with the previous stream. B closes the client, restarts and checks a new stream. B necessarily discards old streams. We include process setup time and allow 30 seconds for recovery. These tests do not include platform handover detection or application retry schedules.

The zero-second rows are cold reconnects on a 100 ms link with 5 ms jitter and 0.3% loss. A launches together. B spreads starts across 250 ms. The common clock starts before creating configurations, so the intentional offset is counted. The Phase 1 storm clock started per client after the barrier. Compare A to B directly. Phase 1 outage trials had three repetitions instead of four.

| Down s | Group | Accounts | Arm | Probes | OK | First try | Median ms | p95 ms | Max ms | Old OK |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 | REALITY | 5+20 | Phase 1 | 75 | 75 | 75 | 310.25 | 317.53 | 317.99 | 75/75 |
| 5 | REALITY | 5+20 | retain | 100 | 100 | 100 | 310.08 | 313.39 | 313.91 | 100/100 |
| 5 | REALITY | 5+20 | cold | 100 | 100 | 100 | 546.68 | 596.55 | 604.65 | — |
| 5 | Hysteria 2 | 5+20 | Phase 1 | 75 | 75 | 75 | 107.04 | 108.79 | 108.91 | 75/75 |
| 5 | Hysteria 2 | 5+20 | retain | 100 | 100 | 100 | 108.84 | 112.61 | 112.89 | 100/100 |
| 5 | Hysteria 2 | 5+20 | cold | 100 | 100 | 100 | 605.21 | 661.41 | 668.67 | — |
| 5 | Both | 5+20 | Phase 1 | 75 | 75 | 75 | 304.13 | 310.41 | 310.96 | 75/75 |
| 5 | Both | 5+20 | retain | 100 | 100 | 100 | 210.06 | 314.73 | 315.55 | 100/100 |
| 5 | Both | 5+20 | cold | 100 | 100 | 100 | 659.26 | 718.54 | 725.00 | — |
| 15 | REALITY | 5+20 | Phase 1 | 75 | 75 | 75 | 314.02 | 318.64 | 318.81 | 75/75 |
| 15 | REALITY | 5+20 | retain | 100 | 100 | 100 | 308.99 | 313.73 | 1356.16 | 100/100 |
| 15 | REALITY | 5+20 | cold | 100 | 100 | 100 | 547.47 | 601.30 | 603.67 | — |
| 15 | Hysteria 2 | 5+20 | Phase 1 | 75 | 75 | 75 | 106.06 | 109.38 | 109.62 | 75/75 |
| 15 | Hysteria 2 | 5+20 | retain | 100 | 100 | 100 | 109.08 | 112.36 | 113.25 | 100/100 |
| 15 | Hysteria 2 | 5+20 | cold | 100 | 100 | 100 | 572.25 | 635.97 | 665.46 | — |
| 15 | Both | 5+20 | Phase 1 | 75 | 75 | 75 | 304.56 | 311.69 | 312.36 | 75/75 |
| 15 | Both | 5+20 | retain | 100 | 100 | 100 | 210.43 | 316.97 | 318.65 | 100/100 |
| 15 | Both | 5+20 | cold | 100 | 100 | 100 | 672.45 | 724.61 | 727.28 | — |
| 60 | REALITY | 5+20 | Phase 1 | 75 | 75 | 75 | 310.70 | 315.88 | 316.16 | 75/75 |
| 60 | REALITY | 5+20 | retain | 100 | 100 | 100 | 315.36 | 324.47 | 1356.23 | 100/100 |
| 60 | REALITY | 5+20 | cold | 100 | 100 | 100 | 666.93 | 726.89 | 736.64 | — |
| 60 | Hysteria 2 | 5+20 | Phase 1 | 75 | 75 | 75 | 311.60 | 318.86 | 319.95 | 0/75 |
| 60 | Hysteria 2 | 5+20 | retain | 100 | 100 | 100 | 311.80 | 319.66 | 321.59 | 0/100 |
| 60 | Hysteria 2 | 5+20 | cold | 100 | 100 | 100 | 599.80 | 660.75 | 672.58 | — |
| 60 | Both | 5+20 | Phase 1 | 75 | 75 | 75 | 309.83 | 312.81 | 313.47 | 38/75 |
| 60 | Both | 5+20 | retain | 100 | 100 | 100 | 309.73 | 313.46 | 314.05 | 50/100 |
| 60 | Both | 5+20 | cold | 100 | 100 | 100 | 549.35 | 601.32 | 607.51 | — |
| 0 | REALITY | 1 | Phase 1 | 4 | 4 | 4 | 358.77 | 363.44 | 363.44 | — |
| 0 | REALITY | 2 | Phase 1 | 8 | 8 | 8 | 366.44 | 373.43 | 373.43 | — |
| 0 | REALITY | 5 | Phase 1 | 20 | 20 | 20 | 377.61 | 422.39 | 422.48 | — |
| 0 | REALITY | 10 | Phase 1 | 40 | 40 | 40 | 429.92 | 435.57 | 552.27 | — |
| 0 | REALITY | 20 | Phase 1 | 80 | 80 | 80 | 535.19 | 609.78 | 909.60 | — |
| 0 | REALITY | 1 | simultaneous | 4 | 4 | 4 | 366.21 | 373.28 | 373.28 | — |
| 0 | REALITY | 2 | simultaneous | 8 | 8 | 8 | 369.60 | 372.46 | 372.46 | — |
| 0 | REALITY | 5 | simultaneous | 20 | 20 | 20 | 426.51 | 432.72 | 432.81 | — |
| 0 | REALITY | 10 | simultaneous | 40 | 40 | 40 | 537.42 | 546.05 | 611.41 | — |
| 0 | REALITY | 20 | simultaneous | 80 | 80 | 80 | 695.63 | 725.43 | 979.65 | — |
| 0 | REALITY | 1 | spread | 4 | 4 | 4 | 365.69 | 368.77 | 368.77 | — |
| 0 | REALITY | 2 | spread | 8 | 8 | 8 | 488.94 | 622.04 | 622.04 | — |
| 0 | REALITY | 5 | spread | 20 | 20 | 20 | 485.76 | 614.54 | 616.08 | — |
| 0 | REALITY | 10 | spread | 40 | 40 | 40 | 488.92 | 614.50 | 617.52 | — |
| 0 | REALITY | 20 | spread | 80 | 80 | 80 | 663.58 | 753.53 | 893.44 | — |
| 0 | Hysteria 2 | 1 | Phase 1 | 4 | 4 | 4 | 366.90 | 376.81 | 376.81 | — |
| 0 | Hysteria 2 | 2 | Phase 1 | 8 | 8 | 8 | 372.96 | 567.00 | 567.00 | — |
| 0 | Hysteria 2 | 5 | Phase 1 | 20 | 20 | 20 | 428.64 | 436.21 | 548.49 | — |
| 0 | Hysteria 2 | 10 | Phase 1 | 40 | 40 | 40 | 485.78 | 495.29 | 496.54 | — |
| 0 | Hysteria 2 | 20 | Phase 1 | 80 | 80 | 80 | 606.79 | 660.04 | 916.84 | — |
| 0 | Hysteria 2 | 1 | simultaneous | 4 | 4 | 4 | 367.12 | 373.13 | 373.13 | — |
| 0 | Hysteria 2 | 2 | simultaneous | 8 | 8 | 8 | 370.52 | 377.74 | 377.74 | — |
| 0 | Hysteria 2 | 5 | simultaneous | 20 | 20 | 20 | 430.12 | 433.67 | 433.77 | — |
| 0 | Hysteria 2 | 10 | simultaneous | 40 | 40 | 40 | 485.87 | 493.69 | 629.06 | — |
| 0 | Hysteria 2 | 20 | simultaneous | 80 | 80 | 80 | 619.40 | 662.90 | 679.98 | — |
| 0 | Hysteria 2 | 1 | spread | 4 | 4 | 4 | 376.42 | 378.12 | 378.12 | — |
| 0 | Hysteria 2 | 2 | spread | 8 | 8 | 8 | 504.11 | 624.11 | 624.11 | — |
| 0 | Hysteria 2 | 5 | spread | 20 | 20 | 20 | 491.56 | 625.01 | 754.34 | — |
| 0 | Hysteria 2 | 10 | spread | 40 | 40 | 40 | 510.16 | 624.90 | 1007.79 | — |
| 0 | Hysteria 2 | 20 | spread | 80 | 80 | 80 | 571.39 | 786.14 | 827.62 | — |
| 0 | Both | 2 | Phase 1 | 8 | 8 | 8 | 362.59 | 375.37 | 375.37 | — |
| 0 | Both | 5 | Phase 1 | 20 | 20 | 20 | 417.32 | 429.11 | 434.95 | — |
| 0 | Both | 10 | Phase 1 | 40 | 40 | 40 | 468.19 | 491.71 | 491.97 | — |
| 0 | Both | 20 | Phase 1 | 80 | 80 | 80 | 556.55 | 600.62 | 604.87 | — |
| 0 | Both | 2 | simultaneous | 8 | 8 | 8 | 372.62 | 377.63 | 377.63 | — |
| 0 | Both | 5 | simultaneous | 20 | 20 | 20 | 433.10 | 438.96 | 439.14 | — |
| 0 | Both | 10 | simultaneous | 40 | 40 | 40 | 543.42 | 734.74 | 969.41 | — |
| 0 | Both | 20 | simultaneous | 80 | 80 | 80 | 707.71 | 843.70 | 1037.13 | — |
| 0 | Both | 2 | spread | 8 | 8 | 8 | 493.40 | 626.82 | 626.82 | — |
| 0 | Both | 5 | spread | 20 | 20 | 20 | 491.61 | 619.57 | 624.71 | — |
| 0 | Both | 10 | spread | 40 | 40 | 40 | 498.81 | 624.60 | 629.95 | — |
| 0 | Both | 20 | spread | 80 | 80 | 80 | 670.15 | 765.20 | 786.52 | — |


| Phase 2 arm | Probes | OK | First try | Median ms | p95 ms | Max ms |
|---|---:|---:|---:|---:|---:|---:|
| retain | 900 | 900 | 900 | 308.24 | 318.29 | 1356.23 |
| cold | 900 | 900 | 900 | 593.02 | 719.06 | 736.64 |
| simultaneous | 452 | 452 | 452 | 565.86 | 725.70 | 1037.13 |
| spread | 452 | 452 | 452 | 558.49 | 759.17 | 1007.79 |

## Liveness and recovery cost

The CI containers have the release restart policy and run with no physical network. Ten application clients use the pinned Linux core. Each service has two independent authenticated monitor clients and a third confirming identity. Both A and B run the same checks. B can restart one service after three consecutive paired failures, success of the other service, failed confirmation and an unchanged process identity. A records the decision only. The monitor cannot read the fault label. We checked the old application streams after recovery. Restarting a server invalidates them.

Hang suspends one process for up to 12 s. Brief suspends it for 0.9 s. WAN blocks the ten user paths for 12 s while local health probes remain reachable. Witness blocks only the first two observers for one service. Global blocks all paths including both services for 12 s. Crash kills one process and lets Docker recover it. Each row contains four repeats, five target and five other users per repeat. All times start at injection. Fresh streams on the original process are measured to 30 and 60 seconds. For hang and crash a separate fresh process using the same account starts deliberately at 5.5 seconds and also has until 60 seconds from injection. PID changes include automatic Docker recovery. Monitor completions are timed through the restart command. Docker restart counters can reset on manual restart.

| Target | Fault | Mode | Monitor restarts | PID changes | Other PID changes | Docker count Δ | Act done ms | OK 30s /20 | OK 60s /20 | p50 ms | p95 ms | Old /20 | Other fresh /20 | New /4 | New p50 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| REALITY | hang | observe | 0 | 0 | 0 | 0 | — | 20 | 20 | 12189.44 | 12199.37 | 20 | 20 | 4 | 12192.38 |
| REALITY | hang | act | 4 | 4 | 0 | 0 | 4695.38 | 20 | 20 | 5212.40 | 5219.94 | 0 | 20 | 4 | 5855.77 |
| REALITY | wan | observe | 0 | 0 | 0 | 0 | — | 20 | 20 | 12578.49 | 12596.52 | 20 | 20 | — | — |
| REALITY | wan | act | 0 | 0 | 0 | 0 | — | 20 | 20 | 12568.52 | 12582.68 | 20 | 20 | — | — |
| REALITY | brief | observe | 0 | 0 | 0 | 0 | — | 20 | 20 | 1081.62 | 1087.12 | 20 | 20 | — | — |
| REALITY | brief | act | 0 | 0 | 0 | 0 | — | 20 | 20 | 1083.36 | 1089.88 | 20 | 20 | — | — |
| REALITY | witness | observe | 0 | 0 | 0 | 0 | — | 20 | 20 | 305.77 | 308.84 | 20 | 20 | — | — |
| REALITY | witness | act | 0 | 0 | 0 | 0 | — | 20 | 20 | 306.18 | 307.96 | 20 | 20 | — | — |
| REALITY | global | observe | 0 | 0 | 0 | 0 | — | 20 | 20 | 12583.97 | 12597.99 | 20 | 20 | — | — |
| REALITY | global | act | 0 | 0 | 0 | 0 | — | 20 | 20 | 12584.78 | 12587.10 | 20 | 20 | — | — |
| REALITY | crash | observe | 0 | 4 | 0 | 4 | — | 20 | 20 | 657.38 | 660.16 | 0 | 20 | 4 | 5855.78 |
| REALITY | crash | act | 0 | 4 | 0 | 4 | — | 20 | 20 | 657.52 | 661.46 | 0 | 20 | 4 | 5855.83 |
| Hysteria 2 | hang | observe | 0 | 0 | 0 | 0 | — | 20 | 20 | 12371.79 | 12374.88 | 20 | 20 | 4 | 12281.34 |
| Hysteria 2 | hang | act | 4 | 4 | 0 | 0 | 4694.09 | 0 | 20 | 30557.57 | 30560.10 | 0 | 20 | 4 | 5857.15 |
| Hysteria 2 | wan | observe | 0 | 0 | 0 | 0 | — | 20 | 20 | 12366.47 | 12372.46 | 20 | 20 | — | — |
| Hysteria 2 | wan | act | 0 | 0 | 0 | 0 | — | 20 | 20 | 12369.25 | 12373.72 | 20 | 20 | — | — |
| Hysteria 2 | brief | observe | 0 | 0 | 0 | 0 | — | 20 | 20 | 978.42 | 983.15 | 20 | 20 | — | — |
| Hysteria 2 | brief | act | 0 | 0 | 0 | 0 | — | 20 | 20 | 977.64 | 983.49 | 20 | 20 | — | — |
| Hysteria 2 | witness | observe | 0 | 0 | 0 | 0 | — | 20 | 20 | 103.68 | 104.37 | 20 | 20 | — | — |
| Hysteria 2 | witness | act | 0 | 0 | 0 | 0 | — | 20 | 20 | 103.14 | 104.57 | 20 | 20 | — | — |
| Hysteria 2 | global | observe | 0 | 0 | 0 | 0 | — | 20 | 20 | 12368.58 | 12370.24 | 20 | 20 | — | — |
| Hysteria 2 | global | act | 0 | 0 | 0 | 0 | — | 20 | 20 | 12370.68 | 12373.13 | 20 | 20 | — | — |
| Hysteria 2 | crash | observe | 0 | 4 | 0 | 4 | — | 20 | 20 | 606.42 | 862.24 | 0 | 20 | 4 | 5856.90 |
| Hysteria 2 | crash | act | 0 | 4 | 0 | 4 | — | 20 | 20 | 579.74 | 608.32 | 0 | 20 | 4 | 5856.77 |

### Post-fault diagnostic result

In the [first health run](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51912063072) three of four Hysteria shards stopped at the post-crash health assertion. A confirming monitor that was already running could not complete its immediate check plus 10-second retry. This is a failed outcome. The full repeated run below records the same pass/fail criterion, checks both services concurrently and continues observing failures for up to 60 seconds from the start of the post-check. The stopwatch here starts after application recovery probes and the old-stream checks. It is separate from time since injection. A completed data-collection job does not turn a failed 10-second check into a pass.

| Target | Fault | Mode | Immediate /4 | Failed 10s /4 | Missing 60s | Median delayed ms |
|---|---:|---:|---:|---:|---:|---:|
| REALITY | hang | observe | 4 | 0 | 0 | — |
| REALITY | hang | act | 4 | 0 | 0 | — |
| REALITY | wan | observe | 4 | 0 | 0 | — |
| REALITY | wan | act | 4 | 0 | 0 | — |
| REALITY | brief | observe | 4 | 0 | 0 | — |
| REALITY | brief | act | 4 | 0 | 0 | — |
| REALITY | witness | observe | 4 | 0 | 0 | — |
| REALITY | witness | act | 4 | 0 | 0 | — |
| REALITY | global | observe | 4 | 0 | 0 | — |
| REALITY | global | act | 4 | 0 | 0 | — |
| REALITY | crash | observe | 4 | 0 | 0 | — |
| REALITY | crash | act | 4 | 0 | 0 | — |
| Hysteria 2 | hang | observe | 4 | 0 | 0 | — |
| Hysteria 2 | hang | act | 0 | 0 | 0 | — |
| Hysteria 2 | wan | observe | 4 | 0 | 0 | — |
| Hysteria 2 | wan | act | 4 | 0 | 0 | — |
| Hysteria 2 | brief | observe | 4 | 0 | 0 | — |
| Hysteria 2 | brief | act | 4 | 0 | 0 | — |
| Hysteria 2 | witness | observe | 4 | 0 | 0 | — |
| Hysteria 2 | witness | act | 4 | 0 | 0 | — |
| Hysteria 2 | global | observe | 4 | 0 | 0 | — |
| Hysteria 2 | global | act | 4 | 0 | 0 | — |
| Hysteria 2 | crash | observe | 1 | 3 | 0 | 30527.89 |
| Hysteria 2 | crash | act | 3 | 1 | 0 | 27287.89 |

## Negative control for shared monitor failures

A selective filter blocks the two primary monitors and the independent confirming identity for ONE service. It leaves all ten user paths and the other service untouched. Both arms use the same probes. Each user checks a fresh stream at injection and an existing stream after the blocked period. A restart here is a false positive by construction. The initial stream check is a point sample.

| Service | Mode | Fresh within 2s /20 | False restarts /4 | PID changes | Old OK /20 | Other PID changes |
|---|---:|---:|---:|---:|---:|---:|
| REALITY | observe | 20 | 0 | 0 | 20 | 0 |
| REALITY | act | 20 | 4 | 4 | 0 | 0 |
| Hysteria 2 | observe | 20 | 0 | 0 | 20 | 0 |
| Hysteria 2 | act | 20 | 4 | 4 | 0 | 0 |

## Steady sessions and monitoring cost

Two independent runners each kept ten application clients connected for an hour. Twelve five-minute blocks alternate health checks in ABBA and BAAB order. Both arms keep four additional monitor processes available. B sends four authenticated echoes every ten seconds. Each application sends a 16 KiB payload every five seconds and starts a fresh stream every minute. Only server processes contribute to CPU and memory metrics. The application path uses Linux sing-box. Phase 1 used standalone clients.
- Runner 0 measured 3600.0 s, 0 additional stream opens and peak memory 17.87 MiB.
- Runner 1 measured 3600.0 s, 0 additional stream opens and peak memory 17.79 MiB.

| Runner | Health | App echoes | Misses | Fresh | Misses | Checks | Failed | CPU % | MiB | Median block p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | off | 3600 | 0 | 300 | 0 | 0 | 0 | 0.158 | 16.32 | 310.27 |
| 0 | on | 3600 | 0 | 300 | 0 | 720 | 0 | 0.184 | 17.00 | 310.49 |
| 1 | off | 3600 | 0 | 300 | 0 | 0 | 0 | 0.137 | 16.00 | 310.45 |
| 1 | on | 3600 | 0 | 300 | 0 | 720 | 0 | 0.166 | 17.04 | 310.45 |

## Evidence

- [receiver · 4 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51917104528) · [source 52af885bd](https://github.com/kittawat-thongpud/personal-vpn-server/tree/52af885bd2cb03177b272d2d1a6725370b0abb1d)
- [blind · 8 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51912583043) · [source 60da86ca0](https://github.com/kittawat-thongpud/personal-vpn-server/tree/60da86ca01281d767c3ef3308b164d7f82d31933)
- [interaction · 4 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51912458347) · [source aee0523b0](https://github.com/kittawat-thongpud/personal-vpn-server/tree/aee0523b09671a1c56d6d0adb0c283d600fbbf79)
- [queues · 12 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51912252945) · [source 9dab18e5c](https://github.com/kittawat-thongpud/personal-vpn-server/tree/9dab18e5c133688f6750f33cf65d7a807288c4d0)
- [health · 8 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51915545288) · [source a2eda6aab](https://github.com/kittawat-thongpud/personal-vpn-server/tree/a2eda6aabc1d2583dd99b351be9f01f45302bafa)
- [matrix · 80 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51910981347) · [source 88570bab5](https://github.com/kittawat-thongpud/personal-vpn-server/tree/88570bab5223ba768abbd72c8f8498494be8b40b)
- [quic · 4 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51910981385) · [source 88570bab5](https://github.com/kittawat-thongpud/personal-vpn-server/tree/88570bab5223ba768abbd72c8f8498494be8b40b)
- [recovery · 12 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51911266315) · [source 6feb236b8](https://github.com/kittawat-thongpud/personal-vpn-server/tree/6feb236b8bcccef4bd7e9953fa35a8cff48c2f1a)
- [steady · 2 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51911699829) · [source 59616551a](https://github.com/kittawat-thongpud/personal-vpn-server/tree/59616551afba6e7271d60c85c6e97e2d603fc6fa)

### Calibration and exclusions

- [The original matrix job](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51910981347/job/160495983545) for cc-1-0-3-1 received HTTP 403 while downloading a pinned dependency. It failed before measuring any data. [Only that job](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51910981347/job/160534500487) was executed again on the same commit. The other 79 measurements are from attempt 1.
- [Transport pilot](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51910846536) verified the two TCP algorithms and all four QUIC configurations.
- The first two scheduler pilots encountered [an interface name collision](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51911149782) and [non-JSON class statistics](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51911316837). The [corrected pilot](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51911593545) verified active queue counters and bandwidth borrowing.
- [The monitor pilot](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51911469078) exposed a separate four-second SOCKS setup timeout. The primary monitor constrains the entire check and observes recovery at 30 and 60 seconds. The steady experiment uses the original helper without injected outages. All calibration runs are excluded from the aggregates.

### Offline replay

The script validates revisions, complete factor coverage, bytes, trial pairing, witness failures and outage controls. To regenerate all tables and CSVs from the archived CI data with Python 3.12, run in the repository root.

```bash
python tests/phase2_report.py docs/benchmarks/phase2-103 .cache/phase2-replay
```

### Metrics archives

Each compressed JSON file is keyed by the original artifact name. Hashes refer to the committed files. Compression libraries can produce different binary streams for identical JSON.

- [matrix.json.gz](matrix.json.gz) · SHA-256 `2fd8680f60fa2772d29b3e14880981b146ef891999a8ddd433e55a619bc84a44`
- [quic.json.gz](quic.json.gz) · SHA-256 `c9c3f145e5f3bbd0ba2002a5136389b136e977810f1389d47d066ce5f7a10cc3`
- [queues.json.gz](queues.json.gz) · SHA-256 `9e3656a1da43051deb1e7c5abae13a33bc2e42d8dc56a5d81df0ef2fd0b1d3a8`
- [interaction.json.gz](interaction.json.gz) · SHA-256 `b5e2b4a702518249669fb404fe15978daad92dccde33cf3c6245063471b8ace7`
- [receiver.json.gz](receiver.json.gz) · SHA-256 `f06f8bb3edd42a83260289fdb5cf5a47367d39d97e4f1662d8e54778cdfbfc91`
- [recovery.json.gz](recovery.json.gz) · SHA-256 `45a68ba3bca1f600fdd72d8864d124da35c7371065fe824d21bf926bfe3a99ab`
- [health.json.gz](health.json.gz) · SHA-256 `6f1426aaf04ce70de091aab19dd9cf787daf56f33f85b8995d8647f34c082ba2`
- [blind.json.gz](blind.json.gz) · SHA-256 `164df400199c4a4e5af4da9cd1265f87904980526c4f3dbcd525cb8b8cb6c987`
- [steady.json.gz](steady.json.gz) · SHA-256 `0b1dcb5c2193ca97d07fe9d25a4e9858f654caccd305ba2f19c9c91cbff9a68b`
- [interaction.csv](interaction.csv) · SHA-256 `b11f8ec33ad5f572a9379e1c16290fbdd2fef3019cb0f8be1d55b161b0517399`
- [matrix.csv](matrix.csv) · SHA-256 `7f5b3ca1fccd42657860f476e4529554afd0838dee4c79ad47add25fd6ec61a3`
- [queues.csv](queues.csv) · SHA-256 `b0cdbf68dc6bf2d2450c2c4069543f7fe80f38367b34bcc462cc26d18eaa37c8`
- [recovery.csv](recovery.csv) · SHA-256 `2b5748fe576fafc60d590f08308b720d786b119fa7afb2a93788990eab9586f8`
