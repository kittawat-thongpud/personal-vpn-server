# Phase 6.5 · Experiment design

[Findings](README.md) · [Phase 6.4](../phase6-4/README.md) · [Soak fixture](../../../tests/phase65_soak.py) · [Relay fixture](../../../tests/phase65_relay.py) · [Analysis](../../../tests/phase65_results.py)

## Isolation and treatment

All traffic stays in disposable loopback namespaces on GitHub-hosted Ubuntu 24.04. Both suites use the [same opt-in staging binary](../../../server/staging/budget_linux.go) as Phase 6.4, built from Hysteria 2.13.0. They use the pinned Linux sing-box transport and fresh test accounts. The server pair (Hysteria plus idle REALITY) shares one pinned CPU and a 1 GiB cgroup with swap disabled. Client processes and traffic generation use separate CPU affinity. The lab applies 56.3 ms per direction, a 1,500-byte MTU, disabled segmentation offloads, BBR and FQ-CoDel. This setup excludes real carriers, OS TUN interfaces, client app logic, live credentials and service restarts on the VPS.

Effective receive sizes come from the kernel. Both server profiles use the same binary and ceiling, a 416 KiB shared listener and either 208 KiB (control) or 512 KiB (f512) per UDP forwarding socket. The client QUIC socket limit stays at 416 KiB. Fixture sender and receiver sockets stay at 208 KiB. The harness checks owner file descriptors, socket inode and cookie, role, budget and monotonic drop counts. Raw identifiers, IP addresses, ports, credentials and payloads are excluded from the published observations.

## Long-lived forwarding sessions

Each of 1, 5, 20 and 45 concurrent accounts has one sing-box process and one authenticated flow. Four independent runner jobs per concurrency compare both sizes on the same VM. Two jobs start with 208 and two with 512. Each arm starts fresh processes, an isolated port range and a new server cgroup. It keeps those processes and sockets throughout 90 offers. Each offer runs for 20 seconds with one second to drain. The same sockets then exchange a fresh bidirectional UDP token with a two-second deadline. The next offer begins after these checks.

Each arm has 30 minutes of actual load. The elapsed session includes the drains, probe traffic, setup and a further 120 seconds after client shutdown. The server remains running during cooldown. Between the two arms the fixture tears down the lab, including the memory cgroup. The first two cycles are included in delivery totals but excluded from the trend calculation.

| Stage per cycle, repeated ten times | Total payload Mbps | Group interval ms |
|---|---:|---:|
| low | 2.47 | 0 |
| light | 4.85 | 0 |
| short | 4.85 | 250 |
| steady28 | 28 | 0 |
| bridge | 22.8 | 250 |
| peak | 56.5 | 0 |
| batch | 56.5 | 40 |
| surge | 56.5 | 140 |
| recovery | 2.47 | 0 |

The downstream sender groups responses from simulated destinations before they enter the forwarding sockets. Rates are shared round-robin by all accounts. Adding accounts decreases pressure per forwarding queue. Recovery repeats the initial low-rate workload after stress. This tests usability of the same session, with no link outage, process kill or reconnection.

## Client relay isolation

A separate factorial experiment uses upstream traffic. The shared listener remains at 416 KiB. For each server size and each offered load it compares 208 KiB versus 1 MiB at the Linux client's SOCKS UDP ingress. The 1 MiB treatment is a sensitivity probe. It uses a temporary receive default inside the hosted lab only while allocating the local association after QUIC authentication. It restores the default before making the test endpoints. It verifies all relevant effective socket sizes and keeps client and server binaries identical. No client binary or runtime deployment is edited.

Each runner uses fresh clients, flows and delay queues per trial. The matrix combines four account counts, four independent repetitions, eight offers and four size combinations. Each combination occupies each position once per offer. Each trial sends for 12 seconds. The encrypted upstream receives netem slot grouping after transmission by the client. This differs from the downstream burst source. The offers are 4.85 Mbps smooth and 250 ms, 28 Mbps smooth, 40 ms and 250 ms, and 56.5 Mbps smooth, 40 ms and 140 ms.

### Counter timing and exclusions

[The first relay attempt](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/52093589791) stopped when independent listener deltas on two successive reads disagreed for 20 accounts. Those reads could straddle a queued arrival. The original trace does not establish the precise packet that caused the discrepancy. All measurements from that attempt are excluded.

The replacement takes one raw Linux socket dump per boundary. One decoder uses owner-verified kernel identities, another uses disjoint port assignments. They must agree on individual counters, budgets and role totals. Additional checks use the original fixture both before and after the measurement. The second drain counts arriving datagrams separately for one more second. Its observations are not added to validated delivery. The IPv4 namespace receive-error delta covers the wider sampling interval including that extra drain. Each trial reports its difference from the summed socket deltas over the wider interval. The SOCKS relay, client QUIC transport, server listener, forwarding sockets, test readers and queueing disciplines have distinct counters.

## Interpretation

- An offer uses 1,000-byte application frames with flow, source, destination, sequence, time and nonce checks. Missing is offered minus unique payloads verified by the one-second drain deadline. A frame not verified by then may be late, discarded or otherwise missing. Encrypted datagrams and application payloads are different units. Do not add layer counters to end-to-end missing frames.
- p50, p95 and p99 are one-way delay in ms among received frames. Jitter is the absolute difference in delay between adjacent delivered sequence positions for the same account. A low percentile under high loss can be misleading. Each second a separate SOCKS TCP connection checks a payload through the VPN. Timeouts are counted separately. Post-load UDP checks are exclusive to the soak.
- Tables pool frame counts. For timing and CPU the summary takes the median over cycles within a runner, then the median of four runner estimates. The relay suite measures each cell once per runner. Paired changes are medians of within-runner differences (larger minus smaller size), holding the other limit fixed. A win indicates more verified payloads. Four repeats support descriptive comparisons only.
- The monitor reads cgroup memory.current, anonymous, file and socket charges, server RSS, client RSS, CPU time and Hysteria descriptor counts every second. Its CSV summaries use MiB. The raw samples retain units in the columns array. epoch -1 is startup, -2 is closing, -3 is cooldown, and nonnegative indices map to the ordered offers. Summed client RSS counts shared pages multiple times. Server RSS includes Hysteria alone. Cgroup readings include both servers. Kernel memory.peak covers the full cgroup lifetime and can exceed the largest one-second sample. A separate active-window sampler reads memory.current approximately every 50 ms.
- Per-session changes compare the median of cycle medians in cycles 3–4 with cycles 9–10. The slope uses the median of all pairwise slopes of cycle medians in cycles 3–10 against their measured midpoint times in minutes. The cooldown comparison uses the last 30 samples after client shutdown. Check server anonymous memory, RSS, descriptors and cgroup charge together before interpreting a rise. No finite soak rules out a longer-term leak.
- Cycle CPU columns give p95 and maximum across successive active samples, in percent of one core. The denominator uses the actual elapsed time. Server CPU covers both services, Hysteria CPU covers one process, and client CPU sums the sing-box processes. Interval endpoints can straddle offers. Individual intervals can exceed 100% due to timing granularity or multiple cores on the client side. The offer tables separately report mean CPU during each offer and its primary drain.
- [Historical controls](historical.csv) match Phase 6.4 by direction, effective sizes, account count, rate, grouping and stage. Earlier runs used six-second offers with fresh transports. Treat the historical difference as context rather than a randomized duration effect.

## Reproduce

At this branch root with Python 3.12 or newer, re-read the offline archives and recompute the tables. No GitHub access is required.

```sh
python -B tests/phase65_results.py
python -B -m unittest discover -s tests -p test_phase65_results.py
```

To verify original downloads while Actions still retains them, use a GitHub CLI session with Actions read access. The evidence checks bind each workflow to a branch, commit and exact job set. ZIP and member JSON hashes are recorded separately. The final command regenerates the archived data files under this report directory.

```sh
python -B tests/phase65_evidence.py soak
python -B tests/phase65_evidence.py relay
python -B tests/phase65_results.py --archive
```

The load generators require a disposable GitHub-hosted VM. The offline analysis and evidence checks do not open VPN sessions or modify host networking.
