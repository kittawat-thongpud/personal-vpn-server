# Server benchmark · Phase 1

Measured on GitHub-hosted Ubuntu, 26 December 2026. **No deployment or live VPS traffic.**

Both server processes share one logical CPU with a combined 1 GiB memory ceiling. The clients and echo services use the remaining CPUs. Tests use generated, distinct device credentials, production egress rules and pinned Xray v26.10.31 and Hysteria v2.13.0. All measured traffic remains within loopback in a fresh network namespace. Scheduled server memory excludes the host and clients. The observed CPU models and run SHA are included in the archived data.

The runs use the server sources from [Peregrine](https://github.com/kittawat-thongpud/personal-vpn-server/tree/f0d791594bbeec638e3a48acc7cf62f4daea7551). Each workflow checked out its own benchmark revision. A completed job means observations are available, including timeouts. It is not a performance acceptance test.

## Connection and recovery · Peregrine sing-box on Linux

A successful connection must return the exact challenge through the tunnel. The Windows and Android UI, DNS, network detection, system routes and retry timers are outside the measured path.

### Simultaneous reconnect

Four rounds per cell. Clients were authenticated first, terminated, then started from a barrier with the same credentials. The path had 100 ms nominal RTT, 5 ms variation per direction, 0.3% configured loss and 100 Mbps. Times include client process launch and authenticated TCP echo.

| Protocol | Accounts | Attempts | First OK | By 30s | Median ms | p95 ms | Max ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| REALITY | 1 | 4 | 4 | 4 | 358.77 | 363.44 | 363.44 |
| REALITY | 2 | 8 | 8 | 8 | 366.44 | 373.43 | 373.43 |
| REALITY | 5 | 20 | 20 | 20 | 377.61 | 422.39 | 422.48 |
| REALITY | 10 | 40 | 40 | 40 | 429.92 | 435.57 | 552.27 |
| REALITY | 20 | 80 | 80 | 80 | 535.19 | 609.78 | 909.60 |
| Hysteria 2 | 1 | 4 | 4 | 4 | 366.90 | 376.81 | 376.81 |
| Hysteria 2 | 2 | 8 | 8 | 8 | 372.96 | 567.00 | 567.00 |
| Hysteria 2 | 5 | 20 | 20 | 20 | 428.64 | 436.21 | 548.49 |
| Hysteria 2 | 10 | 40 | 40 | 40 | 485.78 | 495.29 | 496.54 |
| Hysteria 2 | 20 | 80 | 80 | 80 | 606.79 | 660.04 | 916.84 |
| Both | 2 | 8 | 8 | 8 | 362.59 | 375.37 | 375.37 |
| Both | 5 | 20 | 20 | 20 | 417.32 | 429.11 | 434.95 |
| Both | 10 | 40 | 40 | 40 | 468.19 | 491.71 | 491.97 |
| Both | 20 | 80 | 80 | 80 | 556.55 | 600.62 | 604.87 |

### Bidirectional outages

For each duration, run three tests with five clients and three with twenty clients. Both directions drop all transport packets. A challenge on every proxy must fail during the outage. After restore, measure a fresh stream on the original client, plus a probe on the pre-outage TCP stream. Time starts at path restoration. The old stream has 15 s to echo, fresh streams retry for up to 30 s. No client restart is used.

| Outage s | Protocol | Probes | Old survived | Fresh OK | Fresh p50 ms | Fresh p95 ms | Max ms | Max attempts |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 | REALITY | 75 | 75 | 75 | 310.25 | 317.53 | 317.99 | 1 |
| 5 | Hysteria 2 | 75 | 75 | 75 | 107.04 | 108.79 | 108.91 | 1 |
| 5 | Both | 75 | 75 | 75 | 304.13 | 310.41 | 310.96 | 1 |
| 15 | REALITY | 75 | 75 | 75 | 314.02 | 318.64 | 318.81 | 1 |
| 15 | Hysteria 2 | 75 | 75 | 75 | 106.06 | 109.38 | 109.62 | 1 |
| 15 | Both | 75 | 75 | 75 | 304.56 | 311.69 | 312.36 | 1 |
| 60 | REALITY | 75 | 75 | 75 | 310.70 | 315.88 | 316.16 | 1 |
| 60 | Hysteria 2 | 75 | 0 | 75 | 311.60 | 318.86 | 319.95 | 1 |
| 60 | Both | 75 | 38 | 75 | 309.83 | 312.81 | 313.47 | 1 |

## Connection and recovery · standalone Xray and Hysteria clients

A successful connection must return the exact challenge through the tunnel. The Windows and Android UI, DNS, network detection, system routes and retry timers are outside the measured path.

### Simultaneous reconnect

Four rounds per cell. Clients were authenticated first, terminated, then started from a barrier with the same credentials. The path had 100 ms nominal RTT, 5 ms variation per direction, 0.3% configured loss and 100 Mbps. Times include client process launch and authenticated TCP echo.

| Protocol | Accounts | Attempts | First OK | By 30s | Median ms | p95 ms | Max ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| REALITY | 1 | 4 | 4 | 4 | 367.75 | 370.52 | 370.52 |
| REALITY | 2 | 8 | 8 | 8 | 369.44 | 374.08 | 374.08 |
| REALITY | 5 | 20 | 20 | 20 | 367.81 | 375.64 | 381.38 |
| REALITY | 10 | 40 | 40 | 40 | 382.65 | 423.77 | 517.83 |
| REALITY | 20 | 80 | 80 | 80 | 439.28 | 473.98 | 937.41 |
| Hysteria 2 | 1 | 4 | 4 | 4 | 447.86 | 451.70 | 451.70 |
| Hysteria 2 | 2 | 8 | 8 | 8 | 454.56 | 463.29 | 463.29 |
| Hysteria 2 | 5 | 20 | 20 | 20 | 462.05 | 468.98 | 643.11 |
| Hysteria 2 | 10 | 40 | 40 | 40 | 466.89 | 474.00 | 474.11 |
| Hysteria 2 | 20 | 80 | 80 | 80 | 476.25 | 482.28 | 714.25 |
| Both | 2 | 8 | 8 | 8 | 407.29 | 456.20 | 456.20 |
| Both | 5 | 20 | 20 | 20 | 412.72 | 464.01 | 464.45 |
| Both | 10 | 40 | 40 | 40 | 416.57 | 472.44 | 477.18 |
| Both | 20 | 80 | 80 | 80 | 450.78 | 504.57 | 682.55 |

### Bidirectional outages

For each duration, run three tests with five clients and three with twenty clients. Both directions drop all transport packets. A challenge on every proxy must fail during the outage. After restore, measure a fresh stream on the original client, plus a probe on the pre-outage TCP stream. Time starts at path restoration. The old stream has 15 s to echo, fresh streams retry for up to 30 s. No client restart is used.

| Outage s | Protocol | Probes | Old survived | Fresh OK | Fresh p50 ms | Fresh p95 ms | Max ms | Max attempts |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 | REALITY | 75 | 75 | 75 | 312.38 | 318.61 | 319.14 | 1 |
| 5 | Hysteria 2 | 75 | 75 | 75 | 206.62 | 209.11 | 209.34 | 1 |
| 5 | Both | 75 | 75 | 75 | 304.96 | 312.81 | 313.68 | 1 |
| 15 | REALITY | 75 | 75 | 75 | 308.78 | 313.26 | 313.67 | 1 |
| 15 | Hysteria 2 | 75 | 75 | 75 | 208.36 | 210.78 | 210.94 | 1 |
| 15 | Both | 75 | 75 | 75 | 305.34 | 315.24 | 316.60 | 1 |
| 60 | REALITY | 75 | 75 | 75 | 307.74 | 310.99 | 311.21 | 1 |
| 60 | Hysteria 2 | 75 | 0 | 75 | 413.39 | 427.28 | 427.95 | 1 |
| 60 | Both | 75 | 38 | 75 | 315.61 | 414.02 | 415.68 | 1 |

## Docker recovery · standalone clients

The containers used the project images and restart policy, pinned together on one CPU with a 512 MiB cap each. They shared an isolated loopback namespace. Five clients per protocol were already authenticated. Kill tests terminated the actual process and allowed Docker to recover. Pause tests simulated an unresponsive process for 12 seconds, then the harness explicitly unpaused it. The pause result includes that intervention. Other-service probes are point samples, not a continuous uptime guarantee.

| Target | Fault | Restarts | Old OK /5 | Fresh OK /5 | p50 ms | Max ms | Other fresh OK /5 | Other max ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| REALITY | kill | 1 | 0 | 5 | 706.49 | 709.25 | 5 | 207.10 |
| Hysteria 2 | kill | 1 | 0 | 0 | — | — | 5 | 312.13 |
| Hysteria 2 | kill | 1 | 0 | 0 | — | — | 5 | 309.79 |
| REALITY | kill | 1 | 0 | 5 | 707.82 | 709.00 | 5 | 207.00 |
| REALITY | kill | 1 | 0 | 5 | 708.60 | 709.57 | 5 | 207.77 |
| Hysteria 2 | kill | 1 | 0 | 0 | — | — | 5 | 312.26 |
| REALITY | pause_12s | 0 | 5 | 5 | 12607.60 | 12607.80 | 5 | 239.52 |
| Hysteria 2 | pause_12s | 0 | 5 | 5 | 12224.09 | 12224.47 | 5 | 338.86 |

## Paired transport controls

### After a Hysteria server crash

Kill only the server process and verify Docker performs one restart. Reuse five native Hysteria clients and five Linux sing-box clients. Two seconds after the kill, start fresh clients with the same credentials. Report time from process death to first successful payload on a new stream, including the two-second deliberate delay for fresh clients. The observation limit is 120 s. Each cell spans three rounds.

| Client | Process | Attempts | By 30s | By 120s | Median ms | Max ms | Exited |
|---|---:|---:|---:|---:|---:|---:|---:|
| native | old | 15 | 0 | 15 | 30628.19 | 30638.23 | 0 |
| native | new | 15 | 15 | 15 | 2460.95 | 2467.55 | — |
| singbox | old | 15 | 15 | 15 | 608.75 | 610.33 | 0 |
| singbox | new | 15 | 15 | 15 | 2414.98 | 2422.25 | — |

### Competing protocols on the same 50 Mbps link

Four matched repetitions per cell with 100 ms RTT, 0.3% configured loss, 30-second windows and alternating probe owner. Both clients in each run use the same engine family. Per-account numbers are medians of each protocol’s mean rate per account across four runs. The bottleneck is shared by design. Independent access links may differ.

The sing-box controls use the pinned revision and repository patch with Android-compatible outbound fields. SOCKS drives the Linux core. These controls omit Wintun, Android VpnService, app policies and client recovery logic.

| Users | Jitter ms | Engine | REALITY Mbps | Hy2 Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Missed % | Downloads |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 0 | native | 5.18 | 40.65 | 0.625 | 175.4 | 25.7 | 0.33 | 8/8 |
| 2 | 0 | singbox | 3.01 | 42.77 | 0.570 | 167.4 | 21.7 | 0.23 | 8/8 |
| 2 | 20 | native | 3.03 | 41.56 | 0.574 | 281.1 | 31.7 | 0.23 | 8/8 |
| 2 | 20 | singbox | 2.64 | 42.04 | 0.563 | 279.3 | 31.5 | 0.30 | 8/8 |
| 10 | 0 | native | 2.70 | 6.66 | 0.817 | 274.7 | 18.1 | 0.43 | 40/40 |
| 10 | 0 | singbox | 2.76 | 6.65 | 0.832 | 345.6 | 37.7 | 0.17 | 40/40 |
| 10 | 20 | native | 2.58 | 6.75 | 0.771 | 333.1 | 39.9 | 0.20 | 40/40 |
| 10 | 20 | singbox | 2.41 | 6.93 | 0.760 | 412.1 | 40.0 | 0.30 | 40/40 |
| 20 | 0 | native | 2.17 | 2.55 | 0.965 | 472.3 | 40.0 | 0.17 | 80/80 |
| 20 | 0 | singbox | 2.07 | 2.65 | 0.954 | 442.9 | 40.0 | 0.20 | 80/80 |
| 20 | 20 | native | 2.03 | 2.67 | 0.955 | 515.1 | 40.0 | 0.20 | 80/80 |
| 20 | 20 | singbox | 1.91 | 2.78 | 0.918 | 917.8 | 40.0 | 0.27 | 80/80 |

## Queue sensitivity · Linux sing-box

Only the simulated WAN queue limit changed. This setting covers propagation and serialization as well as excess backlog. Its value cannot be transferred directly to a VPS interface. Four 30-second paired trials per cell at 100 ms nominal RTT, 0.3% configured loss and 50 Mbps. The first protocol and order of queue treatments were counterbalanced. All accounts download. One client also carries the interactive and UDP streams. The TCP tail pools completed samples. The final column counts pairs where 512 packets lowered the individual trial TCP p95 compared with 10,000.

| Users | Jitter ms | Queue packets | Mbps | Jain | Idle ms | TCP p95 ms | Incomplete | UDP Δ p95 ms | Missed % | CPU % | Lower p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 0 | 10000 | 45.80 | 0.657 | 100.5 | 193.3 | 0 | 25.7 | 0.20 | 7.3 | — |
| 2 | 0 | 512 | 45.66 | 0.620 | 100.6 | 179.6 | 0 | 26.4 | 0.40 | 7.5 | 4/4 |
| 2 | 20 | 10000 | 44.91 | 0.569 | 101.2 | 270.8 | 0 | 24.0 | 0.20 | 4.9 | — |
| 2 | 20 | 512 | 44.89 | 0.562 | 91.7 | 273.4 | 0 | 30.0 | 0.47 | 4.9 | 2/4 |
| 20 | 0 | 10000 | 47.22 | 0.967 | 100.4 | 465.5 | 0 | 40.0 | 0.37 | 7.3 | — |
| 20 | 0 | 512 | 46.43 | 0.648 | 100.4 | 391.2 | 0 | 54.7 | 4.53 | 10.6 | 2/4 |
| 20 | 20 | 10000 | 47.06 | 0.933 | 105.1 | 620.6 | 0 | 40.0 | 0.33 | 6.4 | — |
| 20 | 20 | 512 | 46.24 | 0.590 | 104.7 | 594.8 | 0 | 81.3 | 9.07 | 8.5 | 4/4 |

## Shared and independent access · Linux sing-box

Four 30-second repetitions per cell. All accounts use the same server pair and each account has its own [outbound bind address](https://github.com/SagerNet/sing-box/blob/c005f35300ce76427dc285481ec5695f5b179cd2/option/outbound.go). Only the transport ports are shaped on the shared link. Independent links use one upstream and one downstream queue per client IP, with traffic verified on every queue. The queues share a loopback interface, Linux scheduler and runner. Nominal RTT is 100 ms, delay variation 20 ms and configured loss 0.3% per direction. Each client downloads. The interactive probe alternates between transports. Windows and Android sessions are outside this control.

Shared limits the aggregate to 50 Mbps per direction. Equal total divides 50 Mbps into fixed individual caps. Per user gives each account a separate 50 Mbps cap. The last scenario also changes aggregate capacity. Per-account speeds use the median across runs of the protocol’s mean per-account throughput.

| Users | Path | Mbps | REALITY each | Hy2 each | Jain | TCP p95 ms | Incomplete | UDP Δ p95 ms | Missed % | CPU % | Downloads |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | Shared | 45.07 | 3.58 | 41.49 | 0.586 | 280.3 | 0 | 23.4 | 0.33 | 6.1 | 8/8 |
| 2 | Equal total | 26.51 | 3.83 | 22.53 | 0.664 | 212.9 | 0 | 28.8 | 0.57 | 5.2 | 8/8 |
| 2 | Per user | 48.13 | 3.34 | 44.69 | 0.574 | 226.1 | 0 | 28.7 | 0.20 | 6.4 | 8/8 |
| 20 | Shared | 47.08 | 1.83 | 2.88 | 0.907 | 648.4 | 0 | 40.0 | 0.27 | 7.3 | 80/80 |
| 20 | Equal total | 46.31 | 2.32 | 2.31 | 0.999 | 365.3 | 0 | 29.6 | 0.23 | 7.9 | 80/80 |
| 20 | Per user | 486.96 | 3.85 | 44.86 | 0.585 | 242.9 | 0 | 31.2 | 0.33 | 49.2 | 80/80 |

## Multi-user and jitter

All 2,400 combinations were measured. Each of two protocols crossed 5 account counts, 4 nominal RTTs, 5 loss probabilities, 3 jitter settings and 4 bandwidth caps. Each point is a separate 10-second window. Treat these as screening measurements. Use the 112 longer controls to compare protocols at a fixed operating point.

### Repeated controls at 100 ms RTT, 50 Mbps per direction and 0.3% configured loss

Each cell uses four 30-second trials. Both means alternating accounts across protocols with the first protocol reversed in half the trials. Every account downloads. The first available local client also carries one TCP interaction and a 25 fps, 1,000-byte UDP echo stream to approximate a call. No video codec or adaptive bitrate is involved.

#### Per-direction jitter setting 0 ms

| Protocol | Accounts | Total Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Frames missed % | CPU % | Downloads |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| REALITY | 1 | 5.93 | 1.000 | 101.0 | 26.6 | 0.00 | 0.5 | 4/4 |
| REALITY | 2 | 11.25 | 0.977 | 101.2 | 27.5 | 0.00 | 0.6 | 8/8 |
| REALITY | 5 | 22.01 | 0.981 | 106.4 | 39.8 | 0.00 | 0.8 | 20/20 |
| REALITY | 10 | 41.06 | 0.981 | 160.8 | 17.5 | 0.00 | 1.3 | 40/40 |
| REALITY | 20 | 47.12 | 0.944 | 333.3 | 40.0 | 0.00 | 1.5 | 80/80 |
| Hysteria 2 | 1 | 46.03 | 1.000 | 125.1 | 10.4 | 0.50 | 8.1 | 4/4 |
| Hysteria 2 | 2 | 45.95 | 1.000 | 231.1 | 9.5 | 0.67 | 8.0 | 8/8 |
| Hysteria 2 | 5 | 46.25 | 0.997 | 246.3 | 11.3 | 0.40 | 10.3 | 20/20 |
| Hysteria 2 | 10 | 46.54 | 0.973 | 282.6 | 16.7 | 0.50 | 10.4 | 40/40 |
| Hysteria 2 | 20 | 46.63 | 0.996 | 301.8 | 28.2 | 0.90 | 10.2 | 80/80 |
| Both | 2 | 45.72 | 0.589 | 168.2 | 19.4 | 0.33 | 7.2 | 8/8 |
| Both | 5 | 46.47 | 0.710 | 236.0 | 26.6 | 0.20 | 8.1 | 20/20 |
| Both | 10 | 46.94 | 0.818 | 324.3 | 30.7 | 0.40 | 7.9 | 40/40 |
| Both | 20 | 47.23 | 0.961 | 356.8 | 39.8 | 0.17 | 5.9 | 80/80 |


#### Per-direction jitter setting 20 ms

| Protocol | Accounts | Total Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Frames missed % | CPU % | Downloads |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| REALITY | 1 | 5.43 | 1.000 | 138.0 | 39.8 | 0.00 | 0.5 | 4/4 |
| REALITY | 2 | 9.19 | 0.997 | 138.9 | 37.8 | 0.00 | 0.5 | 8/8 |
| REALITY | 5 | 18.25 | 0.937 | 144.4 | 38.4 | 0.00 | 0.8 | 20/20 |
| REALITY | 10 | 34.22 | 0.958 | 189.4 | 25.2 | 0.00 | 1.2 | 40/40 |
| REALITY | 20 | 47.00 | 0.953 | 411.0 | 40.0 | 0.00 | 1.6 | 80/80 |
| Hysteria 2 | 1 | 43.79 | 1.000 | 237.4 | 19.4 | 0.70 | 5.0 | 4/4 |
| Hysteria 2 | 2 | 45.39 | 0.976 | 301.6 | 18.9 | 0.83 | 6.5 | 8/8 |
| Hysteria 2 | 5 | 45.96 | 0.886 | 343.9 | 30.7 | 0.87 | 7.2 | 20/20 |
| Hysteria 2 | 10 | 46.42 | 0.919 | 426.0 | 39.2 | 0.83 | 7.3 | 40/40 |
| Hysteria 2 | 20 | 46.50 | 0.990 | 387.7 | 40.0 | 0.83 | 7.9 | 80/80 |
| Both | 2 | 44.31 | 0.600 | 283.7 | 31.8 | 0.33 | 4.0 | 8/8 |
| Both | 5 | 45.80 | 0.576 | 304.4 | 34.6 | 0.27 | 6.1 | 20/20 |
| Both | 10 | 46.57 | 0.728 | 382.5 | 39.8 | 0.37 | 5.4 | 40/40 |
| Both | 20 | 47.11 | 0.935 | 558.3 | 40.0 | 0.27 | 5.2 | 80/80 |

### Full cross-product

Rates are total verified application payload. Each row groups different path conditions. Comparisons across rows are descriptive. Frame loss includes both directions and a one-second drain period. TCP p95 and p99 pool completed RTTs. Missing or interrupted echo streams are counted separately.

| Protocol | Initial echo OK | Downloads | TCP incomplete | No UDP Δ | Startup p95 ms | TCP p99 ms | CPU p95 % | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| REALITY | 9114/9120 | 9112/9120 | 9 | 0 | 1556.92 | 897.95 | 3.58 | 98.86 |
| Hysteria 2 | 9120/9120 | 9120/9120 | 2 | 0 | 1607.00 | 995.29 | 33.77 | 173.16 |

### Connection outcome versus subsequent traffic

The initial authenticated echo and download are separate TCP streams on the same client. We start a download on every available local listener even if the initial probe failed. This exposes both false reassurance and transient startup failures. A download counts as delivering data if any verified bytes arrived in the 10-second window. The CSV additionally flags interrupted transfers. A client can appear in several trials.

| Protocol | Both OK | Echo only | Bytes only | Neither | No bytes at ≥200 ms and ≥3% loss |
|---|---:|---:|---:|---:|---:|
| REALITY | 9106 | 8 | 6 | 0 | 8 |
| Hysteria 2 | 9120 | 0 | 0 | 0 | 0 |

### Results by one factor

Each group pools all remaining factors. TCP interaction samples are collected sequentially. Faster windows contribute more observations. The per-window CSV retains each condition and its sample count.

| Accounts | Transport | Cases | Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Frames missed % | CPU % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | REALITY | 240 | 2.17 | 1.000 | 366.2 | 63.2 | 0.58 | 0.5 |
| 1 | Hysteria 2 | 240 | 27.44 | 1.000 | 384.5 | 40.0 | 4.82 | 3.6 |
| 2 | REALITY | 240 | 4.27 | 0.967 | 379.7 | 52.5 | 0.89 | 0.5 |
| 2 | Hysteria 2 | 240 | 40.21 | 0.974 | 460.1 | 40.0 | 4.58 | 5.0 |
| 5 | REALITY | 240 | 8.66 | 0.910 | 418.4 | 53.3 | 1.60 | 0.7 |
| 5 | Hysteria 2 | 240 | 46.54 | 0.932 | 551.5 | 40.0 | 4.20 | 7.8 |
| 10 | REALITY | 240 | 11.85 | 0.886 | 511.7 | 51.4 | 1.72 | 0.9 |
| 10 | Hysteria 2 | 240 | 51.00 | 0.972 | 674.9 | 40.0 | 4.02 | 9.1 |
| 20 | REALITY | 240 | 22.56 | 0.875 | 671.3 | 66.1 | 4.53 | 1.3 |
| 20 | Hysteria 2 | 240 | 58.58 | 0.976 | 965.4 | 40.6 | 4.09 | 9.6 |


| RTT ms | Transport | Cases | Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Frames missed % | CPU % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 30 | REALITY | 300 | 9.66 | 0.973 | 306.9 | 42.2 | 0.75 | 0.8 |
| 30 | Hysteria 2 | 300 | 45.94 | 0.932 | 227.7 | 40.0 | 3.84 | 5.7 |
| 100 | REALITY | 300 | 9.06 | 0.933 | 439.4 | 57.8 | 1.06 | 0.6 |
| 100 | Hysteria 2 | 300 | 45.46 | 0.982 | 425.2 | 40.0 | 3.75 | 7.3 |
| 200 | REALITY | 300 | 7.87 | 0.907 | 613.7 | 70.2 | 2.11 | 0.6 |
| 200 | Hysteria 2 | 300 | 44.31 | 0.987 | 704.1 | 40.0 | 4.55 | 6.2 |
| 300 | REALITY | 300 | 6.90 | 0.883 | 854.2 | 81.4 | 3.54 | 0.7 |
| 300 | Hysteria 2 | 300 | 41.55 | 0.987 | 881.7 | 40.0 | 5.21 | 6.4 |


| Configured loss % | Transport | Cases | Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Frames missed % | CPU % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | REALITY | 240 | 44.82 | 0.926 | 646.1 | 40.0 | 2.26 | 1.3 |
| 0 | Hysteria 2 | 240 | 45.45 | 0.981 | 541.6 | 40.0 | 0.26 | 6.8 |
| 0.3 | REALITY | 240 | 13.37 | 0.911 | 391.9 | 40.0 | 1.29 | 0.9 |
| 0.3 | Hysteria 2 | 240 | 45.97 | 0.985 | 536.5 | 40.0 | 0.70 | 6.2 |
| 1 | REALITY | 240 | 8.58 | 0.940 | 376.5 | 40.1 | 0.94 | 0.7 |
| 1 | Hysteria 2 | 240 | 45.53 | 0.984 | 538.0 | 40.0 | 2.41 | 7.6 |
| 3 | REALITY | 240 | 4.82 | 0.944 | 390.6 | 147.0 | 0.49 | 0.6 |
| 3 | Hysteria 2 | 240 | 44.58 | 0.983 | 584.5 | 40.0 | 7.07 | 5.5 |
| 5 | REALITY | 240 | 3.17 | 0.958 | 448.3 | 163.4 | 4.34 | 0.5 |
| 5 | Hysteria 2 | 240 | 42.36 | 0.979 | 622.1 | 40.0 | 11.26 | 6.0 |


| Jitter ms | Transport | Cases | Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Frames missed % | CPU % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 | REALITY | 400 | 9.17 | 0.931 | 409.7 | 45.7 | 1.22 | 0.7 |
| 5 | Hysteria 2 | 400 | 46.92 | 0.990 | 512.6 | 32.9 | 4.57 | 8.1 |
| 20 | REALITY | 400 | 8.84 | 0.938 | 418.3 | 40.7 | 1.83 | 0.7 |
| 20 | Hysteria 2 | 400 | 45.83 | 0.982 | 553.3 | 40.0 | 4.31 | 6.8 |
| 50 | REALITY | 400 | 7.57 | 0.939 | 474.4 | 70.3 | 2.54 | 0.6 |
| 50 | Hysteria 2 | 400 | 36.33 | 0.888 | 622.0 | 45.8 | 4.13 | 4.7 |


| Rate Mbps | Transport | Cases | Mbps | Jain | TCP p95 ms | UDP Δ p95 ms | Frames missed % | CPU % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | REALITY | 300 | 7.85 | 0.958 | 736.6 | 66.9 | 4.71 | 0.6 |
| 10 | Hysteria 2 | 300 | 8.83 | 0.990 | 770.6 | 40.0 | 3.96 | 2.7 |
| 50 | REALITY | 300 | 11.63 | 0.934 | 411.7 | 53.0 | 1.14 | 0.7 |
| 50 | Hysteria 2 | 300 | 41.93 | 0.978 | 549.8 | 40.0 | 4.95 | 6.2 |
| 100 | REALITY | 300 | 11.33 | 0.918 | 396.3 | 61.2 | 1.01 | 0.8 |
| 100 | Hysteria 2 | 300 | 80.52 | 0.969 | 519.3 | 40.0 | 4.57 | 8.6 |
| 500 | REALITY | 300 | 11.89 | 0.917 | 371.5 | 48.4 | 0.59 | 0.8 |
| 500 | Hysteria 2 | 300 | 332.94 | 0.968 | 436.6 | 40.0 | 3.88 | 19.5 |

Median Jain fairness is computed per window from every requested account, including zero throughput. It is undefined when all transfers fail. A value of 1 means equal byte counts. Fairness alone cannot establish sufficient throughput. Jitter here is the median across trials of the 95th percentile of absolute successive UDP RTT changes, using adjacent sequence IDs only. It is a round-trip indicator. We did not measure one-way delay. The netem delay variation is applied per direction, can reorder packets and can reach the zero-delay floor at small nominal RTTs. Rate limits apply separately in each direction. The common queues are part of the simulated path.

## Data quality and repeat tests

The [initial matrix](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51846942942) stopped one shard at an unexpected UDP payload. The original check did not record its sender. In [diagnostic repetitions](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51849573056/job/160298983918), the receiver observed a 26-byte datagram from outside the current SOCKS relay tuple. The test expected a 1,010-byte packet. The behavior is consistent with reusing ephemeral ports on a shared loopback host. Its origin in the original run remains unknown.

The [first isolation test](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51850165289/job/160300858742) gave each window a unique UDP probe port and added a check for the sender. It also caught a different 36-byte datagram from the correct SOCKS relay with a different encapsulated address or port. This does not establish corruption in transit. To control for socket reuse at both ends, the final repeats also [partitioned ephemeral port ranges](https://docs.kernel.org/networking/ip-sysctl.html#ip-local-port-range-2-integers) across windows in a disposable network namespace. All source, header, sequence and payload checks remained active.

The integrity test repeats the adjacent 20-account and 2-account settings 40 times each. The paired transport and queue comparisons used their own earlier runs with complete payload checks and no source check. The independent links experiment also checked the sender and used unique probe ports.

The final integrity repetitions sent 20,000 frames and received 20,000 valid distinct replies. Missing frames are counted separately from invalid data.

## Long sessions

Ten accounts (five per transport) exchange verified 16 KiB echoes every five seconds and open fresh short streams every minute on a 100 ms path. Each segment uses a new hosted runner. GitHub limits a hosted job to [six hours including setup and upload](https://docs.github.com/en/actions/reference/limits). A single uninterrupted six-hour process lifetime was not measured.
- 350 min measured 21000.0 s. Median server memory over the first and last five minutes was 14.30 and 15.59 MiB. Combined file descriptors at minute one and end were 29 and 29.
- 15 min measured 900.0 s. Median server memory over the first and last five minutes was 14.08 and 15.16 MiB. Combined file descriptors at minute one and end were 29 and 29.

| Minutes | Transport | Echoes OK | Missed | Reopens | Fresh probes | Fresh misses | Pair CPU % | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 350 | REALITY | 21000 | 0 | 0 | 1750 | 0 | 0.11 | 16.30 |
| 350 | Hysteria2 | 21000 | 0 | 0 | 1750 | 0 | 0.11 | 16.30 |
| 15 | REALITY | 900 | 0 | 0 | 75 | 0 | 0.21 | 15.75 |
| 15 | Hysteria2 | 900 | 0 | 0 | 75 | 0 | 0.21 | 15.75 |

## Evidence

The matrix is the complete 52-job rerun with separate UDP probe ports and strict relay checks. No performance samples were filled from the superseded run. The final 80 focused integrity windows additionally separated all ephemeral ports.

- [links run 51850538931](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51850538931) · [revision e01eba60c](https://github.com/kittawat-thongpud/personal-vpn-server/tree/e01eba60c6613cbb359dd86b9435b6cc7c53a9e6)
- [udp run 51850731626](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51850731626) · [revision cef52f2b4](https://github.com/kittawat-thongpud/personal-vpn-server/tree/cef52f2b4cdbf385d851095826a2d36fc7b6deab)
- [queues run 51848926367](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51848926367) · [revision 1394422d7](https://github.com/kittawat-thongpud/personal-vpn-server/tree/1394422d7603c5f8bc21cd8f89a11720aa67122a)
- [path run 51848314624](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51848314624) · [revision 4fa17e515](https://github.com/kittawat-thongpud/personal-vpn-server/tree/4fa17e515590ccc8ace01869072e1906e1013d80)
- [controls run 51847758748](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51847758748) · [revision 47b917e7e](https://github.com/kittawat-thongpud/personal-vpn-server/tree/47b917e7eea21cd73718545d8c8b1bb145943ae8)
- [soak run 51846562875](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51846562875) · [revision fe0858de7](https://github.com/kittawat-thongpud/personal-vpn-server/tree/fe0858de7dda1996ec48908114d6ed7b4912f62f)
- [matrix run 51850385209](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51850385209) · [revision 2d917a1fa](https://github.com/kittawat-thongpud/personal-vpn-server/tree/2d917a1fa570c96e6f96ee1f235f2f0d5f228122)
- [recovery run 51847119412](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51847119412) · [revision 5c5ee6c7e](https://github.com/kittawat-thongpud/personal-vpn-server/tree/5c5ee6c7eca1c47c5d98f6400fbbaab9db094e4b)
- [crash run 51847119538](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51847119538) · [revision 5c5ee6c7e](https://github.com/kittawat-thongpud/personal-vpn-server/tree/5c5ee6c7eca1c47c5d98f6400fbbaab9db094e4b)

Aggregated measurements preserve artifact fields and are keyed by artifact name. Round-trip samples and queue counters are included in the network archives. Each UDP window stores summary statistics and frame counts. No credentials or raw packet payloads are recorded.

- [path.json.gz](path.json.gz) · SHA-256 `d7dcc8603cdb208c41a897b10fda33d4f1d84616126b7bcf12f490cf181b83cb`
- [recovery.json.gz](recovery.json.gz) · SHA-256 `8beed5b5f5f89ce854a9c1d40124d1494134007b094d5f0e54004d7704db62e8`
- [crash.json.gz](crash.json.gz) · SHA-256 `6ebc6375b79b3a4c9953d219dd77b7e5173294241e48b15f6f271d2641d44020`
- [controls.json.gz](controls.json.gz) · SHA-256 `aa8f84e6dfe00618afb157056b7e20a9a093bd4314405ac1be5822ca434b7bee`
- [queues.json.gz](queues.json.gz) · SHA-256 `fdee7a06db47d6a45815d058847c0025b353c9d3a96a9dd38cd1c94d54e0ae21`
- [links.json.gz](links.json.gz) · SHA-256 `6220b02ba92bf04c15722faf88fa26660f7df95bcfc0b22028390efd070287ec`
- [matrix.json.gz](matrix.json.gz) · SHA-256 `a989741ff4d45a7ecb69acc6bfca737c8761ece12f10788c68fdab62429b14df`
- [matrix.csv](matrix.csv) · SHA-256 `22576dfd63c0f2eb3f239a089000fcd653018c9e611d84baa653d8d31608e904`
- [udp.json.gz](udp.json.gz) · SHA-256 `3f92434a4ea994fbb9ff4474ee6b093b26e93378fc5727fb812b659d68c2d267`
- [soak.json.gz](soak.json.gz) · SHA-256 `5f5978fc0e476755d2149a8aa4352f6a86a4cc4d3313580fe2dcbae5942a4e3b`
