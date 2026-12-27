# Phase 6.4 · Method and evidence

[Results](README.md) · [Balanced fixture](../../../tests/phase64_udp.py) · [Interactive fixture](../../../tests/phase6_contention.py) · [Staging code](../../../server/staging/budget_linux.go)

## Scope

Only GitHub-hosted Ubuntu 24.04 runners carry the load. A fresh loopback network namespace runs the release-pinned Linux sing-box transport, the Hysteria 2.13.0 server, an idle REALITY control and local test destinations. All test accounts are disposable. The server pair shares one pinned CPU and a 1 GiB memory cgroup. Clients use separate CPU affinity. The lab uses a 1,500 byte MTU, disabled segmentation offloads, BBR, FQ-CoDel and two 56.3 ms delay queues for the encrypted path. Traffic does not traverse the Internet. The fixture does not exercise Windows or Android TUN, the app reconnect state machine, or the production VPS.

## Arms

All values are **effective Linux receive limits** read back in KiB. The host default in the lab stays at 208 KiB. The stock listener reaches 416 KiB because QUIC requests a larger buffer and the effective Linux result is twice the clamped request. The production-size forwarding control uses an untouched default socket. With the staging build the fixture raises the ceiling during server setup and flow creation, keeping it identical across control and treatment. Each staging profile pins the listener after QUIC setup. Client setup uses the original ceiling. The mock UDP destinations must read back 208 KiB. No treatment changes the send budget.

| Report arm | Server | Forwarding per socket | Shared listener |
|---|---|---:|---:|
| stock | Released upstream binary | 208 | 416 |
| control | Staging binary, reference sizes | 208 | 416 |
| f512 | Staging | 512 | 416 |
| forward | Staging | 1,024 | 416 |
| l208 | Staging | 208 | 208 |
| l512 | Staging | 208 | 512 |
| l1024 | Staging | 208 | 1,024 |
| listener | Staging | 208 | 2,048 |

The cleanest size comparison is against **control** within the same job. Compare stock against control to gauge the build and setup effect. The experiment does not combine larger forwarding and listener budgets. The two directions represent different workloads and cannot be paired against one another.

## Design

- The balanced grid runs 1, 5, 20 and 45 authenticated users, one UDP flow each. Synthetic payloads of 1,000 bytes are distributed round-robin at a **fixed aggregate** rate for six seconds, followed by a one-second drain. The rates in Mbps and grouping intervals in milliseconds are 2.47, 3.54 and 4.85 each with smooth and 250 ms grouping, 22.8 with 250 ms grouping, and 56.5 with smooth, 40 ms and 140 ms grouping.
- In the uneven-load suite a single transfer runs for 20 seconds, while 16 other accounts each schedule 19 small bidirectional UDP echo checks spread across the window. The heavy stream offers 4.85 Mbps grouped at 250 ms and 28 Mbps smooth or grouped at 40 or 250 ms. Background traffic is additional. These are sensitivity tests. An observed count of open sockets does not identify the number of users or their individual traffic distribution.
- Forwarding measures downstream. Responses from a local destination enter the server's outbound UDP sockets. Listener measures upstream. A netem slot groups encrypted traffic before the shared QUIC port. Grouping by 250 ms is a stress case, distinct from observing network totals at 250 ms resolution. No route, carrier or WAN packet loss is inferred from the synthetic rate.
- Each forwarding scenario uses four jobs, each listener scenario six. Every job runs all relevant arms on the same runner. Each arm occupies every position exactly once for each workload across jobs. Load order alternates. Every window gets a fresh server transport, clients, queues and disjoint port ranges. Setup pilots are excluded. Hosted CPUs vary, so the paired changes and repetition counts are more informative than small differences between run-wide medians.

## Reading the data

- [Windows of measurement](windows.csv) contains one row per trial. [Summary](summary.csv) groups repeats by workload and arm. [Paired comparisons](paired.csv) reports medians of within-job differences, treatment minus reference. Wins, losses and ties use delivered frame counts. A difference between medians can differ from the median paired difference.
- [Historical controls](historical.csv) matches every offer from the [Phase 4 and 5 comparison](../phase5-103/udp-summary.csv) against the new grid by path, rate, grouping and account count. The old crossed controls include repeated offers. The prior variant is 1 MiB forwarding downstream or 2 MiB listener upstream. These runs occurred separately and are contextual controls only.
- `sent`, `got`, `missing` and `miss_pct` count unique end-to-end application frames of the load stream(s). The offer is fixed. Goodput is received payload divided by offer duration, including delivery in the drain. `worst_delivery_pct` is the lowest user delivery fraction observed for the offered load across all repeats. In the uneven suite this describes the single busy flow.
- `f_drops` and `l_drops` are Linux per-socket deltas. Each reading must match the independently parsed fixture counter, role, budget and socket identity. The busy suite records all 17 sockets and the busy forwarding socket separately. Relay, reader and qdisc counters are separate. QUIC may carry control traffic and multiple payloads. Socket drops and missing application frames have different denominators and must never be added.
- Delay is monotonic one-way time for **delivered** payloads. Jitter is absolute delay change between adjacent sequence numbers on the same flow when both arrive. Missing observations stay empty. Summary p50, p95 and p99 are medians of window statistics in ms. Each window's p95/p99 uses nearest rank. A shorter tail with higher loss can reflect selective loss.
- `tcp95` and `tcp99` measure an independent SOCKS TCP open and echo once per second through Hysteria, rotated between accounts. With only 6 or 20 checks per window both can equal the maximum. `post_ok` measures authenticated bidirectional UDP reply within two seconds on the original flow after drain, across all load accounts in the balanced grid or the busy account in the uneven suite. This tests usability after the load, not a service crash or an outage.
- `peer95` and `peer99` are window percentiles for successful small UDP round trips across 16 peers. A timeout halts that peer for the window to avoid stale replies. `peer_n` counts planned slots including timeouts and skipped slots. `peer_ok`, `peer_timeout`, and `peer_skip` separate these outcomes.
- CPU is mean server cgroup usage per window as a percentage of one core. Summary CPU is the median of these means. `max_window_cpu` is the highest mean. `mem_max` uses cgroup memory sampled about every 50 ms. Summary `mem_max` is the median of window maxima and `highest_mib` is the highest sample. Socket limits are not preallocated resident memory. No measurement here establishes multi-hour stability.

## Reproduction

From the benchmark branch root, run the offline checks with Python 3.12. The archived JSON and CSVs contain only hosted synthetic measurements.

```sh
python -B tests/phase6_results.py
python -B -m unittest discover -s tests -p test_phase6_report.py
```

To verify the original artifacts while they are available, use a GitHub CLI session that has read access to Actions. Each audit file records the run SHA, job IDs, artifact IDs and GitHub ZIP digests. The verifier checks job coverage and the exact measurement step. It compares the fixture sources with the tested revision, verifies the download, then reads the JSON member in memory. The last command writes a new copy under the local cache.

```sh
python -B tests/phase6_evidence.py grid
python -B tests/phase6_evidence.py busy
python -B tests/phase6_results.py --archive --out .cache/phase64/rebuilt
```

The test harness requires a disposable hosted VM. These offline commands never start a service or change networking. The two workflows build the same pinned staging binary. The second workflow checks its SHA-256 against the first build before running its matrix.
