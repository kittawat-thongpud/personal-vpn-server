"""One busy socket plus 16 authenticated low-rate peers, hosted staging only."""
import contextlib
import socket
import sys
from concurrent.futures import ThreadPoolExecutor

from phase64_udp import (BASE, MIB, Engine, Processes, activate, after_burst,
                         allocate_window, candidate, check, document, lab, make_flow,
                         parallel, path, probe, sample, sandbox, save, seed, sockets,
                         targets, udp_delta, udp_snapshot, verify_budget)
from phase1_lab import TICK
from phase1_mixed import wait_until
from phase6_busy_plan import N, SECONDS, cases, plan


def interactive(flow, start):
    # Spread the small peers over each second. Stop after a timeout so a late
    # response cannot be counted as the next success. Count skipped slots too.
    times = []
    for slot in range(SECONDS - 1):
        wait_until(start + slot)
        ms = after_burst(flow)
        times.append(ms)
        if ms is None:
            break
    return times


def trial(b, engine, set_rx, arm, up, load, rep):
    allocate_window()
    listener, forward = activate(b, set_rx, arm)
    with path(b), contextlib.ExitStack() as stack:
        ps = stack.enter_context(contextlib.closing(Processes(b.work)))
        ports = parallel([engine.config(1, i) for i in range(N)], lambda c: engine.launch(c, ps))
        parallel(ports, lambda p: probe(p, b.tcp))
        endpoints = [make_flow(stack, p, next(targets)) for p in ports]
        try:
            if arm != 'stock':
                set_rx(MIB)
            flows = parallel(endpoints, seed)
            stats = sockets()
            for _, _, target, _, _ in flows:
                port = target.getsockname()[1]
                check(port < 12000 and stats[port]['rb'] == BASE ==
                      target.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF), 'fixture readback')
            def snapshot():
                return verify_budget(b, flows, up, forward, listener, forward)
            def observe(group):
                return udp_snapshot(b.transport[1], {flow[-1][1] for flow in group})
            before = snapshot()
            all0, busy0 = observe(flows), observe(flows[:1])
            with ThreadPoolExecutor(max_workers=N - 1) as pool:
                start = TICK() + .65
                peers = [pool.submit(interactive, flow, start + i / 25)
                         for i, flow in enumerate(flows[1:])]
                # Same validated sequence/latency fixture as the equal-share test.
                row = sample(b, flows[:1], ports[1 + rep], up, forward, load,
                             SECONDS, listener, forward)
                row['peers'] = [p.result() for p in peers]
            after = snapshot()
            observed = udp_delta(all0, observe(flows))
            busy = udp_delta(busy0, observe(flows[:1]))['forward']
            check(busy['matched'] == 1 and busy['drops'] == row['drops']['forward'],
                  'busy socket attribution')
            delta = {k: after[k] - before[k] for k in row['drops']}
            for key, count, counter in [('listener', 1, 'vpn'), ('forward', N, 'forward')]:
                group = observed[key]
                check(group['matched'] == group['open'] == count and group['drops'] == delta[counter],
                      'whole-window socket attribution')
            check(all(delta[k] >= v for k, v in row['drops'].items()), 'counter coverage')
            row.update(arm=arm, observer=observed, all_drops=delta, listener_rb=before['listener_rb'],
                       forward_rb=before['forward_rb'], size=forward,
                       busy_post_ms=after_burst(flows[0]))
            b.verify()
            return row
        finally:
            set_rx()


def main(name):
    pilot = name == 'pilot-front-0'
    check(pilot or name in cases(), 'case')
    _, role, rep = name.split('-')
    with sandbox() as (cpu, set_rx), lab(cpu, N) as b:
        doc = dict(**document(name), images=candidate(b), engine='singbox')
        engine = Engine(b, 'singbox')
        for load, arm in ([next(plan(name))] if pilot else plan(name)):
            row = trial(b, engine, set_rx, arm, role == 'front', load, int(rep))
            doc['rows'].append(row)
            save(name, doc)
            print(name, arm, load, row['all_drops'], sum(row['counts']), flush=True)


if __name__ == '__main__':
    main(sys.argv[1])
