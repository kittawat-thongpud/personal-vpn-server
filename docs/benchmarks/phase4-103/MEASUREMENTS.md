# Server A/B measurements · Phase 4

[Findings and scope](README.md) · [Earlier A/B](../phase2-103/README.md)

The test servers share one logical CPU and a 1 GiB cgroup on disposable GitHub-hosted Linux VMs. Traffic runs in a network namespace with only loopback and delay interfaces. The nominal encrypted path delay is 56.3 ms each way. The baseline uses BBR, FQ-CoDel and 212,992-byte UDP receive and send limits. Each run records the source revision and runner CPU. The cgroup includes server processes and excludes test clients. Kernel work can also occur outside the cgroup.

The statistics below include adverse outcomes. Successful CI jobs indicate successful collection. Quantiles use nearest rank. Medians use the midpoint for even counts. A dash means unavailable. See the CSVs for individual repetitions.

## Calibration

Listener sizes are kernel-reported bytes. The last two columns include opening a new authenticated application stream. The calibration used native clients. The primary tests use the pinned Linux sing-box transport.

| Receive ceiling | Listener rb | Listener tb | REALITY ms | Hysteria ms |
|---|---:|---:|---:|---:|
| 212992 | 425984 | 425984 | 339.873 | 225.847 |
| 1048576 | 2097152 | 425984 | 339.655 | 225.87 |
| 2097152 | 4194304 | 425984 | 339.782 | 225.849 |
| 4194304 | 8388608 | 425984 | 339.638 | 225.938 |
| 8388608 | 16777216 | 425984 | 339.69 | 225.975 |

## Hysteria UDP

Five job-level repeats for each path and account count. Each job tests every receive budget for every load. The order rotates so each size occupies each position once. Each cell uses a new encrypted transport, new port range, isolated target and fresh delay queues. Each user gets a separate client. All users share the Hysteria listener.

Front sends paced frames through SOCKS to the test destination. A netem slot on the encrypted upstream groups deliveries at the service. The receive ceiling changes at service start and returns to baseline before the client starts. Forward injects grouped responses from the destination into the server’s UDP forwarding sockets. The default and ceiling change only while opening the flows. The encrypted listener is already running at baseline. A default is a system knob on the disposable runner. Other sockets created during that interval can also inherit it. The test establishes which effective sizes matter. Per-socket configuration in production remains untested.

Each user frame is 1,000 bytes. The test validates sender, destination, flow, token and sequence. The receiver allows a one-second drain after the six-second offer. Delay uses a monotonic clock shared by the two ends. Variation is absolute delay change between adjacent frames of the same account. Both exclude missing frames. Counters refer to different layers and cannot be added to infer application loss. The load is aggregate payload in one direction. The historical interface rates informed the test envelope. The arrival group lengths are stress assumptions.

The tables pool the delivery and drop counts over five repeats. Latency, variation, worst-user share, CPU and memory are medians across windows. Memory is the peak cgroup charge sampled every 50 ms in each window, including cache. CPU includes the one-second drain. Win counts compare lower frame loss against the baseline on the same runner. See [all 750 windows](udp.csv).

| Load | Aggregate Mbps | Grouping ms |
|---|---:|---:|
| light | 4.85 | 0 |
| short | 4.85 | 250 |
| peak | 56.5 | 0 |
| batch | 56.5 | 40 |
| surge | 56.5 | 140 |

Zero grouping means smooth pacing. Worst % is the percentage received by the least successful account in a trial. Echo counts successful authenticated stream checks sharing the UDP transport. The listener, forwarding, client relay and test reader columns give socket drops. The qdisc column gives queue drops.

### Front · 1 account(s)

| Load | Budget | Sent | Got | Miss % | Win/loss | Worst % | p95 ms | Δ p95 ms | Listener | Forward | Relay | Reader | qdisc | Echo /30 | CPU % | MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| light | 208 KiB | 18185 | 18185 | 0.000 | — | 100.00 | 58.09 | 0.10 | 0 | 0 | 0 | 0 | 0 | 30 | 3.09 | 13.70 |
| light | 1 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 57.95 | 0.11 | 0 | 0 | 0 | 0 | 0 | 30 | 3.16 | 13.74 |
| light | 2 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 57.52 | 0.08 | 0 | 0 | 0 | 0 | 0 | 30 | 3.01 | 13.57 |
| light | 4 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 57.59 | 0.09 | 0 | 0 | 0 | 0 | 0 | 30 | 2.97 | 13.90 |
| light | 8 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 58.03 | 0.13 | 0 | 0 | 0 | 0 | 0 | 30 | 3.05 | 13.70 |
| short | 208 KiB | 18185 | 6119 | 66.351 | — | 31.56 | 1066.10 | 1.65 | 0 | 0 | 12066 | 0 | 0 | 30 | 0.30 | 12.38 |
| short | 1 MiB | 18185 | 5768 | 68.282 | 1/4 | 31.65 | 1068.73 | 1.65 | 0 | 0 | 12417 | 0 | 0 | 30 | 0.31 | 12.61 |
| short | 2 MiB | 18185 | 5723 | 68.529 | 2/3 | 31.29 | 1068.42 | 1.65 | 0 | 0 | 12462 | 0 | 0 | 30 | 0.31 | 12.42 |
| short | 4 MiB | 18185 | 5690 | 68.710 | 2/3 | 31.56 | 1067.15 | 1.65 | 0 | 0 | 12495 | 0 | 0 | 30 | 0.31 | 12.39 |
| short | 8 MiB | 18185 | 5748 | 68.392 | 2/2 | 31.56 | 1067.74 | 1.65 | 0 | 0 | 12437 | 0 | 0 | 30 | 0.30 | 12.50 |
| peak | 208 KiB | 211875 | 196337 | 7.334 | — | 92.67 | 56.66 | 0.12 | 0 | 0 | 15538 | 0 | 0 | 30 | 28.31 | 14.06 |
| peak | 1 MiB | 211875 | 196368 | 7.319 | 3/2 | 92.68 | 56.70 | 0.12 | 0 | 0 | 15507 | 3087 | 0 | 30 | 28.19 | 14.13 |
| peak | 2 MiB | 211875 | 196363 | 7.321 | 2/3 | 92.67 | 56.62 | 0.12 | 0 | 0 | 15512 | 0 | 0 | 30 | 28.36 | 14.09 |
| peak | 4 MiB | 211875 | 196374 | 7.316 | 4/1 | 92.69 | 56.61 | 0.12 | 0 | 0 | 15501 | 0 | 0 | 30 | 28.20 | 14.13 |
| peak | 8 MiB | 211875 | 196358 | 7.324 | 3/2 | 92.69 | 56.71 | 0.13 | 0 | 0 | 15517 | 0 | 0 | 30 | 28.02 | 14.20 |
| batch | 208 KiB | 211875 | 88129 | 58.405 | — | 41.52 | 118.14 | 0.17 | 2419 | 0 | 23223 | 155 | 0 | 30 | 4.00 | 14.48 |
| batch | 1 MiB | 211875 | 88114 | 58.412 | 2/3 | 41.65 | 117.67 | 0.16 | 0 | 0 | 23128 | 77 | 0 | 30 | 4.00 | 14.59 |
| batch | 2 MiB | 211875 | 88015 | 58.459 | 0/5 | 41.48 | 118.44 | 0.17 | 0 | 0 | 23254 | 148 | 0 | 30 | 4.08 | 14.67 |
| batch | 4 MiB | 211875 | 88114 | 58.412 | 3/2 | 41.57 | 118.69 | 0.16 | 0 | 0 | 23183 | 157 | 0 | 30 | 4.04 | 14.56 |
| batch | 8 MiB | 211875 | 88100 | 58.419 | 2/3 | 41.57 | 117.59 | 0.17 | 0 | 0 | 23232 | 151 | 0 | 30 | 3.96 | 14.63 |
| surge | 208 KiB | 211875 | 25860 | 87.795 | — | 12.24 | 323.95 | 0.14 | 269 | 0 | 164608 | 88 | 0 | 30 | 1.19 | 14.32 |
| surge | 1 MiB | 211875 | 26192 | 87.638 | 4/1 | 12.36 | 317.96 | 0.14 | 0 | 0 | 163076 | 45 | 0 | 30 | 1.25 | 14.28 |
| surge | 2 MiB | 211875 | 26133 | 87.666 | 4/1 | 12.35 | 319.88 | 0.14 | 0 | 0 | 163323 | 89 | 0 | 30 | 1.24 | 14.33 |
| surge | 4 MiB | 211875 | 26150 | 87.658 | 3/2 | 12.34 | 319.93 | 0.14 | 0 | 0 | 164561 | 21 | 0 | 30 | 1.19 | 14.23 |
| surge | 8 MiB | 211875 | 26153 | 87.656 | 4/1 | 12.34 | 318.07 | 0.14 | 0 | 0 | 163383 | 51 | 0 | 30 | 1.19 | 14.44 |

### Front · 5 account(s)

| Load | Budget | Sent | Got | Miss % | Win/loss | Worst % | p95 ms | Δ p95 ms | Listener | Forward | Relay | Reader | qdisc | Echo /30 | CPU % | MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| light | 208 KiB | 18185 | 18185 | 0.000 | — | 100.00 | 56.54 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 2.43 | 14.49 |
| light | 1 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.53 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 2.40 | 14.66 |
| light | 2 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.51 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 2.40 | 14.41 |
| light | 4 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.53 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 2.38 | 14.32 |
| light | 8 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.54 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 2.42 | 14.27 |
| short | 208 KiB | 18185 | 18185 | 0.000 | — | 100.00 | 295.44 | 8.26 | 0 | 0 | 0 | 0 | 0 | 30 | 0.62 | 14.46 |
| short | 1 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 295.57 | 8.26 | 0 | 0 | 0 | 0 | 0 | 30 | 0.62 | 14.33 |
| short | 2 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 295.46 | 8.26 | 0 | 0 | 0 | 0 | 0 | 30 | 0.61 | 14.49 |
| short | 4 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 295.42 | 8.26 | 0 | 0 | 0 | 0 | 0 | 30 | 0.65 | 14.43 |
| short | 8 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 295.47 | 8.26 | 0 | 0 | 0 | 0 | 0 | 30 | 0.63 | 14.30 |
| peak | 208 KiB | 211875 | 207618 | 2.009 | — | 97.97 | 82.99 | 0.65 | 0 | 0 | 4257 | 0 | 0 | 30 | 21.10 | 14.59 |
| peak | 1 MiB | 211875 | 207643 | 1.997 | 5/0 | 97.99 | 83.28 | 0.64 | 0 | 0 | 4232 | 0 | 0 | 30 | 21.39 | 14.86 |
| peak | 2 MiB | 211875 | 207618 | 2.009 | 4/1 | 97.98 | 83.22 | 0.65 | 0 | 0 | 4257 | 0 | 0 | 30 | 20.83 | 14.86 |
| peak | 4 MiB | 211875 | 207627 | 2.005 | 4/1 | 97.98 | 83.05 | 0.65 | 0 | 0 | 4248 | 0 | 0 | 30 | 21.55 | 14.90 |
| peak | 8 MiB | 211875 | 207641 | 1.998 | 5/0 | 97.98 | 83.34 | 0.66 | 0 | 0 | 4234 | 0 | 0 | 30 | 20.67 | 14.85 |
| batch | 208 KiB | 211875 | 185215 | 12.583 | — | 86.14 | 142.83 | 0.73 | 18841 | 0 | 7822 | 5 | 0 | 30 | 4.86 | 16.09 |
| batch | 1 MiB | 211875 | 204004 | 3.715 | 5/0 | 96.17 | 130.29 | 0.74 | 0 | 0 | 7530 | 350 | 0 | 30 | 4.87 | 16.47 |
| batch | 2 MiB | 211875 | 203963 | 3.734 | 5/0 | 96.11 | 132.28 | 0.74 | 0 | 0 | 7857 | 55 | 0 | 30 | 5.14 | 16.36 |
| batch | 4 MiB | 211875 | 204035 | 3.700 | 5/0 | 96.13 | 133.33 | 0.74 | 0 | 0 | 7802 | 38 | 0 | 30 | 5.29 | 16.29 |
| batch | 8 MiB | 211875 | 204262 | 3.593 | 5/0 | 96.27 | 132.39 | 0.74 | 0 | 0 | 7565 | 48 | 0 | 30 | 5.13 | 16.36 |
| surge | 208 KiB | 211875 | 84381 | 60.174 | — | 29.51 | 413.39 | 0.73 | 29495 | 0 | 91858 | 944 | 0 | 30 | 2.02 | 18.38 |
| surge | 1 MiB | 211875 | 123020 | 41.937 | 5/0 | 58.27 | 305.79 | 0.73 | 87 | 0 | 20177 | 6255 | 0 | 30 | 4.17 | 21.93 |
| surge | 2 MiB | 211875 | 117152 | 44.707 | 5/0 | 54.71 | 350.80 | 0.73 | 0 | 0 | 29831 | 5798 | 0 | 30 | 4.07 | 21.62 |
| surge | 4 MiB | 211875 | 120609 | 43.075 | 5/0 | 55.80 | 302.40 | 0.73 | 0 | 0 | 23710 | 6245 | 0 | 30 | 4.26 | 21.31 |
| surge | 8 MiB | 211875 | 123125 | 41.888 | 5/0 | 57.73 | 302.55 | 0.73 | 0 | 0 | 19408 | 6371 | 0 | 30 | 4.25 | 21.29 |

### Front · 20 account(s)

| Load | Budget | Sent | Got | Miss % | Win/loss | Worst % | p95 ms | Δ p95 ms | Listener | Forward | Relay | Reader | qdisc | Echo /30 | CPU % | MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| light | 208 KiB | 18185 | 18185 | 0.000 | — | 100.00 | 56.50 | 0.04 | 0 | 0 | 0 | 0 | 0 | 30 | 6.80 | 16.96 |
| light | 1 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.49 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 6.81 | 16.42 |
| light | 2 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.49 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 6.74 | 16.73 |
| light | 4 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.50 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 6.79 | 16.38 |
| light | 8 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.50 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 6.85 | 16.57 |
| short | 208 KiB | 18185 | 18185 | 0.000 | — | 100.00 | 295.73 | 217.42 | 0 | 0 | 0 | 0 | 0 | 30 | 0.95 | 17.64 |
| short | 1 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 295.75 | 217.37 | 0 | 0 | 0 | 0 | 0 | 30 | 1.02 | 17.64 |
| short | 2 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 295.82 | 217.41 | 0 | 0 | 0 | 0 | 0 | 30 | 1.06 | 17.64 |
| short | 4 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 295.81 | 217.38 | 0 | 0 | 0 | 0 | 0 | 30 | 0.95 | 17.47 |
| short | 8 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 295.83 | 217.43 | 0 | 0 | 0 | 0 | 0 | 30 | 1.01 | 17.76 |
| peak | 208 KiB | 211875 | 211875 | 0.000 | — | 100.00 | 56.48 | 0.17 | 0 | 0 | 0 | 0 | 0 | 30 | 33.44 | 17.59 |
| peak | 1 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 56.49 | 0.20 | 0 | 0 | 0 | 0 | 0 | 30 | 33.53 | 17.44 |
| peak | 2 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 56.49 | 0.23 | 0 | 0 | 0 | 0 | 0 | 30 | 33.71 | 17.57 |
| peak | 4 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 56.49 | 0.19 | 0 | 0 | 0 | 0 | 0 | 30 | 33.37 | 17.62 |
| peak | 8 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 56.49 | 0.23 | 0 | 0 | 0 | 0 | 0 | 30 | 33.44 | 17.67 |
| batch | 208 KiB | 211875 | 191700 | 9.522 | — | 92.64 | 97.65 | 3.01 | 20238 | 0 | 0 | 0 | 0 | 30 | 7.86 | 19.26 |
| batch | 1 MiB | 211875 | 211875 | 0.000 | 5/0 | 100.00 | 97.65 | 35.99 | 0 | 0 | 0 | 0 | 0 | 30 | 8.42 | 19.13 |
| batch | 2 MiB | 211875 | 211875 | 0.000 | 5/0 | 100.00 | 97.70 | 35.97 | 0 | 0 | 0 | 0 | 0 | 30 | 8.55 | 19.00 |
| batch | 4 MiB | 211875 | 211875 | 0.000 | 5/0 | 100.00 | 97.72 | 35.91 | 0 | 0 | 0 | 0 | 0 | 30 | 8.57 | 18.94 |
| batch | 8 MiB | 211875 | 211875 | 0.000 | 5/0 | 100.00 | 97.72 | 35.95 | 0 | 0 | 0 | 0 | 0 | 30 | 8.53 | 19.18 |
| surge | 208 KiB | 211875 | 119413 | 43.640 | — | 40.93 | 796.11 | 2.86 | 50347 | 0 | 42233 | 670 | 0 | 30 | 4.47 | 22.75 |
| surge | 1 MiB | 211875 | 211028 | 0.400 | 5/0 | 98.96 | 284.11 | 2.85 | 384 | 0 | 124 | 324 | 0 | 30 | 7.38 | 27.17 |
| surge | 2 MiB | 211875 | 211319 | 0.262 | 5/0 | 99.01 | 267.53 | 2.85 | 0 | 0 | 151 | 374 | 0 | 30 | 7.41 | 28.98 |
| surge | 4 MiB | 211875 | 211308 | 0.268 | 5/0 | 99.10 | 275.85 | 2.85 | 0 | 0 | 52 | 510 | 0 | 30 | 7.52 | 28.52 |
| surge | 8 MiB | 211875 | 211399 | 0.225 | 5/0 | 98.96 | 273.70 | 2.85 | 0 | 0 | 90 | 387 | 0 | 30 | 7.46 | 28.11 |

### Forward · 1 account(s)

| Load | Budget | Sent | Got | Miss % | Win/loss | Worst % | p95 ms | Δ p95 ms | Listener | Forward | Relay | Reader | qdisc | Echo /30 | CPU % | MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| light | 208 KiB | 18185 | 18185 | 0.000 | — | 100.00 | 56.69 | 0.11 | 0 | 0 | 0 | 0 | 0 | 30 | 2.30 | 13.85 |
| light | 1 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.53 | 0.09 | 0 | 0 | 0 | 0 | 0 | 30 | 2.58 | 13.93 |
| light | 2 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.53 | 0.11 | 0 | 0 | 0 | 0 | 0 | 30 | 2.37 | 13.64 |
| light | 4 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.57 | 0.11 | 0 | 0 | 0 | 0 | 0 | 30 | 2.48 | 13.73 |
| light | 8 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.53 | 0.10 | 0 | 0 | 0 | 0 | 0 | 30 | 2.60 | 13.62 |
| short | 208 KiB | 18185 | 15388 | 15.381 | — | 85.07 | 133.56 | 1.10 | 0 | 2797 | 0 | 0 | 0 | 30 | 1.14 | 13.63 |
| short | 1 MiB | 18185 | 18185 | 0.000 | 5/0 | 100.00 | 154.84 | 1.11 | 0 | 0 | 0 | 0 | 0 | 30 | 1.31 | 13.95 |
| short | 2 MiB | 18185 | 18185 | 0.000 | 5/0 | 100.00 | 145.92 | 1.10 | 0 | 0 | 0 | 0 | 0 | 30 | 1.29 | 14.03 |
| short | 4 MiB | 18185 | 18185 | 0.000 | 5/0 | 100.00 | 146.01 | 1.10 | 0 | 0 | 0 | 0 | 0 | 30 | 1.22 | 13.76 |
| short | 8 MiB | 18185 | 18185 | 0.000 | 5/0 | 100.00 | 146.78 | 1.10 | 0 | 0 | 0 | 0 | 0 | 30 | 1.31 | 13.98 |
| peak | 208 KiB | 211875 | 196757 | 7.135 | — | 92.87 | 56.64 | 0.13 | 0 | 15118 | 0 | 0 | 0 | 30 | 17.78 | 14.47 |
| peak | 1 MiB | 211875 | 198143 | 6.481 | 5/0 | 93.54 | 77.58 | 0.14 | 0 | 13732 | 0 | 0 | 0 | 30 | 17.63 | 14.93 |
| peak | 2 MiB | 211875 | 199886 | 5.659 | 5/0 | 94.35 | 129.70 | 0.14 | 0 | 11989 | 0 | 0 | 0 | 30 | 17.71 | 15.63 |
| peak | 4 MiB | 211875 | 203196 | 4.096 | 5/0 | 95.90 | 292.31 | 0.14 | 0 | 8626 | 0 | 53 | 0 | 30 | 17.85 | 16.64 |
| peak | 8 MiB | 211875 | 210120 | 0.828 | 5/0 | 99.17 | 432.66 | 0.14 | 0 | 1755 | 0 | 0 | 0 | 30 | 17.64 | 20.95 |
| batch | 208 KiB | 211875 | 123747 | 41.594 | — | 57.69 | 65.72 | 1.01 | 0 | 88128 | 0 | 0 | 0 | 30 | 4.05 | 14.36 |
| batch | 1 MiB | 211875 | 197130 | 6.959 | 5/0 | 93.04 | 69.80 | 0.17 | 0 | 14672 | 0 | 0 | 0 | 30 | 5.43 | 14.82 |
| batch | 2 MiB | 211875 | 196666 | 7.178 | 5/0 | 92.80 | 115.85 | 0.15 | 0 | 13155 | 0 | 105 | 0 | 30 | 4.96 | 15.80 |
| batch | 4 MiB | 211875 | 197599 | 6.738 | 5/0 | 92.89 | 280.65 | 0.10 | 0 | 9822 | 0 | 0 | 0 | 30 | 5.14 | 16.31 |
| batch | 8 MiB | 211875 | 203092 | 4.145 | 5/0 | 96.60 | 454.89 | 0.12 | 0 | 2808 | 0 | 819 | 0 | 30 | 5.29 | 20.11 |
| surge | 208 KiB | 211875 | 30149 | 85.770 | — | 14.02 | 86.86 | 1.09 | 0 | 181726 | 0 | 0 | 0 | 30 | 1.84 | 14.08 |
| surge | 1 MiB | 211875 | 118008 | 44.303 | 5/0 | 56.08 | 85.20 | 1.00 | 0 | 93867 | 0 | 0 | 0 | 30 | 4.05 | 15.00 |
| surge | 2 MiB | 211875 | 195375 | 7.788 | 5/0 | 92.20 | 93.86 | 0.15 | 0 | 16170 | 0 | 232 | 0 | 30 | 5.66 | 16.05 |
| surge | 4 MiB | 211875 | 196752 | 7.138 | 5/0 | 93.00 | 208.65 | 0.17 | 0 | 12656 | 0 | 36 | 0 | 30 | 5.35 | 16.09 |
| surge | 8 MiB | 211875 | 189266 | 10.671 | 5/0 | 88.40 | 507.77 | 0.09 | 0 | 5196 | 0 | 141 | 0 | 30 | 5.39 | 20.12 |

### Forward · 5 account(s)

| Load | Budget | Sent | Got | Miss % | Win/loss | Worst % | p95 ms | Δ p95 ms | Listener | Forward | Relay | Reader | qdisc | Echo /30 | CPU % | MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| light | 208 KiB | 18185 | 18185 | 0.000 | — | 100.00 | 56.49 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 3.40 | 14.21 |
| light | 1 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.49 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 3.40 | 14.18 |
| light | 2 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.49 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 3.57 | 14.20 |
| light | 4 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.49 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 3.64 | 14.11 |
| light | 8 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.49 | 0.05 | 0 | 0 | 0 | 0 | 0 | 30 | 3.49 | 14.27 |
| short | 208 KiB | 18185 | 18185 | 0.000 | — | 100.00 | 90.49 | 4.01 | 0 | 0 | 0 | 0 | 0 | 30 | 1.63 | 13.95 |
| short | 1 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 85.74 | 4.10 | 0 | 0 | 0 | 0 | 0 | 30 | 1.58 | 13.88 |
| short | 2 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 90.58 | 4.12 | 0 | 0 | 0 | 0 | 0 | 30 | 1.57 | 13.85 |
| short | 4 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 90.57 | 4.14 | 0 | 0 | 0 | 0 | 0 | 30 | 1.55 | 13.98 |
| short | 8 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 90.60 | 4.19 | 0 | 0 | 0 | 0 | 0 | 30 | 1.74 | 13.75 |
| peak | 208 KiB | 211875 | 207806 | 1.920 | — | 98.03 | 82.39 | 0.60 | 0 | 4069 | 0 | 0 | 0 | 30 | 25.58 | 15.91 |
| peak | 1 MiB | 211875 | 211875 | 0.000 | 5/0 | 100.00 | 177.73 | 0.70 | 0 | 0 | 0 | 0 | 0 | 30 | 26.33 | 18.03 |
| peak | 2 MiB | 211875 | 211875 | 0.000 | 5/0 | 100.00 | 177.53 | 0.70 | 0 | 0 | 0 | 0 | 0 | 30 | 25.67 | 18.12 |
| peak | 4 MiB | 211875 | 211875 | 0.000 | 5/0 | 100.00 | 177.79 | 0.70 | 0 | 0 | 0 | 0 | 0 | 30 | 25.77 | 17.70 |
| peak | 8 MiB | 211875 | 211875 | 0.000 | 5/0 | 100.00 | 177.69 | 0.70 | 0 | 0 | 0 | 0 | 0 | 30 | 25.69 | 17.95 |
| batch | 208 KiB | 211875 | 206712 | 2.437 | — | 97.47 | 74.68 | 1.29 | 0 | 5163 | 0 | 0 | 0 | 30 | 8.37 | 15.89 |
| batch | 1 MiB | 211875 | 211875 | 0.000 | 5/0 | 100.00 | 196.40 | 1.01 | 0 | 0 | 0 | 0 | 0 | 30 | 8.12 | 17.90 |
| batch | 2 MiB | 211875 | 211875 | 0.000 | 5/0 | 100.00 | 196.35 | 1.05 | 0 | 0 | 0 | 0 | 0 | 30 | 7.09 | 18.64 |
| batch | 4 MiB | 211875 | 211875 | 0.000 | 5/0 | 100.00 | 197.07 | 1.01 | 0 | 0 | 0 | 0 | 0 | 30 | 7.95 | 19.12 |
| batch | 8 MiB | 211875 | 211875 | 0.000 | 5/0 | 100.00 | 195.78 | 1.02 | 0 | 0 | 0 | 0 | 0 | 30 | 8.10 | 18.93 |
| surge | 208 KiB | 211875 | 162190 | 23.450 | — | 74.34 | 84.73 | 1.29 | 0 | 49685 | 0 | 0 | 0 | 30 | 7.48 | 15.64 |
| surge | 1 MiB | 211875 | 211205 | 0.316 | 5/0 | 99.33 | 240.16 | 1.15 | 0 | 646 | 0 | 24 | 0 | 30 | 7.45 | 18.36 |
| surge | 2 MiB | 211875 | 211796 | 0.037 | 5/0 | 99.92 | 239.07 | 1.12 | 0 | 0 | 0 | 75 | 0 | 30 | 8.39 | 18.64 |
| surge | 4 MiB | 211875 | 211851 | 0.011 | 5/0 | 100.00 | 241.09 | 1.11 | 0 | 0 | 0 | 24 | 0 | 30 | 8.33 | 20.74 |
| surge | 8 MiB | 211875 | 211800 | 0.035 | 5/0 | 99.99 | 241.72 | 1.14 | 0 | 0 | 0 | 32 | 0 | 30 | 7.55 | 20.65 |

### Forward · 20 account(s)

| Load | Budget | Sent | Got | Miss % | Win/loss | Worst % | p95 ms | Δ p95 ms | Listener | Forward | Relay | Reader | qdisc | Echo /30 | CPU % | MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| light | 208 KiB | 18185 | 18185 | 0.000 | — | 100.00 | 56.49 | 0.04 | 0 | 0 | 0 | 0 | 0 | 30 | 4.26 | 16.14 |
| light | 1 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.49 | 0.04 | 0 | 0 | 0 | 0 | 0 | 30 | 4.40 | 16.33 |
| light | 2 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.50 | 0.04 | 0 | 0 | 0 | 0 | 0 | 30 | 4.32 | 16.42 |
| light | 4 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.51 | 0.06 | 0 | 0 | 0 | 0 | 0 | 30 | 4.32 | 16.78 |
| light | 8 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 56.49 | 0.04 | 0 | 0 | 0 | 0 | 0 | 30 | 4.45 | 16.45 |
| short | 208 KiB | 18185 | 18185 | 0.000 | — | 100.00 | 59.00 | 1.38 | 0 | 0 | 0 | 0 | 0 | 30 | 1.21 | 17.42 |
| short | 1 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 59.13 | 1.51 | 0 | 0 | 0 | 0 | 0 | 30 | 1.30 | 17.02 |
| short | 2 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 59.04 | 1.42 | 0 | 0 | 0 | 0 | 0 | 30 | 1.20 | 16.96 |
| short | 4 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 58.95 | 1.37 | 0 | 0 | 0 | 0 | 0 | 30 | 1.24 | 16.86 |
| short | 8 MiB | 18185 | 18185 | 0.000 | 0/0 | 100.00 | 59.20 | 1.37 | 0 | 0 | 0 | 0 | 0 | 30 | 1.24 | 17.24 |
| peak | 208 KiB | 211875 | 211875 | 0.000 | — | 100.00 | 56.48 | 0.08 | 0 | 0 | 0 | 0 | 0 | 30 | 30.10 | 18.94 |
| peak | 1 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 56.48 | 0.08 | 0 | 0 | 0 | 0 | 0 | 30 | 30.05 | 19.11 |
| peak | 2 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 56.48 | 0.08 | 0 | 0 | 0 | 0 | 0 | 30 | 30.07 | 19.10 |
| peak | 4 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 56.48 | 0.08 | 0 | 0 | 0 | 0 | 0 | 30 | 30.07 | 19.06 |
| peak | 8 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 56.48 | 0.08 | 0 | 0 | 0 | 0 | 0 | 30 | 30.12 | 19.00 |
| batch | 208 KiB | 211875 | 211875 | 0.000 | — | 100.00 | 60.07 | 1.68 | 0 | 0 | 0 | 0 | 0 | 30 | 9.86 | 19.65 |
| batch | 1 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 60.02 | 1.68 | 0 | 0 | 0 | 0 | 0 | 30 | 9.84 | 20.17 |
| batch | 2 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 59.91 | 1.64 | 0 | 0 | 0 | 0 | 0 | 30 | 10.35 | 19.66 |
| batch | 4 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 59.90 | 1.56 | 0 | 0 | 0 | 0 | 0 | 30 | 10.67 | 19.71 |
| batch | 8 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 59.80 | 1.59 | 0 | 0 | 0 | 0 | 0 | 30 | 9.73 | 19.75 |
| surge | 208 KiB | 211875 | 211875 | 0.000 | — | 100.00 | 75.60 | 2.44 | 0 | 0 | 0 | 0 | 0 | 30 | 11.12 | 20.25 |
| surge | 1 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 76.11 | 2.46 | 0 | 0 | 0 | 0 | 0 | 30 | 10.06 | 20.28 |
| surge | 2 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 75.62 | 2.42 | 0 | 0 | 0 | 0 | 0 | 30 | 10.78 | 19.98 |
| surge | 4 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 75.19 | 2.45 | 0 | 0 | 0 | 0 | 0 | 30 | 11.26 | 20.05 |
| surge | 8 MiB | 211875 | 211875 | 0.000 | 0/0 | 100.00 | 75.90 | 2.33 | 0 | 0 | 0 | 0 | 0 | 30 | 10.99 | 20.12 |

## Ceiling and default control

Follow-up on one downstream flow. Each job rotates all five arms. All use a newly started Hysteria service. The ceiling arm increases the maximum while the default stays at 208 KiB. The combined arm sets the maximum and default together. The test restores the baseline for the client. Every window checks the actual listener and forwarding socket sizes at both ends of measurement.

The three low rates come from five-second Hysteria transmit averages during three field receive-error intervals. Smoothing and grouping into 250 ms batches are artificial alternatives for the same payload rate. The final row group tests a historical high host rate at 40 ms batching. Drops are kernel packet counts. Sent and received are verified payload counts. p95 and CPU are medians over five trials. [All 175 windows](cross.csv).

| Mbps | Group ms | Arm | Listener rb | Forward rb | Sent | Got | Miss % | Listener | Forward | Runs with forward drops /5 | p95 ms | Δ p95 ms | CPU % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2.47 | 0 | Baseline | 425984 | 212992 | 9260 | 9260 | 0.000 | 0 | 0 | 0 | 56.49 | 0.05 | 1.79 |
| 2.47 | 0 | 1 MiB ceiling | 2097152 | 212992 | 9260 | 9260 | 0.000 | 0 | 0 | 0 | 56.49 | 0.05 | 1.66 |
| 2.47 | 0 | 1 MiB both | 2097152 | 1048576 | 9260 | 9260 | 0.000 | 0 | 0 | 0 | 56.50 | 0.05 | 1.76 |
| 2.47 | 0 | 4 MiB ceiling | 8388608 | 212992 | 9260 | 9260 | 0.000 | 0 | 0 | 0 | 56.49 | 0.09 | 1.89 |
| 2.47 | 0 | 4 MiB both | 8388608 | 4194304 | 9260 | 9260 | 0.000 | 0 | 0 | 0 | 56.50 | 0.05 | 1.73 |
| 2.47 | 250 | Baseline | 425984 | 212992 | 9260 | 9260 | 0.000 | 0 | 0 | 0 | 137.90 | 2.15 | 1.23 |
| 2.47 | 250 | 1 MiB ceiling | 2097152 | 212992 | 9260 | 9260 | 0.000 | 0 | 0 | 0 | 140.47 | 2.15 | 1.21 |
| 2.47 | 250 | 1 MiB both | 2097152 | 1048576 | 9260 | 9260 | 0.000 | 0 | 0 | 0 | 137.85 | 2.16 | 1.22 |
| 2.47 | 250 | 4 MiB ceiling | 8388608 | 212992 | 9260 | 9260 | 0.000 | 0 | 0 | 0 | 142.59 | 2.15 | 1.22 |
| 2.47 | 250 | 4 MiB both | 8388608 | 4194304 | 9260 | 9260 | 0.000 | 0 | 0 | 0 | 139.34 | 2.15 | 1.25 |
| 3.54 | 0 | Baseline | 425984 | 212992 | 13275 | 13275 | 0.000 | 0 | 0 | 0 | 56.53 | 0.08 | 2.39 |
| 3.54 | 0 | 1 MiB ceiling | 2097152 | 212992 | 13275 | 13275 | 0.000 | 0 | 0 | 0 | 56.53 | 0.08 | 2.57 |
| 3.54 | 0 | 1 MiB both | 2097152 | 1048576 | 13275 | 13275 | 0.000 | 0 | 0 | 0 | 56.52 | 0.13 | 2.59 |
| 3.54 | 0 | 4 MiB ceiling | 8388608 | 212992 | 13275 | 13275 | 0.000 | 0 | 0 | 0 | 56.55 | 0.15 | 2.46 |
| 3.54 | 0 | 4 MiB both | 8388608 | 4194304 | 13275 | 13275 | 0.000 | 0 | 0 | 0 | 56.52 | 0.07 | 2.33 |
| 3.54 | 250 | Baseline | 425984 | 212992 | 13275 | 13155 | 0.904 | 0 | 120 | 1 | 103.26 | 1.14 | 1.22 |
| 3.54 | 250 | 1 MiB ceiling | 2097152 | 212992 | 13275 | 13186 | 0.670 | 0 | 89 | 1 | 105.09 | 1.14 | 1.28 |
| 3.54 | 250 | 1 MiB both | 2097152 | 1048576 | 13275 | 13275 | 0.000 | 0 | 0 | 0 | 105.31 | 1.15 | 1.23 |
| 3.54 | 250 | 4 MiB ceiling | 8388608 | 212992 | 13275 | 13275 | 0.000 | 0 | 0 | 0 | 103.07 | 1.12 | 1.21 |
| 3.54 | 250 | 4 MiB both | 8388608 | 4194304 | 13275 | 13275 | 0.000 | 0 | 0 | 0 | 104.64 | 1.15 | 1.47 |
| 4.85 | 0 | Baseline | 425984 | 212992 | 18185 | 18185 | 0.000 | 0 | 0 | 0 | 56.75 | 0.23 | 3.16 |
| 4.85 | 0 | 1 MiB ceiling | 2097152 | 212992 | 18185 | 18185 | 0.000 | 0 | 0 | 0 | 56.70 | 0.21 | 3.09 |
| 4.85 | 0 | 1 MiB both | 2097152 | 1048576 | 18185 | 18185 | 0.000 | 0 | 0 | 0 | 56.60 | 0.12 | 3.25 |
| 4.85 | 0 | 4 MiB ceiling | 8388608 | 212992 | 18185 | 18185 | 0.000 | 0 | 0 | 0 | 56.71 | 0.29 | 3.11 |
| 4.85 | 0 | 4 MiB both | 8388608 | 4194304 | 18185 | 18185 | 0.000 | 0 | 0 | 0 | 56.71 | 0.23 | 3.23 |
| 4.85 | 250 | Baseline | 425984 | 212992 | 18185 | 15720 | 13.555 | 0 | 2465 | 5 | 133.04 | 1.10 | 1.39 |
| 4.85 | 250 | 1 MiB ceiling | 2097152 | 212992 | 18185 | 15683 | 13.759 | 0 | 2502 | 5 | 132.40 | 1.10 | 1.36 |
| 4.85 | 250 | 1 MiB both | 2097152 | 1048576 | 18185 | 18185 | 0.000 | 0 | 0 | 0 | 157.11 | 1.11 | 1.65 |
| 4.85 | 250 | 4 MiB ceiling | 8388608 | 212992 | 18185 | 15716 | 13.577 | 0 | 2469 | 5 | 130.75 | 1.09 | 1.34 |
| 4.85 | 250 | 4 MiB both | 8388608 | 4194304 | 18185 | 18185 | 0.000 | 0 | 0 | 0 | 162.28 | 1.14 | 1.53 |
| 56.5 | 40 | Baseline | 425984 | 212992 | 211875 | 127900 | 39.634 | 0 | 83975 | 5 | 65.40 | 0.92 | 6.08 |
| 56.5 | 40 | 1 MiB ceiling | 2097152 | 212992 | 211875 | 128222 | 39.482 | 0 | 83653 | 5 | 65.47 | 0.89 | 5.34 |
| 56.5 | 40 | 1 MiB both | 2097152 | 1048576 | 211875 | 196787 | 7.121 | 0 | 14861 | 5 | 68.68 | 0.21 | 7.16 |
| 56.5 | 40 | 4 MiB ceiling | 8388608 | 212992 | 211875 | 129725 | 38.773 | 0 | 82150 | 5 | 65.28 | 0.84 | 6.09 |
| 56.5 | 40 | 4 MiB both | 8388608 | 4194304 | 211875 | 197574 | 6.750 | 0 | 9577 | 5 | 276.03 | 0.14 | 6.32 |

## TCP retransmission and recent activity

Twenty authenticated REALITY connections. Four continuously exchange verified data, one carries timed interactive echoes, and fifteen stay open. Idle sessions first used 112.6 ms or 356 ms RTT. All connections then use the 112.6 ms path. A includes every established session. B includes only sockets with send or receive activity in five seconds. These estimates share the exact same socket observations. A separate echo measures application response time. Each estimator gives a smoothed TCP RTT.

Loss is an experimental probability per direction after setup. The simulated 1.1% loss is a sensitivity point and cannot be equated to the observed ratio of retransmissions to segments. Out and retrans refer to server-side sockets that survived the measurement. A session count covers four repeats. RTT columns show medians over time, then trials. Echo p95 shows the median per-trial p95. [Window data](tcp.csv).

| Offered Mbps | Loss % | Old RTT | Held /80 | Retrans % | Good Mbps | Recent n | All p50 | Recent p50 | Echo p50 | All p95 | Recent p95 | Echo p95 | Echo runs /4 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.05 | 0 | 112.6 | 80 | 0.00 | 1.04 | 5.00 | 117.73 | 119.90 | 112.82 | 119.90 | 119.91 | 112.93 | 4 |
| 1.05 | 0 | 356 | 80 | 0.00 | 1.04 | 5.00 | 345.93 | 119.90 | 112.82 | 361.16 | 119.91 | 112.95 | 4 |
| 1.05 | 0.55 | 112.6 | 80 | 0.44 | 1.04 | 5.00 | 117.70 | 119.10 | 112.82 | 119.86 | 120.10 | 112.96 | 4 |
| 1.05 | 0.55 | 356 | 80 | 0.58 | 1.04 | 5.00 | 353.50 | 118.81 | 112.81 | 361.17 | 120.05 | 112.93 | 4 |
| 1.05 | 1.1 | 112.6 | 80 | 0.94 | 1.04 | 5.00 | 117.72 | 117.78 | 112.82 | 119.87 | 120.12 | 112.98 | 4 |
| 1.05 | 1.1 | 356 | 80 | 1.04 | 1.04 | 5.00 | 353.50 | 118.19 | 112.83 | 361.18 | 119.92 | 113.43 | 4 |
| 1.05 | 3 | 112.6 | 80 | 2.07 | 1.04 | 5.00 | 117.70 | 115.79 | 112.82 | 118.35 | 119.98 | 269.50 | 4 |
| 1.05 | 3 | 356 | 80 | 2.30 | 1.03 | 5.00 | 353.48 | 116.19 | 112.82 | 361.15 | 122.85 | 431.97 | 4 |
| 12.76 | 0 | 112.6 | 80 | 0.00 | 12.62 | 5.00 | 117.71 | 113.87 | 112.79 | 117.87 | 114.71 | 112.96 | 4 |
| 12.76 | 0 | 356 | 80 | 0.00 | 12.64 | 5.00 | 345.95 | 114.33 | 112.79 | 361.16 | 114.85 | 112.96 | 4 |
| 12.76 | 0.55 | 112.6 | 80 | 0.41 | 12.59 | 5.00 | 117.71 | 113.49 | 112.80 | 117.83 | 114.65 | 112.95 | 4 |
| 12.76 | 0.55 | 356 | 80 | 0.47 | 12.60 | 5.00 | 345.97 | 113.60 | 112.78 | 361.22 | 114.39 | 112.91 | 4 |
| 12.76 | 1.1 | 112.6 | 80 | 0.91 | 12.44 | 5.00 | 117.68 | 113.21 | 112.80 | 117.79 | 114.09 | 112.94 | 4 |
| 12.76 | 1.1 | 356 | 80 | 1.01 | 12.47 | 5.00 | 349.74 | 113.18 | 112.80 | 361.15 | 114.71 | 113.02 | 4 |
| 12.76 | 3 | 112.6 | 80 | 2.73 | 12.32 | 5.00 | 117.69 | 113.07 | 112.83 | 117.77 | 113.70 | 429.02 | 4 |
| 12.76 | 3 | 356 | 80 | 2.71 | 12.36 | 5.00 | 345.99 | 113.27 | 112.80 | 361.16 | 114.01 | 427.64 | 4 |
| 56.5 | 0 | 112.6 | 80 | 0.00 | 55.98 | 5.00 | 117.71 | 112.80 | 112.83 | 117.80 | 113.09 | 113.08 | 4 |
| 56.5 | 0 | 356 | 80 | 0.00 | 55.98 | 5.00 | 361.09 | 112.83 | 112.84 | 361.19 | 113.36 | 113.05 | 4 |
| 56.5 | 0.55 | 112.6 | 80 | 0.65 | 54.87 | 5.00 | 117.69 | 113.10 | 112.83 | 117.81 | 113.46 | 113.14 | 4 |
| 56.5 | 0.55 | 356 | 80 | 0.63 | 55.15 | 5.00 | 345.97 | 112.95 | 112.84 | 361.19 | 113.55 | 113.03 | 4 |
| 56.5 | 1.1 | 112.6 | 80 | 1.34 | 54.87 | 5.00 | 117.70 | 113.29 | 112.84 | 117.82 | 113.86 | 113.47 | 4 |
| 56.5 | 1.1 | 356 | 80 | 1.39 | 54.65 | 5.00 | 357.30 | 113.22 | 112.84 | 361.17 | 113.55 | 113.50 | 4 |
| 56.5 | 3 | 112.6 | 80 | 3.09 | 53.63 | 5.00 | 117.69 | 113.25 | 112.86 | 117.77 | 113.70 | 272.99 | 4 |
| 56.5 | 3 | 356 | 80 | 3.19 | 54.79 | 5.00 | 349.76 | 113.32 | 112.85 | 361.22 | 115.24 | 113.59 | 4 |

### Error against application echo

Absolute difference between the time-median TCP p50 and the independent median interactive echo for the same trial, in milliseconds. The estimates are computed on paired trials.

| Old RTT | Trials | All median error | Recent median error | Recent closer |
|---|---:|---:|---:|---:|
| 112.6 | 48 | 4.89 | 0.59 | 39 |
| 356 | 48 | 233.19 | 0.66 | 48 |

## Monitor decisions

A and B evaluate the same four ticks with the last three used for decisions. A sees three monitor identities and the other service. B also sees recent verified traffic from two user accounts, simulated by the test fixture. An additional account stays hidden from both methods. No policy can trigger a real restart. These experimental rules run independently of the shipping app. [Decision records](health.csv).

Blind cuts all three monitor paths, no_app adds unavailable user evidence, silent has silent apps with working monitors. One_user cuts a single application. All_users also blocks the held-out client. Link cuts both services. Stopped suspends just the target process. Counts in each decision column are outcomes out of eight trials.

| Scenario | A | B | Held-out OK /32 | Peer OK /32 | Observer OK /96 |
|---|---:|---:|---:|---:|---:|
| ok | ok (8) | ok (8) | 32 | 32 | 96 |
| silent | ok (8) | no_recent_payload (8) | 32 | 32 | 96 |
| blind | alarm (8) | observer_fault (8) | 32 | 32 | 0 |
| no_app | alarm (8) | unknown (8) | 32 | 32 | 0 |
| one_user | ok (8) | partial (8) | 32 | 32 | 96 |
| all_users | ok (8) | unavailable (8) | 0 | 32 | 96 |
| link | unknown (8) | unavailable (8) | 0 | 0 | 0 |
| stopped | alarm (8) | unavailable (8) | 0 | 32 | 0 |

## Recovery and failed process control

Mixed sessions with 2 or 20 clients. Outages discard traffic both ways. The clock starts at restoration. The failed-process control stops the test clients while leaving both servers running. In that case the clock starts after the negative check. Retain opens a new stream on the same process and falls back to cold restart if the group fails its three-second trial. Cold discards all existing streams immediately. Detection and app retry schedules are outside this comparison. See [every account](recovery.csv).

| Down s | Arm | Transport | Accounts | Final OK | On fallback | Previous stream OK | Median ms | p95 ms | Max ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| All outages | retain | Both | 264 | 264 | 0 | 220 | 345.64 | 353.12 | 358.55 |
| All outages | retain | REALITY | 132 | 132 | 0 | 132 | 347.80 | 353.51 | 357.20 |
| All outages | retain | Hysteria 2 | 132 | 132 | 0 | 88 | 122.40 | 352.41 | 358.55 |
| All outages | cold | Both | 264 | 264 | 0 | — | 642.87 | 759.77 | 789.57 |
| All outages | cold | REALITY | 132 | 132 | 0 | — | 641.86 | 760.12 | 789.57 |
| All outages | cold | Hysteria 2 | 132 | 132 | 0 | — | 644.12 | 758.46 | 764.08 |
| 5 | retain | Both | 88 | 88 | 0 | 88 | 233.69 | 351.63 | 353.51 |
| 5 | retain | REALITY | 44 | 44 | 0 | 44 | 348.29 | 352.82 | 353.51 |
| 5 | retain | Hysteria 2 | 44 | 44 | 0 | 44 | 120.19 | 124.29 | 125.93 |
| 5 | cold | Both | 88 | 88 | 0 | — | 635.08 | 762.13 | 768.84 |
| 5 | cold | REALITY | 44 | 44 | 0 | — | 635.08 | 761.42 | 768.84 |
| 5 | cold | Hysteria 2 | 44 | 44 | 0 | — | 636.85 | 763.00 | 764.08 |
| 15 | retain | Both | 88 | 88 | 0 | 88 | 233.87 | 351.25 | 353.87 |
| 15 | retain | REALITY | 44 | 44 | 0 | 44 | 347.15 | 353.12 | 353.87 |
| 15 | retain | Hysteria 2 | 44 | 44 | 0 | 44 | 120.43 | 126.21 | 126.28 |
| 15 | cold | Both | 88 | 88 | 0 | — | 642.08 | 758.46 | 789.57 |
| 15 | cold | REALITY | 44 | 44 | 0 | — | 638.24 | 757.98 | 789.57 |
| 15 | cold | Hysteria 2 | 44 | 44 | 0 | — | 642.86 | 758.46 | 762.89 |
| 60 | retain | Both | 88 | 88 | 0 | 44 | 348.17 | 355.42 | 358.55 |
| 60 | retain | REALITY | 44 | 44 | 0 | 44 | 348.74 | 356.89 | 357.20 |
| 60 | retain | Hysteria 2 | 44 | 44 | 0 | 0 | 347.99 | 354.94 | 358.55 |
| 60 | cold | Both | 88 | 88 | 0 | — | 651.34 | 759.70 | 768.44 |
| 60 | cold | REALITY | 44 | 44 | 0 | — | 649.65 | 760.12 | 768.44 |
| 60 | cold | Hysteria 2 | 44 | 44 | 0 | — | 651.34 | 750.55 | 760.77 |
| Dead process | retain | Both | 88 | 88 | 88 | 0 | 3641.41 | 3743.70 | 3750.05 |
| Dead process | retain | REALITY | 44 | 44 | 44 | 0 | 3674.23 | 3745.32 | 3749.34 |
| Dead process | retain | Hysteria 2 | 44 | 44 | 44 | 0 | 3638.93 | 3743.09 | 3750.05 |
| Dead process | cold | Both | 88 | 88 | 0 | — | 629.40 | 730.87 | 733.79 |
| Dead process | cold | REALITY | 44 | 44 | 0 | — | 631.21 | 728.99 | 730.87 |
| Dead process | cold | Hysteria 2 | 44 | 44 | 0 | — | 628.47 | 733.51 | 733.79 |

## CI evidence

- [calibration · 1 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51926900898) · [source d53475587](https://github.com/kittawat-thongpud/personal-vpn-server/tree/d5347558759da0080aa687d4a52ec352b448a3f3)
- [udp · 30 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51927340235) · [source c7f5f8756](https://github.com/kittawat-thongpud/personal-vpn-server/tree/c7f5f8756fd195cb7df45ade05a3039c29c02268)
- [cross · 5 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51928283579) · [source b45ff7a54](https://github.com/kittawat-thongpud/personal-vpn-server/tree/b45ff7a54a31ccb66fd6a921c7ca943abbffe338)
- [tcp · 12 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51927504320) · [source 4869840cd](https://github.com/kittawat-thongpud/personal-vpn-server/tree/4869840cd7a307890d07b95c499844d6602cf609)
- [health · 8 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51927253389) · [source 962ce29d5](https://github.com/kittawat-thongpud/personal-vpn-server/tree/962ce29d58b56a2b9e17c42f00ed4a49202237ae)
- [recovery · 4 jobs](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51926965532) · [source be214cca8](https://github.com/kittawat-thongpud/personal-vpn-server/tree/be214cca86b1f2db843edd911867c4e1f2f6eaa1)

### Pilot exclusions

- [Privileged run](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51926625743) allowed QUIC to exceed the target ceiling. Its successful status did not validate the field baseline. [Dropping capabilities](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51926785498) then exposed an executable access problem. The accepted calibration uses private executable copies and verifies kernel budgets.
- [First UDP pilot](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51927091805) refused to allocate ports after adding the delay interfaces. [Second pilot](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51927151526) isolated port ranges earlier and exposed client relay drops. The main experiment uses the pinned Linux sing-box transport and retains relay and reader counters. Both pilots are outside the measurements.

### Offline replay

From the repository root, regenerate the tables, CSV files and archives with Python 3.12 or newer. The replay checks revisions, matrix dimensions, measured buffer sizes, load counts, outage controls and pairing.

```bash
python tests/phase4_report.py docs/benchmarks/phase4-103 .cache/phase4-replay
```

### Metrics archives

Each compressed JSON object is keyed by the original artifact name. Hashes identify the files produced by this replay. Compression libraries can produce different byte streams for identical JSON.

- [calibration.json.gz](calibration.json.gz) · SHA-256 `6f4e31da79f64b24027679b2a4127c614c384116e778f95deef85c55d29395fb`
- [udp.json.gz](udp.json.gz) · SHA-256 `3f4977dbb472ee0543cc8e0b7b67a4f118e05d977b7effa9dcf815ebf97ebbb8`
- [cross.json.gz](cross.json.gz) · SHA-256 `2eaa642b25fa68d46d3800f3eda5ede1271662b315b5452525b8430bdc1db0c5`
- [tcp.json.gz](tcp.json.gz) · SHA-256 `aa7cf71256d649fd555db028843f4d0b77a3b6c2f16072bb715269cc99bb379c`
- [health.json.gz](health.json.gz) · SHA-256 `3a2ae5e83839ad54ca18e359ff2a7305e197fd48f2ddfcf2c956ae83113db9ca`
- [recovery.json.gz](recovery.json.gz) · SHA-256 `242278573d5c9c6c600dd0ededd05703d2e1b49c25e069ec17b4014940a433f9`
- [cross.csv](cross.csv) · SHA-256 `19594bbf7ce55ff72ae1a07fbf2ac378c241ba8d45e4cb77c91d4f9f15edd849`
- [health.csv](health.csv) · SHA-256 `82ebc6529bc8859199f5f4abec659478bc0c756872fc1085d32bbe15a5edf243`
- [recovery.csv](recovery.csv) · SHA-256 `61f1d948435ce5584169e547a2e78cc4c06dc7ae439a2ece20e9bb1491261ad3`
- [tcp.csv](tcp.csv) · SHA-256 `f6fb946427f77214a074594b44171a2c74ec8fda82873527f7da7a453933fb06`
- [udp.csv](udp.csv) · SHA-256 `c0b291193be0d60911e10731e531300ee7a3f4c26938484587196994329900a0`
