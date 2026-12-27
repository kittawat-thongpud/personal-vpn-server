# Phase 6.6 · Experimental design

[Findings](README.md) · [Schedule](../../../tests/phase66_plan.py) · [Hosted fixture](../../../tests/phase66.py) · [Offline analysis](../../../tests/phase66_results.py) · [Phase 6.5](../phase6-5/README.md)

## What changed

The only treatment is the effective receive buffer on each Hysteria server UDP forwarding socket. The three sizes are 208 KiB (control), 384 KiB and 512 KiB. The Linux listener is 416 KiB, the client QUIC transport is 416 KiB and the local sing-box SOCKS relay is 208 KiB. Test sender and reader sockets are 208 KiB. Owners, cookie and inode continuity, receive sizes, listener and forwarding send limits, and drop counters are checked in the fixture. The added 384 KiB profile exists only in a [temporary copy of the staging source](../../../tests/phase66_build.sh) on the hosted builder. Neither deployed configuration nor client binaries are changed.

The lab uses an isolated loopback namespace, 56.3 ms delay per direction on the encrypted path, a 1,500-byte MTU, disabled segmentation offloads, BBR and FQ-CoDel. One CPU and a 1 GiB cgroup (no swap) cover Hysteria 2.13.0 and an idle REALITY server. The Linux client processes and load generator run on other CPU affinity. All accounts and test data are ephemeral. This trial covers Hysteria 2 UDP, excluding physical access networks, native OS TUN drivers, app recovery logic and live users.

Each VM compares all three sizes with fresh cgroups, independent transports and disjoint ephemeral ranges. All six permutations run once per concurrency and in the churn experiment. The VM is the independent repeat. The workload order after the idle control reverses on odd repetitions and stays identical across the three sizes on a given VM. The first [preparation attempt](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/52102652251) stopped during its pilot because port reservation ran after adding delay interfaces. No measurements from it are used. The reservation check runs before adding interfaces, and the lab verifies namespace identity again before selecting a reserved range during churn.

## Real-time traffic

Each of 1, 5, 20 and 45 concurrent accounts uses a separate authenticated sing-box process and forwarding flow. Each arm keeps the same connections through nine 12-second offers. Downstream frames return from simulated destinations to the clients. Every window has an additional one-second receive drain, one TCP check per second and a subsequent bidirectional UDP check on every established flow.

| Load | Bulk rate, total Mbps | Group interval ms | Accounts receiving bulk |
|---|---:|---:|---|
| idle | 0 | 0 | none |
| short | 4.85 | 250 | all |
| steady28 | 28 | 0 | all |
| bridge | 22.8 | 250 | all |
| peak | 56.5 | 0 | all |
| batch | 56.5 | 40 | all |
| surge | 56.5 | 140 | all |
| hot28 | 28 | 40 | first |
| hot56 | 56.5 | 40 | first |

The first account receives small interactive messages on the same socket as its bulk traffic. The last account receives a second interactive stream when there are multiple users. This second account also shares the bulk load in the balanced cases. Only in hot28 and hot56 does it measure an independent peer without its own bulk traffic. The single-account hot56 and batch scenarios give separate exposures to an equivalent offer. Keep their rows separate. The 1,000-byte bulk payloads rotate round-robin among the selected accounts. Interactive messages are 128 bytes at 50 Hz on each sampled flow. They are additional traffic. Every frame is checked against its receiver, payload, sequence and sender timestamp.

### Scoring

- For an interactive message, elapsed time runs from the **scheduled slot** to receipt. The sender attempts every slot, including delayed ones. The 100, 150 and 200 ms counts include exact equality and use unrounded elapsed time. Their denominator is all scheduled slots. Late and missing frames both miss the deadline. The time after actual dispatch and sender scheduling lateness are also retained, separately.
- For a bulk frame timing starts at the actual send call, excluding the programmed wait to form a burst. The deadline denominator includes all offered frames. Do not combine bulk and small messages in the same rate.
- The main percentiles are measured only on verified deliveries by the end of the drain. Jitter is the absolute delay difference between consecutive delivered sequence positions of a given stream, skipping gaps. Wire p99 uses actual dispatch. These are one-way metrics. Post-load UDP probes report round trips.
- Drop counters are observations at individual sockets. They can include multiple traffic classes. They cannot be added to missing application counts or used as a count of lost interactive messages.
- The overview pools frame counts within a workload. It summarizes timing by taking median window percentiles within a VM, then the median across six VMs. Paired differences compare the larger size minus the smaller size on the same VM. Rates differ in percentage points. The paired table reports how often each change helped, tied, or hurt. No single p99 is calculated from pooled percentiles. Treat comparisons as descriptive.

## Joins, departures and memory

Six VMs run all three profiles. In each profile a persistent sentinel receives messages at 50 Hz while 44 other accounts repeatedly join and leave in groups. The server and sentinel connection remain in place for six waves. The schedule is 1 → 5 → 20 → 45 → 20 → 5 → 1. Each join includes launching processes, authentication, TCP checks and UDP flow setup. The elapsed group setup times measure all this work, including process startup. The join and leave stages each include a two-second hold. At one account there is an additional five-second rest period after each wave.

At 45 accounts, five newcomers share 56.5 Mbps of bulk traffic grouped every 140 ms for six seconds. A small interactive stream shares one busy connection, a second tests an otherwise quiet newcomer and the original sentinel continues throughout. Each wave measures the sentinel by its scheduled slot, including while clients are starting and stopping. The number of slots can differ with elapsed stage duration. During the short gaps between waves the fixture collects late frames and verifies the persistent socket.

RAM is sampled every second across setup, transitions, full occupancy, rest and 90 seconds of cooldown after the last client exits. The kernel cgroup peak captures shorter spikes. Per-stage data includes cgroup charge, anonymous, file and socket charges, Hysteria RSS, open descriptor count and summed client RSS. Client RSS is outside the server cgroup and can count shared pages repeatedly. Registration of new client PIDs in the monitor follows successful setup. Active connection counts during a transition are not inferred from RSS. Compare stage medians in waves 1–2 and 5–6 within a run. Cooldown uses the last 30 samples with both servers still running. Six waves can show retention or cleanup, but cannot rule out slow leaks.

## Evidence and reproduction

Run the following from the repository root using Python 3.12 or newer. These commands use the archived observations without opening a network session.

```sh
python -B tests/phase66_results.py
python -B -m unittest discover -s tests -p test_phase66.py
```

The archive preserves the original JSON member order and hashes. To rebuild while GitHub retains the measurement ZIPs, run these with GitHub CLI Actions read access. The evidence script verifies the workflow, branch, commit, job set, successful controls, artifact origin, GitHub ZIP digest and member identity. Build and analysis records use separate commits.

```sh
python -B tests/phase66_evidence.py
python -B tests/phase66_results.py --archive
```
