# Phase 6.7 · How to interpret the experiment

[Results](README.md) · [Hosted lab](../../../tests/phase67.py) · [Schedule](../../../tests/phase67_plan.py) · [Go instrumentation](../../../tests/phase67_linux.go) · [Analysis](../../../tests/phase67_results.py)

## Fixed controls

The [workflow](../../../.github/workflows/phase6-7-pacing.yml) creates a disposable Ubuntu 24.04 loopback lab using the authenticated Hysteria 2.13.0 and Linux sing-box transports. The test server and an idle REALITY service share one CPU and a 1 GiB cgroup without swap. Client processes and the test driver run outside this group with separate CPU affinity. The emulated encrypted path has 56.3 ms delay each way, MTU 1,500, BBR, FQ-CoDel and disabled segmentation offloads. No physical NIC, live profile, VPS endpoint or production configuration is involved.

All three arms use the same build. Only a temporary copy of the upstream source on the hosted builder receives the [test hook](../../../tests/phase67_stage.py). Effective kernel receive limits remain fixed at 416 KiB for the shared listener, 416 KiB per client QUIC transport, 208 KiB per local relay and 208 KiB for test senders and readers. The forwarding size is per UDP session. The fixture checks each role using file descriptor ownership and socket identity.

| Key | Forwarding | Added pacing |
|---|---:|---|
| control | 208 KiB | none |
| f384 | 384 KiB | none |
| pace | 384 KiB | 80 Mbps per UDP session, 10,000 bytes of credit |

The primary comparison is **pace versus f384**. It tests one specific policy. A change from control to pace combines two interventions. The pacer charges downstream payload bytes after the forwarding read and before handing the message to the existing QUIC send path. It allows up to one millisecond of credit and sleeps in the session's receive loop when that credit is exhausted. It does not add a separate queue, prioritize small packets or replace native congestion control. Sleeping can delay the next read and increase socket pressure. Runtime counters confirm calls and actual waits. Sum of wait durations across concurrent sessions is not a wall-clock fraction. The 80 Mbps setting exceeds the largest sustained scheduled payload rate of 65 Mbps. It is an experimental input, not a recommended connection rate.

## Deadlines, heavy traffic and randomized traces

Six independent VMs each replay every workload with 1, 5, 20 and 45 authenticated clients. Each VM runs one of the six permutations of the three profiles. Load order after the idle control and account order reverse on odd repetitions. Each arm starts with fresh servers, processes, sockets and ephemeral ranges. The server remains in place throughout its sequence of offers. No heap sampling or forced collection runs in this latency experiment.

Each stream sends 128-byte interactive messages at 50 Hz. An independently tagged 1,000-byte payload stream simulates a download. All received messages must match the correct socket, sequence, payload and sender timestamp. The first account is measured in two places.

- **shared** receives both interactive and bulk messages on the same forwarding socket.
- **sibling** uses a separate SOCKS association on that same account and process. There are two server forwarding sockets for this user. The lab verifies one client QUIC UDP socket per account by total count and checks the effective budgets. It does not inspect QUIC connection IDs.
- **other** uses the last account when more than one account exists. This is a quiet peer except in the five-account pulse case, where all five receive bulk data.

| Workload | Duration | Bulk delivery pattern |
|---|---:|---|
| idle | 6 s | interactive only |
| smooth | 12 s | 56.5 Mbps to the first account |
| hot40 | 12 s | same rate, grouped every 40 ms |
| hot140 | 12 s | same rate, grouped every 140 ms |
| pulse | 12 s | same total rate grouped every 140 ms across up to five accounts |
| variable | 30 s | first account, rates sampled from 0 to 56.5 Mbps, grouping up to 140 ms |
| mixed | 30 s | 2 to 65 Mbps, grouping up to 200 ms, up to five accounts with the last peer left quiet when possible |

The randomized offers use independent fixed seeds for each VM, account count and scenario. They alternate segments of 350–2,200 ms with a truncated final segment. Rates and grouping are sampled from the lists in the schedule. Each of the 48 distinct segment traces is identical across treatments. This is synthetic variability, not a replay of subscriber traffic. There are no simulated cellular handovers or Internet loss events. The full segment lists and per-offer sender scheduling statistics are archived.

The interactive deadline runs from scheduled slot to receipt, including dispatch lateness. Bulk delay starts at the actual send. Counts at 100, 150 and 200 ms use all scheduled frames as denominators. Missing means not verified by the end of a one-second drain. Delay percentiles include deliveries only. Jitter p95 uses absolute delay differences for adjacent delivered sequence positions on the same flow, skipping gaps. Wire p99 for interactive messages starts at actual dispatch. Kernel drops, late frames and missing application messages have different denominators. Do not add these counts.

The summary pools counts. It reports medians of per-window percentiles within each runner followed by the median of runner values. The **heavy** category includes four fixed loads, **random** includes variable and mixed. Each is a second view of the individual offers. Account-specific and all-account rows overlap. Use [frames.csv](frames.csv) for totals. Paired differences are alternative minus baseline on the same VM. Rate differences are percentage points. The independent sample size is six, even when multiple account counts appear together. The pooled random rates give equal weight to small-message slots, whereas larger bulk offers contribute more payload frames.

## Go heap, process memory and return to the OS

A separate set of 12 VMs runs four independent replications per profile. These are **unpaired**. A persistent user stays connected for 24 waves. In each wave another 44 clients join and leave in groups, following the [Phase 6.6 sequence](../phase6-6/METHOD.md#joins-departures-and-memory). The server stays alive. At peak occupancy five users receive 56.5 Mbps in 140 ms groups for six seconds. The original user and two newcomers carry interactive probes. Independent of these probes, TCP and subsequent bidirectional UDP checks verify the running tunnels.

Once all clients close, the server remains up through three distinct periods.

1. **Natural return** lasts 720 seconds without manual collection. The last 30 seconds before the 90, 180, 300, 600 and 720 second marks form separate windows.
2. **GC** requests a single runtime.GC after that interval. The following 30 seconds are separate from the natural result.
3. **FreeOSMemory** requests one debug.FreeOSMemory call and observes a further 30 seconds. This includes another collection and an attempt to release memory, so the final delta is not an isolated measure of scavenging. [Go runtime/debug](https://pkg.go.dev/runtime/debug#FreeOSMemory)

The Go process samples runtime.MemStats once per second. A separate lab monitor reads cgroup memory, anonymous and socket charges, Hysteria RSS, CPU and file descriptors. Timestamps align via a wall-clock anchor for Go data and monotonic elapsed time in the monitor. Stage boundaries are verified using the forced-GC counter. The sampler itself allocates some memory. There is no exported debug endpoint or heap dump.

- **alloc** is HeapAlloc, including objects that have not yet been swept. It is not a live-object census.
- **retained_idle** is HeapIdle minus HeapReleased. **inuse_slack** is HeapInuse minus HeapAlloc. **committed** estimates the runtime footprint using Sys minus HeapReleased. [Go memory statistics](https://go.dev/src/runtime/mstats.go) · [Go runtime metrics](https://pkg.go.dev/runtime#MemStats)
- RSS is sampled for Hysteria alone. Cgroup usage includes both services and kernel charges. Neither is interchangeable with the runtime estimate. Never sum these measurements.
- The start window covers the first sentinel-only baseline. The three rest windows sample the five-second, one-user rest intervals in waves 1–4, 11–14 and 21–24. The closed window spans seconds 1–11 after teardown. Intervention windows use seconds 10–29 after each request. Each window uses per-run medians before cross-run medians. Byte metrics are in MiB. CPU is percent of one core. Heap objects, goroutines and descriptors are counts.

The [session table](sessions.csv) adds two descriptive timing measures computed after the run. The first GC time is the first sampled counter increase relative to the first sample after the last client closed, with about one second of resolution. For the memory settling time, split natural idle into 24 nonoverlapping 30-second blocks. Find the first block whose median cgroup usage and every later block median are within 1 MiB of the final block median. Report its end time. This describes convergence to the observed end of this run. It cannot establish a permanent floor or a leak threshold.

## Reproduce the analysis

The offline audit uses Python 3.12+ at the repository root. It rechecks raw JSON digests, profile schedules, binaries, socket budgets, counter continuity, deterministic segments, frame counts, heap partitions, forced-collection timing, sample coverage and the generated tables.

```sh
python -B tests/phase67_results.py
python -B -m unittest discover -s tests -p test_phase67.py
```

To re-download the originals while GitHub retains the artifacts, use GitHub CLI with Actions read access. The evidence checker binds the workflow run to a specific commit and branch. It verifies the job set, preparation, same-run executables, ZIP digests and JSON identities before writing the archive.

```sh
python -B tests/phase67_evidence.py
python -B tests/phase67_results.py --archive
```
