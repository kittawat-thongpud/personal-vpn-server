# Phase 5 · reproducible measurements

[Decision](README.md) · [Phase 4 measurement controls](../phase4-103/MEASUREMENTS.md)

Each Ubuntu job confines the two server processes to one logical CPU and 1 GiB combined. The clients and OS are outside that cap. BBR, FQ-CoDel and 56.3 ms per direction reproduce the Phase 4 fixture. All users and endpoints are disposable. The measurements contain no production traffic.

| Scope | GitHub Actions | Revision |
|---|---:|---:|
| pilot | [51935219379](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51935219379) | [96e58dbf7478130430d90ba7add81e2631fdb89d](https://github.com/kittawat-thongpud/personal-vpn-server/commit/96e58dbf7478130430d90ba7add81e2631fdb89d) |
| grid | [51936022523](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51936022523) | [dc0e61ebea6d81c8a4aaef97f0d33c46fef3fa90](https://github.com/kittawat-thongpud/personal-vpn-server/commit/dc0e61ebea6d81c8a4aaef97f0d33c46fef3fa90) |
| systems | [51937230457](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51937230457) | [d2450b9f47642dd9bc19606a60c54f330a247d95](https://github.com/kittawat-thongpud/personal-vpn-server/commit/d2450b9f47642dd9bc19606a60c54f330a247d95) |
| clients | [51938001795](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51938001795) | [ce3bfc138b00437ecafb925532f89d21ec2f0249](https://github.com/kittawat-thongpud/personal-vpn-server/commit/ce3bfc138b00437ecafb925532f89d21ec2f0249) |

## Offline replay

Run from the repository root with Python 3.12 or later. The second argument must be a separate directory. Compare the CSV files and decoded JSON when compression libraries differ.

    python tests/phase5_report.py docs/benchmarks/phase5-103 .cache/phase5-replay

Measured Hysteria executable SHA-256 values, identical across all three server runs.

- Stock `907ba8c9693edb104b20582681fb7dc15639d5b64a9cbb616a7b539190a86691`
- Rebuilt `842772fee2dfa385c8e7f8cd7cd22cfccbcd5e39e1bc98e0e9c64bea72bf1c1e`

- [pilot.json.gz](pilot.json.gz) · SHA-256 `9c0b9148f607b6956e63ba696136379b6600688762a94893fbe749494cfc4b9d`
- [grid.json.gz](grid.json.gz) · SHA-256 `bbe2c36934b942796c8a387546f5f418872234ffa5269f4b1ffdc20eeb1fd1f6`
- [systems.json.gz](systems.json.gz) · SHA-256 `0b30b3ea1cc11df5bad8d4b667714a68e215a2fcc71d094e1e024c560f775771`

## Historical Phase 4 calibration

Listener sizes are kernel-reported bytes. The last two columns include opening a new authenticated application stream. The calibration used native clients. The primary tests use the pinned Linux sing-box transport.

| Receive ceiling | Listener rb | Listener tb | REALITY ms | Hysteria ms |
|---|---:|---:|---:|---:|
| 212992 | 425984 | 425984 | 339.873 | 225.847 |
| 1048576 | 2097152 | 425984 | 339.655 | 225.87 |
| 2097152 | 4194304 | 425984 | 339.782 | 225.849 |
| 4194304 | 8388608 | 425984 | 339.638 | 225.938 |
| 8388608 | 16777216 | 425984 | 339.69 | 225.975 |

## Calibration

Kernel readback on each arm. All 925 measured windows repeat the receive checks. The pilot stays outside those totals.

| Arm | Listener bytes | Forward bytes | Delivered | Offered |
|---|---:|---:|---:|---:|
| stock | 425984 | 212992 | 1212 | 1212 |
| rebuilt | 425984 | 212992 | 1212 | 1212 |
| forward | 425984 | 1048576 | 1212 | 1212 |
| listener | 2097152 | 212992 | 1212 | 1212 |
| both | 2097152 | 1048576 | 1212 | 1212 |


## Hysteria 2

Each row pools five 6 s offers. The same runner rotates the order of the five current arms. Historical Phase 4 controls ran separately. The fixed aggregate rate is shared equally by the listed accounts. Front means upstream into the shared encrypted listener. Forward and cross mean downstream into separate forwarding sockets. Cross repeats the field-rate sensitivity test.

Stock is the original binary. Rebuilt uses the staging build with its profile unset. Forward and listener change only their named socket sizes. Both enables both changes. [Window data](udp.csv) · [Grouped metrics](udp-summary.csv).
[All Phase 4 socket sizes alongside the scoped arms](udp-budgets.csv). This index includes every prior 208 KiB to 8 MiB load and crossed ceiling/default control. Rows for Phase 4 come from its archives. Only the five Phase 5 arms were measured again.

### Missing frames (%)

Percentiles use the median across five per-window p95s. Delay includes delivered frames only. Variation requires adjacent delivered frames. Worst delivery is the minimum across users and repeats.

| Path | Users | Mbps | Group ms | P4 | Stock | Rebuilt | Forward | Listener | Both |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cross | 1 | 56.5 | 40 | 39.634 | 40.284 | 40.615 | 7.197 | 41.389 | 7.177 |
| cross | 1 | 2.47 | 250 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| cross | 1 | 3.54 | 250 | 0.904 | 1.168 | 0.783 | 0.000 | 1.476 | 0.000 |
| cross | 1 | 4.85 | 250 | 13.555 | 15.540 | 17.800 | 0.000 | 15.826 | 0.000 |
| cross | 1 | 2.47 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| cross | 1 | 3.54 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| cross | 1 | 4.85 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| forward | 1 | 56.5 | 40 | 41.594 | 38.546 | 38.973 | 7.163 | 37.714 | 7.106 |
| forward | 1 | 4.85 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| forward | 1 | 56.5 | 0 | 7.135 | 7.243 | 7.217 | 6.568 | 7.224 | 6.524 |
| forward | 1 | 4.85 | 250 | 15.381 | 13.451 | 13.022 | 0.000 | 13.517 | 0.000 |
| forward | 1 | 56.5 | 140 | 85.770 | 85.177 | 85.255 | 43.740 | 85.448 | 43.626 |
| forward | 5 | 56.5 | 40 | 2.437 | 2.347 | 2.334 | 0.000 | 2.396 | 0.000 |
| forward | 5 | 4.85 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| forward | 5 | 56.5 | 0 | 1.920 | 1.890 | 1.867 | 0.000 | 1.866 | 0.000 |
| forward | 5 | 4.85 | 250 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| forward | 5 | 56.5 | 140 | 23.450 | 25.027 | 23.154 | 0.222 | 24.119 | 0.353 |
| forward | 20 | 56.5 | 40 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| forward | 20 | 4.85 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| forward | 20 | 56.5 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| forward | 20 | 4.85 | 250 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| forward | 20 | 56.5 | 140 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| front | 1 | 56.5 | 40 | 58.405 | 58.642 | 58.560 | 58.682 | 58.620 | 58.629 |
| front | 1 | 4.85 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| front | 1 | 56.5 | 0 | 7.334 | 7.328 | 7.319 | 7.320 | 7.326 | 7.314 |
| front | 1 | 4.85 | 250 | 66.351 | 61.353 | 60.258 | 56.558 | 61.342 | 60.099 |
| front | 1 | 56.5 | 140 | 87.795 | 87.881 | 88.057 | 88.211 | 87.857 | 88.100 |
| front | 5 | 56.5 | 40 | 12.583 | 7.016 | 6.592 | 6.526 | 3.653 | 3.705 |
| front | 5 | 4.85 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| front | 5 | 56.5 | 0 | 2.009 | 2.013 | 2.003 | 2.006 | 2.005 | 2.004 |
| front | 5 | 4.85 | 250 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| front | 5 | 56.5 | 140 | 60.174 | 51.683 | 51.022 | 53.279 | 43.514 | 43.490 |
| front | 20 | 56.5 | 40 | 9.522 | 3.907 | 4.177 | 3.822 | 0.000 | 0.000 |
| front | 20 | 4.85 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| front | 20 | 56.5 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| front | 20 | 4.85 | 250 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| front | 20 | 56.5 | 140 | 43.640 | 34.928 | 33.505 | 33.748 | 0.497 | 0.600 |

### One-way delay p95 (ms)

Percentiles use the median across five per-window p95s. Delay includes delivered frames only. Variation requires adjacent delivered frames. Worst delivery is the minimum across users and repeats.

| Path | Users | Mbps | Group ms | P4 | Stock | Rebuilt | Forward | Listener | Both |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cross | 1 | 56.5 | 40 | 65.398 | 65.996 | 65.981 | 68.124 | 65.922 | 67.833 |
| cross | 1 | 2.47 | 250 | 137.896 | 138.035 | 141.687 | 138.976 | 138.317 | 141.141 |
| cross | 1 | 3.54 | 250 | 103.257 | 107.154 | 107.533 | 106.101 | 106.646 | 107.074 |
| cross | 1 | 4.85 | 250 | 133.038 | 135.682 | 139.553 | 158.429 | 138.803 | 155.145 |
| cross | 1 | 2.47 | 0 | 56.486 | 56.708 | 56.743 | 56.677 | 56.682 | 56.650 |
| cross | 1 | 3.54 | 0 | 56.526 | 56.683 | 56.663 | 56.640 | 56.651 | 56.649 |
| cross | 1 | 4.85 | 0 | 56.747 | 56.669 | 56.675 | 56.702 | 56.675 | 56.661 |
| forward | 1 | 56.5 | 40 | 65.725 | 65.076 | 65.133 | 67.230 | 64.998 | 68.528 |
| forward | 1 | 4.85 | 0 | 56.692 | 56.706 | 56.572 | 56.692 | 56.689 | 56.624 |
| forward | 1 | 56.5 | 0 | 56.642 | 56.576 | 56.561 | 77.061 | 56.601 | 78.452 |
| forward | 1 | 4.85 | 250 | 133.557 | 135.279 | 150.715 | 155.642 | 144.536 | 159.733 |
| forward | 1 | 56.5 | 140 | 86.856 | 85.050 | 85.619 | 85.705 | 85.298 | 84.953 |
| forward | 5 | 56.5 | 40 | 74.682 | 75.777 | 77.070 | 194.305 | 73.285 | 195.150 |
| forward | 5 | 4.85 | 0 | 56.491 | 56.476 | 56.467 | 56.465 | 56.473 | 56.487 |
| forward | 5 | 56.5 | 0 | 82.390 | 83.117 | 83.163 | 175.204 | 83.364 | 175.794 |
| forward | 5 | 4.85 | 250 | 90.489 | 89.025 | 87.498 | 90.969 | 89.777 | 90.113 |
| forward | 5 | 56.5 | 140 | 84.729 | 85.094 | 84.756 | 236.667 | 84.286 | 237.553 |
| forward | 20 | 56.5 | 40 | 60.068 | 59.135 | 59.223 | 58.983 | 59.272 | 59.087 |
| forward | 20 | 4.85 | 0 | 56.492 | 56.447 | 56.438 | 56.435 | 56.439 | 56.447 |
| forward | 20 | 56.5 | 0 | 56.482 | 56.428 | 56.428 | 56.428 | 56.428 | 56.429 |
| forward | 20 | 4.85 | 250 | 58.997 | 58.305 | 58.540 | 58.380 | 58.326 | 58.635 |
| forward | 20 | 56.5 | 140 | 75.599 | 76.027 | 75.923 | 76.084 | 77.001 | 76.424 |
| front | 1 | 56.5 | 40 | 118.135 | 119.141 | 118.336 | 118.130 | 116.286 | 118.457 |
| front | 1 | 4.85 | 0 | 58.094 | 58.066 | 57.325 | 58.309 | 57.943 | 57.351 |
| front | 1 | 56.5 | 0 | 56.661 | 56.543 | 56.527 | 56.542 | 56.554 | 56.548 |
| front | 1 | 4.85 | 250 | 1066.104 | 1064.535 | 1063.373 | 760.340 | 1065.513 | 1063.431 |
| front | 1 | 56.5 | 140 | 323.955 | 324.378 | 326.968 | 328.948 | 321.188 | 317.476 |
| front | 5 | 56.5 | 40 | 142.834 | 138.587 | 136.330 | 135.187 | 133.460 | 131.949 |
| front | 5 | 4.85 | 0 | 56.537 | 56.474 | 56.494 | 56.481 | 56.476 | 56.475 |
| front | 5 | 56.5 | 0 | 82.988 | 82.911 | 82.962 | 82.849 | 83.157 | 83.039 |
| front | 5 | 4.85 | 250 | 295.437 | 295.915 | 295.818 | 295.818 | 295.767 | 295.953 |
| front | 5 | 56.5 | 140 | 413.389 | 372.162 | 382.223 | 382.718 | 347.750 | 347.277 |
| front | 20 | 56.5 | 40 | 97.648 | 97.673 | 97.652 | 97.625 | 97.643 | 97.655 |
| front | 20 | 4.85 | 0 | 56.498 | 56.495 | 56.480 | 56.481 | 56.485 | 56.478 |
| front | 20 | 56.5 | 0 | 56.479 | 56.472 | 56.473 | 56.473 | 56.471 | 56.474 |
| front | 20 | 4.85 | 250 | 295.733 | 295.728 | 295.779 | 295.848 | 295.773 | 295.752 |
| front | 20 | 56.5 | 140 | 796.107 | 622.875 | 673.510 | 678.605 | 326.591 | 323.086 |

### Adjacent delay variation p95 (ms)

Percentiles use the median across five per-window p95s. Delay includes delivered frames only. Variation requires adjacent delivered frames. Worst delivery is the minimum across users and repeats.

| Path | Users | Mbps | Group ms | P4 | Stock | Rebuilt | Forward | Listener | Both |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cross | 1 | 56.5 | 40 | 0.920 | 1.029 | 1.026 | 0.131 | 1.030 | 0.119 |
| cross | 1 | 2.47 | 250 | 2.155 | 2.220 | 2.176 | 2.231 | 2.250 | 2.280 |
| cross | 1 | 3.54 | 250 | 1.135 | 1.097 | 1.127 | 1.123 | 1.142 | 1.100 |
| cross | 1 | 4.85 | 250 | 1.102 | 1.092 | 1.099 | 1.099 | 1.091 | 1.094 |
| cross | 1 | 2.47 | 0 | 0.048 | 0.320 | 0.343 | 0.280 | 0.292 | 0.245 |
| cross | 1 | 3.54 | 0 | 0.079 | 0.283 | 0.240 | 0.232 | 0.259 | 0.247 |
| cross | 1 | 4.85 | 0 | 0.235 | 0.250 | 0.254 | 0.266 | 0.273 | 0.247 |
| forward | 1 | 56.5 | 40 | 1.009 | 0.760 | 0.748 | 0.185 | 0.712 | 0.152 |
| forward | 1 | 4.85 | 0 | 0.106 | 0.090 | 0.066 | 0.098 | 0.084 | 0.066 |
| forward | 1 | 56.5 | 0 | 0.129 | 0.118 | 0.116 | 0.135 | 0.119 | 0.134 |
| forward | 1 | 4.85 | 250 | 1.100 | 1.097 | 1.093 | 1.090 | 1.092 | 1.090 |
| forward | 1 | 56.5 | 140 | 1.087 | 1.083 | 1.081 | 0.974 | 1.084 | 0.969 |
| forward | 5 | 56.5 | 40 | 1.292 | 1.313 | 1.293 | 0.948 | 1.325 | 0.978 |
| forward | 5 | 4.85 | 0 | 0.051 | 0.051 | 0.042 | 0.043 | 0.047 | 0.046 |
| forward | 5 | 56.5 | 0 | 0.602 | 0.612 | 0.626 | 0.701 | 0.650 | 0.700 |
| forward | 5 | 4.85 | 250 | 4.006 | 4.188 | 4.139 | 4.236 | 4.104 | 4.095 |
| forward | 5 | 56.5 | 140 | 1.288 | 1.297 | 1.312 | 1.133 | 1.300 | 1.129 |
| forward | 20 | 56.5 | 40 | 1.683 | 1.339 | 1.361 | 1.336 | 1.325 | 1.267 |
| forward | 20 | 4.85 | 0 | 0.040 | 0.043 | 0.038 | 0.038 | 0.037 | 0.036 |
| forward | 20 | 56.5 | 0 | 0.082 | 0.053 | 0.053 | 0.057 | 0.053 | 0.062 |
| forward | 20 | 4.85 | 250 | 1.382 | 1.012 | 1.092 | 1.046 | 1.092 | 1.135 |
| forward | 20 | 56.5 | 140 | 2.437 | 2.113 | 2.112 | 2.119 | 2.077 | 2.111 |
| front | 1 | 56.5 | 40 | 0.165 | 0.161 | 0.160 | 0.161 | 0.160 | 0.162 |
| front | 1 | 4.85 | 0 | 0.103 | 0.132 | 0.205 | 0.143 | 0.193 | 0.188 |
| front | 1 | 56.5 | 0 | 0.123 | 0.115 | 0.113 | 0.114 | 0.120 | 0.118 |
| front | 1 | 4.85 | 250 | 1.648 | 1.649 | 1.650 | 1.648 | 1.649 | 1.649 |
| front | 1 | 56.5 | 140 | 0.145 | 0.143 | 0.146 | 0.148 | 0.145 | 0.145 |
| front | 5 | 56.5 | 40 | 0.734 | 0.733 | 0.733 | 0.732 | 0.734 | 0.733 |
| front | 5 | 4.85 | 0 | 0.053 | 0.041 | 0.047 | 0.042 | 0.040 | 0.045 |
| front | 5 | 56.5 | 0 | 0.648 | 0.646 | 0.660 | 0.654 | 0.652 | 0.655 |
| front | 5 | 4.85 | 250 | 8.259 | 8.255 | 8.254 | 8.256 | 8.254 | 8.257 |
| front | 5 | 56.5 | 140 | 0.729 | 0.725 | 0.726 | 0.732 | 0.730 | 0.729 |
| front | 20 | 56.5 | 40 | 3.007 | 35.002 | 34.349 | 33.636 | 36.297 | 36.333 |
| front | 20 | 4.85 | 0 | 0.045 | 0.052 | 0.062 | 0.048 | 0.047 | 0.045 |
| front | 20 | 56.5 | 0 | 0.174 | 0.083 | 0.083 | 0.105 | 0.093 | 0.143 |
| front | 20 | 4.85 | 250 | 217.423 | 217.401 | 217.419 | 217.393 | 217.403 | 217.359 |
| front | 20 | 56.5 | 140 | 2.861 | 2.862 | 2.857 | 2.859 | 2.860 | 2.852 |

### Interactive echo p95 (ms)

Percentiles use the median across five per-window p95s. Delay includes delivered frames only. Variation requires adjacent delivered frames. Worst delivery is the minimum across users and repeats.

| Path | Users | Mbps | Group ms | P4 | Stock | Rebuilt | Forward | Listener | Both |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cross | 1 | 56.5 | 40 | 125.508 | 128.987 | 129.772 | 119.707 | 129.247 | 125.569 |
| cross | 1 | 2.47 | 250 | 121.932 | 126.715 | 125.867 | 125.950 | 122.712 | 122.657 |
| cross | 1 | 3.54 | 250 | 118.939 | 126.822 | 128.976 | 123.084 | 118.552 | 122.720 |
| cross | 1 | 4.85 | 250 | 122.243 | 122.031 | 119.255 | 125.950 | 122.641 | 118.670 |
| cross | 1 | 2.47 | 0 | 114.010 | 114.101 | 114.016 | 114.100 | 114.364 | 113.940 |
| cross | 1 | 3.54 | 0 | 114.055 | 114.135 | 113.950 | 114.010 | 114.027 | 113.900 |
| cross | 1 | 4.85 | 0 | 125.948 | 122.051 | 118.412 | 118.396 | 118.492 | 118.481 |
| forward | 1 | 56.5 | 40 | 121.860 | 122.725 | 122.602 | 128.948 | 119.932 | 129.415 |
| forward | 1 | 4.85 | 0 | 121.685 | 118.382 | 125.702 | 122.263 | 125.601 | 118.985 |
| forward | 1 | 56.5 | 0 | 126.247 | 119.413 | 123.007 | 125.803 | 119.109 | 125.156 |
| forward | 1 | 4.85 | 250 | 123.019 | 125.572 | 125.539 | 125.667 | 125.357 | 122.581 |
| forward | 1 | 56.5 | 140 | 118.612 | 122.538 | 128.966 | 125.900 | 122.662 | 125.648 |
| forward | 5 | 56.5 | 40 | 125.251 | 122.548 | 125.454 | 125.355 | 122.431 | 122.884 |
| forward | 5 | 4.85 | 0 | 114.200 | 114.060 | 114.028 | 113.975 | 114.142 | 114.047 |
| forward | 5 | 56.5 | 0 | 122.624 | 118.974 | 125.990 | 122.098 | 125.720 | 122.218 |
| forward | 5 | 4.85 | 250 | 124.871 | 124.294 | 127.413 | 124.853 | 124.939 | 122.485 |
| forward | 5 | 56.5 | 140 | 119.231 | 122.371 | 122.149 | 125.497 | 122.601 | 125.947 |
| forward | 20 | 56.5 | 40 | 114.967 | 115.470 | 115.193 | 115.832 | 115.091 | 115.003 |
| forward | 20 | 4.85 | 0 | 114.015 | 113.967 | 113.890 | 114.273 | 113.923 | 113.883 |
| forward | 20 | 56.5 | 0 | 118.610 | 116.122 | 116.662 | 117.362 | 116.639 | 117.000 |
| forward | 20 | 4.85 | 250 | 116.166 | 114.621 | 114.973 | 114.965 | 115.273 | 115.343 |
| forward | 20 | 56.5 | 140 | 122.642 | 126.365 | 123.332 | 122.359 | 129.812 | 122.719 |
| front | 1 | 56.5 | 40 | 154.021 | 154.654 | 152.096 | 276.307 | 139.466 | 144.930 |
| front | 1 | 4.85 | 0 | 113.847 | 114.121 | 113.835 | 113.881 | 114.144 | 113.793 |
| front | 1 | 56.5 | 0 | 114.532 | 114.157 | 114.154 | 114.362 | 114.068 | 114.184 |
| front | 1 | 4.85 | 250 | 414.006 | 406.608 | 406.063 | 406.132 | 406.570 | 406.818 |
| front | 1 | 56.5 | 140 | 252.740 | 253.914 | 253.126 | 249.075 | 252.670 | 252.831 |
| front | 5 | 56.5 | 40 | 155.259 | 155.711 | 156.344 | 157.619 | 156.157 | 155.917 |
| front | 5 | 4.85 | 0 | 114.053 | 113.982 | 113.904 | 113.944 | 113.906 | 113.888 |
| front | 5 | 56.5 | 0 | 114.455 | 114.697 | 114.877 | 114.811 | 115.266 | 115.019 |
| front | 5 | 4.85 | 250 | 220.731 | 228.577 | 225.104 | 229.593 | 227.951 | 226.992 |
| front | 5 | 56.5 | 140 | 330.621 | 257.533 | 272.736 | 258.279 | 259.564 | 261.443 |
| front | 20 | 56.5 | 40 | 284.716 | 158.783 | 159.201 | 159.775 | 159.084 | 158.938 |
| front | 20 | 4.85 | 0 | 114.050 | 114.114 | 113.886 | 113.917 | 113.943 | 113.859 |
| front | 20 | 56.5 | 0 | 114.610 | 114.476 | 114.550 | 114.488 | 114.441 | 115.312 |
| front | 20 | 4.85 | 250 | 211.390 | 218.263 | 215.018 | 213.194 | 216.918 | 216.560 |
| front | 20 | 56.5 | 140 | 552.704 | 291.201 | 419.010 | 441.239 | 263.915 | 259.902 |

### Lowest per-user delivery (%)

Percentiles use the median across five per-window p95s. Delay includes delivered frames only. Variation requires adjacent delivered frames. Worst delivery is the minimum across users and repeats.

| Path | Users | Mbps | Group ms | P4 | Stock | Rebuilt | Forward | Listener | Both |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cross | 1 | 56.5 | 40 | 54.943 | 54.983 | 54.586 | 92.734 | 55.233 | 92.564 |
| cross | 1 | 2.47 | 250 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| cross | 1 | 3.54 | 250 | 95.480 | 96.648 | 97.363 | 100.000 | 96.610 | 100.000 |
| cross | 1 | 4.85 | 250 | 79.929 | 77.811 | 77.591 | 100.000 | 77.261 | 100.000 |
| cross | 1 | 2.47 | 0 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| cross | 1 | 3.54 | 0 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| cross | 1 | 4.85 | 0 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| forward | 1 | 56.5 | 40 | 54.973 | 54.563 | 54.983 | 92.826 | 54.671 | 92.826 |
| forward | 1 | 4.85 | 0 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| forward | 1 | 56.5 | 0 | 92.824 | 92.694 | 92.724 | 93.369 | 92.734 | 93.392 |
| forward | 1 | 4.85 | 250 | 79.214 | 79.681 | 78.884 | 100.000 | 78.966 | 100.000 |
| forward | 1 | 56.5 | 140 | 13.789 | 13.588 | 13.952 | 53.520 | 13.676 | 52.040 |
| forward | 5 | 56.5 | 40 | 97.416 | 97.451 | 97.475 | 100.000 | 97.475 | 100.000 |
| forward | 5 | 4.85 | 0 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| forward | 5 | 56.5 | 0 | 97.982 | 98.053 | 98.077 | 100.000 | 98.077 | 100.000 |
| forward | 5 | 4.85 | 250 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| forward | 5 | 56.5 | 140 | 70.785 | 70.608 | 72.861 | 99.434 | 71.752 | 99.103 |
| forward | 20 | 56.5 | 40 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| forward | 20 | 4.85 | 0 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| forward | 20 | 56.5 | 0 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| forward | 20 | 4.85 | 250 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| forward | 20 | 56.5 | 140 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| front | 1 | 56.5 | 40 | 41.451 | 41.036 | 41.008 | 40.819 | 41.029 | 41.022 |
| front | 1 | 4.85 | 0 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| front | 1 | 56.5 | 0 | 92.625 | 92.668 | 92.673 | 92.649 | 92.654 | 92.673 |
| front | 1 | 4.85 | 250 | 30.492 | 31.564 | 31.070 | 31.537 | 31.537 | 31.537 |
| front | 1 | 56.5 | 140 | 11.865 | 11.823 | 11.552 | 11.094 | 11.726 | 11.486 |
| front | 5 | 56.5 | 40 | 83.316 | 89.274 | 90.985 | 90.136 | 95.965 | 95.988 |
| front | 5 | 4.85 | 0 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| front | 5 | 56.5 | 0 | 97.935 | 97.923 | 97.959 | 97.947 | 97.959 | 97.982 |
| front | 5 | 4.85 | 250 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| front | 5 | 56.5 | 140 | 13.711 | 27.729 | 27.021 | 32.460 | 51.917 | 51.835 |
| front | 20 | 56.5 | 40 | 83.577 | 93.440 | 92.166 | 93.535 | 100.000 | 100.000 |
| front | 20 | 4.85 | 0 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| front | 20 | 56.5 | 0 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| front | 20 | 4.85 | 250 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 | 100.000 |
| front | 20 | 56.5 | 140 | 19.122 | 42.567 | 46.154 | 18.641 | 98.820 | 98.443 |

### Resource and drop accounting

Window-mean CPU is a percent of one core. Peak memory is the highest sampled server cgroup charge in MiB. Counters include packets other than unique application frames.

| Arm | Listener | Forward | Relay | Reader | Queue | Echo /1110 | Max CPU % | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| phase4 | 121609 | 433246 | 361605 | 1862 | 0 | 1110 | 52.10 | 24.12 |
| stock | 100063 | 430265 | 326208 | 1536 | 0 | 1110 | 49.81 | 24.69 |
| rebuilt | 102658 | 428186 | 316106 | 2239 | 0 | 1110 | 49.64 | 25.02 |
| forward | 91135 | 137364 | 335883 | 1470 | 0 | 1110 | 49.37 | 25.15 |
| listener | 668 | 429596 | 255147 | 5128 | 0 | 1110 | 50.22 | 32.75 |
| both | 961 | 136759 | 256571 | 5681 | 0 | 1110 | 49.81 | 30.23 |


## TCP retransmission and recent activity

Twenty authenticated REALITY connections. Four continuously exchange verified data, one carries timed interactive echoes, and fifteen stay open. Idle sessions first used 112.6 ms or 356 ms RTT. All connections then use the 112.6 ms path. A includes every established session. B includes only sockets with send or receive activity in five seconds. These estimates share the exact same socket observations. A separate echo measures application response time. Each estimator gives a smoothed TCP RTT.

Loss is an experimental probability per direction after setup. The simulated 1.1% loss is a sensitivity point and cannot be equated to the observed ratio of retransmissions to segments. Out and retrans refer to server-side sockets that survived the measurement. A session count covers four repeats. RTT columns show medians over time, then trials. Echo p95 shows the median per-trial p95. [Window data](tcp.csv).

| Offered Mbps | Loss % | Old RTT | Held /80 | Retrans % | Good Mbps | Recent n | All p50 | Recent p50 | Echo p50 | All p95 | Recent p95 | Echo p95 | Echo runs /4 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.05 | 0 | 112.6 | 80 | 0.00 | 1.04 | 5.00 | 117.72 | 119.83 | 112.88 | 119.86 | 119.87 | 113.02 | 4 |
| 1.05 | 0 | 356 | 80 | 0.00 | 1.04 | 5.00 | 345.97 | 119.85 | 112.91 | 361.15 | 119.87 | 112.99 | 4 |
| 1.05 | 0.55 | 112.6 | 80 | 0.53 | 1.04 | 5.00 | 117.72 | 119.78 | 112.90 | 119.85 | 119.97 | 113.01 | 4 |
| 1.05 | 0.55 | 356 | 80 | 0.53 | 1.04 | 5.00 | 349.78 | 119.51 | 112.89 | 361.15 | 119.89 | 113.02 | 4 |
| 1.05 | 1.1 | 112.6 | 80 | 0.87 | 1.04 | 5.00 | 117.71 | 119.61 | 112.87 | 119.78 | 120.08 | 113.12 | 4 |
| 1.05 | 1.1 | 356 | 80 | 1.04 | 1.04 | 5.00 | 345.94 | 117.89 | 112.91 | 361.17 | 119.91 | 113.17 | 4 |
| 1.05 | 3 | 112.6 | 80 | 2.04 | 1.04 | 5.00 | 117.71 | 116.71 | 112.89 | 118.04 | 119.84 | 271.84 | 4 |
| 1.05 | 3 | 356 | 80 | 1.90 | 1.04 | 5.00 | 345.99 | 116.86 | 112.90 | 361.19 | 120.11 | 429.40 | 4 |
| 12.76 | 0 | 112.6 | 80 | 0.00 | 12.64 | 5.00 | 117.69 | 114.23 | 112.83 | 117.75 | 114.97 | 112.91 | 4 |
| 12.76 | 0 | 356 | 80 | 0.00 | 12.64 | 5.00 | 353.53 | 114.15 | 112.83 | 361.20 | 115.00 | 112.93 | 4 |
| 12.76 | 0.55 | 112.6 | 80 | 0.45 | 12.60 | 5.00 | 117.70 | 113.07 | 112.83 | 117.80 | 114.23 | 112.96 | 4 |
| 12.76 | 0.55 | 356 | 80 | 0.41 | 12.57 | 5.00 | 345.92 | 113.35 | 112.82 | 361.18 | 114.67 | 112.89 | 4 |
| 12.76 | 1.1 | 112.6 | 80 | 0.98 | 12.48 | 5.00 | 117.70 | 113.21 | 112.82 | 117.83 | 113.77 | 113.06 | 4 |
| 12.76 | 1.1 | 356 | 80 | 0.94 | 12.14 | 5.00 | 345.92 | 113.13 | 112.82 | 361.16 | 113.51 | 112.96 | 4 |
| 12.76 | 3 | 112.6 | 80 | 2.74 | 12.36 | 5.00 | 117.69 | 113.33 | 112.82 | 117.81 | 114.42 | 271.10 | 4 |
| 12.76 | 3 | 356 | 80 | 2.78 | 12.35 | 5.00 | 349.72 | 113.22 | 112.83 | 361.20 | 113.73 | 271.94 | 4 |
| 56.5 | 0 | 112.6 | 80 | 0.00 | 55.98 | 5.00 | 117.68 | 112.77 | 112.84 | 117.76 | 113.19 | 113.06 | 4 |
| 56.5 | 0 | 356 | 80 | 0.00 | 55.98 | 5.00 | 345.95 | 112.80 | 112.84 | 361.18 | 113.17 | 113.09 | 4 |
| 56.5 | 0.55 | 112.6 | 80 | 0.62 | 55.25 | 5.00 | 117.70 | 113.17 | 112.85 | 117.75 | 113.53 | 113.16 | 4 |
| 56.5 | 0.55 | 356 | 80 | 0.65 | 54.90 | 5.00 | 346.01 | 113.21 | 112.84 | 361.20 | 113.59 | 113.16 | 4 |
| 56.5 | 1.1 | 112.6 | 80 | 1.33 | 54.76 | 5.00 | 117.71 | 113.34 | 112.86 | 117.79 | 113.65 | 113.16 | 4 |
| 56.5 | 1.1 | 356 | 80 | 1.26 | 54.80 | 5.00 | 345.94 | 113.31 | 112.85 | 361.17 | 113.58 | 113.13 | 4 |
| 56.5 | 3 | 112.6 | 80 | 3.08 | 54.12 | 5.00 | 117.71 | 113.26 | 112.84 | 117.85 | 115.00 | 113.52 | 4 |
| 56.5 | 3 | 356 | 80 | 3.14 | 53.85 | 5.00 | 349.76 | 113.26 | 112.88 | 361.18 | 118.16 | 430.23 | 4 |

### Error against application echo

Absolute difference between the time-median TCP p50 and the independent median interactive echo for the same trial, in milliseconds. The estimates are computed on paired trials.

| Old RTT | Trials | All median error | Recent median error | Recent closer |
|---|---:|---:|---:|---:|
| 112.6 | 48 | 4.86 | 0.53 | 36 |
| 356 | 48 | 233.12 | 0.54 | 48 |

[All TCP workloads alongside Phase 4](tcp-comparison.csv). The passive observer reads the same snapshots as the control. Changing the estimator has no effect on the network path.

## Service health

Two protocols × four runs per fault per build. Compare monitor-only with the advisory on the same three most recent ticks of four. Two users provide authenticated results if available. Another user is held out of both decisions. The observer does not initiate probes, change routes or restart services. [Health results](health.csv).

| Fault | Server | Monitor only | Advisory | Held-out /32 | Monitor /96 |
|---|---:|---:|---:|---:|---:|
| ok | phase4 | ok (8) | ok (8) | 32 | 96 |
| ok | stock | ok (8) | ok (8) | 32 | 96 |
| ok | forward | ok (8) | ok (8) | 32 | 96 |
| silent | phase4 | ok (8) | no_recent_payload (8) | 32 | 96 |
| silent | stock | ok (8) | no_recent_payload (8) | 32 | 96 |
| silent | forward | ok (8) | no_recent_payload (8) | 32 | 96 |
| blind | phase4 | alarm (8) | observer_fault (8) | 32 | 0 |
| blind | stock | alarm (8) | observer_fault (8) | 32 | 0 |
| blind | forward | alarm (8) | observer_fault (8) | 32 | 0 |
| no_app | phase4 | alarm (8) | unknown (8) | 32 | 0 |
| no_app | stock | alarm (8) | unknown (8) | 32 | 0 |
| no_app | forward | alarm (8) | unknown (8) | 32 | 0 |
| one_user | phase4 | ok (8) | partial (8) | 32 | 96 |
| one_user | stock | ok (8) | partial (8) | 32 | 96 |
| one_user | forward | ok (8) | partial (8) | 32 | 96 |
| all_users | phase4 | ok (8) | unavailable (8) | 0 | 96 |
| all_users | stock | ok (8) | unavailable (8) | 0 | 96 |
| all_users | forward | ok (8) | unavailable (8) | 0 | 96 |
| link | phase4 | unknown (8) | unavailable (8) | 0 | 0 |
| link | stock | unknown (8) | unavailable (8) | 0 | 0 |
| link | forward | unknown (8) | unavailable (8) | 0 | 0 |
| stopped | phase4 | alarm (8) | unavailable (8) | 0 | 0 |
| stopped | stock | alarm (8) | unavailable (8) | 0 | 0 |
| stopped | forward | alarm (8) | unavailable (8) | 0 | 0 |

## First authenticated response after restoration

The two process controls repeat Phase 4. Retain opens a new stream and falls back to a restart on group failure after a three-second trial. Cold restarts immediately. Smart checks process handles first and skips the trial if any process exited. The stock/forward comparison holds that decision constant. The benchmark uses Linux processes, a known restoration instant and no app backoff. These numbers exclude device timers, link detection and OS capture. [All observations](recovery.csv) · [Per protocol and group size](recovery-summary.csv).

| Server | Policy | Outage s | Success | Median ms | p95 ms |
|---|---:|---:|---:|---:|---:|
| phase4 | retain | 5 | 88/88 | 233.69 | 351.63 |
| phase4 | retain | 15 | 88/88 | 233.87 | 351.25 |
| phase4 | retain | 60 | 88/88 | 348.17 | 355.42 |
| phase4 | retain | dead | 88/88 | 3641.41 | 3743.70 |
| phase4 | retain | all live | 264/264 | 345.64 | 353.12 |
| phase4 | cold | 5 | 88/88 | 635.08 | 762.13 |
| phase4 | cold | 15 | 88/88 | 642.08 | 758.46 |
| phase4 | cold | 60 | 88/88 | 651.34 | 759.70 |
| phase4 | cold | dead | 88/88 | 629.40 | 730.87 |
| phase4 | cold | all live | 264/264 | 642.87 | 759.77 |
| stock | retain | 5 | 88/88 | 232.59 | 349.93 |
| stock | retain | 15 | 88/88 | 232.53 | 349.04 |
| stock | retain | 60 | 88/88 | 346.65 | 353.15 |
| stock | retain | dead | 88/88 | 3581.61 | 3677.97 |
| stock | retain | all live | 264/264 | 345.11 | 350.46 |
| stock | cold | 5 | 88/88 | 598.31 | 695.58 |
| stock | cold | 15 | 88/88 | 602.61 | 690.00 |
| stock | cold | 60 | 88/88 | 591.99 | 680.72 |
| stock | cold | dead | 88/88 | 574.35 | 664.02 |
| stock | cold | all live | 264/264 | 594.96 | 690.05 |
| stock | smart | 5 | 88/88 | 233.16 | 349.52 |
| stock | smart | 15 | 88/88 | 232.41 | 348.76 |
| stock | smart | 60 | 88/88 | 347.26 | 351.82 |
| stock | smart | dead | 88/88 | 583.42 | 674.29 |
| stock | smart | all live | 264/264 | 345.14 | 350.99 |
| forward | smart | 5 | 88/88 | 232.47 | 349.86 |
| forward | smart | 15 | 88/88 | 232.85 | 348.67 |
| forward | smart | 60 | 88/88 | 346.80 | 352.07 |
| forward | smart | dead | 88/88 | 575.09 | 660.01 |
| forward | smart | all live | 264/264 | 344.65 | 350.96 |
