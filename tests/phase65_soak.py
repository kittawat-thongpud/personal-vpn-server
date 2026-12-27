"""Paired CI-only long sessions. Keep transport, clients and sockets alive between offers."""
import contextlib
import hashlib
import os
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from phase1_lab import PROJECT, TICK, check, parallel, probe, save
from phase64_udp import (BASE, MIB, Engine, Processes, activate, after_burst, allocate_window,
                         candidate, document, lab, make_flow, path, sample, sandbox, seed,
                         targets, verify_budget)
from phase65_plan import ARMS, COOLDOWN, CYCLES, LOADS, SECONDS, jobs, order
from server.observe import read, udp_rows


def proc(pid, file):
    return Path('/proc', str(pid), file)


def numbers(file):
    return dict((k, int(v)) for k, v in (line.split() for line in file.read_text().splitlines()))


def process_stats(pid):
    fields = proc(pid, 'stat').read_text().rsplit(')', 1)[-1].split()
    return int(fields[21]), int(fields[11]) + int(fields[12])


def monitor(b, pidlist, lock, start, stop, phase, samples):
    """One sample per second, process RSS in pages and CPU in USER_HZ ticks."""
    clock = start
    while not stop.is_set():
        now = TICK()
        stats = numbers(b.group/'memory.stat')
        cpu = numbers(b.group/'cpu.stat')
        current = int((b.group/'memory.current').read_text())
        server_rss, server_cpu = process_stats(b.servers[1].pid)
        with lock:
            clients = [process_stats(p) for p in pidlist]
        samples.append([round(now-start, 4), phase[0], current, stats['anon'], stats['sock'],
                        stats['file'], server_rss, server_cpu, sum(x[0] for x in clients),
                        sum(x[1] for x in clients), cpu['usage_usec'],
                        len(list(proc(b.servers[1].pid, 'fd').iterdir()))])
        clock += 1
        stop.wait(max(0, clock-TICK()))


COLUMNS = ('t_s epoch cgroup_bytes anon_bytes sock_bytes file_bytes hy_rss_pages '
           'hy_ticks clients_rss_pages clients_ticks cgroup_us hy_fds').split()


def inodes(pids):
    found = set()
    for pid in pids:
        for link in proc(pid, 'fd').iterdir():
            try:
                target = os.readlink(link)
            except FileNotFoundError:
                continue
            if target.startswith('socket:['):
                found.add(target[8:-1])
    return found


def identify(b, flows, clients, forward, relay=None):
    """Bind socket roles to kernel identity and owner, never export process data."""
    rows, unknown = udp_rows(read('-HuanmeO'))
    check(not unknown, 'unattributed ss row')
    owners = {'client': inodes(clients), 'server': inodes([b.servers[1].pid]),
              'fixture': inodes([os.getpid()])}
    def lookup(port, owner, rb):
        matches = [(k, v) for k, v in rows.items() if v[0] == port and k[0] in owners[owner]]
        check(len(matches) == 1, f'{owner} socket identity count {len(matches)}')
        key, value = matches[0]
        check(rb is None or value[3] == rb, f'{owner} budget {value[3]} vs {rb}')
        return key, value[3], value[4]
    roles = {'listener': [lookup(b.transport[1], 'server', 2*BASE)],
             'forward': [], 'relay': [], 'reader': []}
    for local, addr, target, _, endpoint in flows:
        roles['forward'].append(lookup(endpoint[1], 'server', forward))
        roles['relay'].append(lookup(addr[1], 'client', relay))
        for sock in (local, target):
            check(sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF) == BASE, 'fixture rb')
            roles['reader'].append(lookup(sock.getsockname()[1], 'fixture', BASE))
    keys = {s[0] for group in roles.values() for s in group}
    check(len(keys) == 1 + 4*len(flows), 'non-unique socket roles')
    # Independently account for client UDP sockets outside the SOCKS relay.
    roles['client_other'] = sorted((k, v[3], v[4]) for k,v in rows.items()
                                   if k not in keys and k[0] in owners['client'])
    return roles


def changes(before, after):
    out = {}
    for key, group in before.items():
        now = after[key]
        check([x[:2] for x in now] == [x[:2] for x in group], key+' socket changed')
        delta = [b[2]-a[2] for a,b in zip(group,now)]
        check(min(delta,default=0) >= 0, key+' counter reset')
        out[key] = sum(delta)
    return out


def readbacks(roles):
    return {key: sorted(v[1] for v in group) for key,group in roles.items()}


def launch(b, ps, n):
    engine = Engine(b, 'singbox')
    configs = [engine.config(1,i) for i in range(n)]
    ports = parallel(configs, lambda cfg: engine.launch(cfg,ps))
    parallel(ports, lambda p: probe(p,b.tcp))
    return ports, [child.pid for child,_ in ps.items]


def metadata(b, name):
    core = hashlib.sha256((PROJECT/'.cache/phase1-core').read_bytes()).hexdigest()
    return dict(**document(name), images=candidate(b), engine='singbox', client_sha=core,
                page_bytes=os.sysconf('SC_PAGE_SIZE'), hz=os.sysconf('SC_CLK_TCK'), columns=COLUMNS)


def arm_trial(cpu, set_rx, name, n, rep, arm, pilot):
    # Separate cgroups for the two arms, including separate memory.peak counters.
    with lab(cpu,n) as b:
        doc = metadata(b,name)
        allocate_window()
        listener, forward = activate(b,set_rx,arm)
        check(listener == BASE and forward == ARMS[arm]*1024, 'budgets')
        phase, clients, samples = [-1], [], []
        baseline = numbers(b.group/'memory.events')
        doc.update(arm=arm, users=n, samples=samples)
        with path(b), ThreadPoolExecutor(max_workers=1) as pool:
            stop = threading.Event()
            start = TICK()
            lock = threading.Lock()
            task = pool.submit(monitor,b,clients,lock,start,stop,phase,samples)
            try:
                with contextlib.ExitStack() as stack:
                    ps = stack.enter_context(contextlib.closing(Processes(b.work)))
                    ports, pids = launch(b,ps,n)
                    endpoints = [make_flow(stack,p,next(targets)) for p in ports]
                    set_rx(MIB)
                    flows = parallel(endpoints,seed)
                    with lock:
                        clients.extend(pids)
                    original = identify(b,flows,pids,forward)
                    doc['rb'] = readbacks(original)
                    check(len(original['client_other']) >= n, 'missing client UDP transport')
                    for cycle in range(1 if pilot else CYCLES):
                        loads = (LOADS[2], LOADS[7]) if pilot else LOADS
                        for load in loads:
                            idx = len(doc['rows'])
                            phase[0] = idx
                            mark = TICK()-start
                            before = identify(b,flows,pids,forward)
                            changes(original,before)
                            row = sample(b,flows,ports[(rep+idx)%n],False,forward,
                                         load,3 if pilot else SECONDS,listener,forward)
                            end = TICK()-start
                            after = identify(b,flows,pids,forward)
                            delta = changes(before,after)
                            for label, field in [('forward','forward'), ('listener','vpn'),
                                                 ('reader','readers'), ('relay','relay')]:
                                check(delta[label] == row['drops'][field], 'accounting '+field)
                            row.update(cycle=cycle, begin=round(mark,4), end=round(end,4),
                                       kernel=delta, post_ms=parallel(flows,after_burst))
                            doc['rows'].append(row)
                            b.verify()
                            check(not task.done(), 'resource monitor stopped')
                        print(name,arm,cycle+1,'epochs',len(doc['rows']),'samples',len(samples),
                              'cgroup MiB',round(samples[-1][2]/MIB,2),flush=True)
                    doc['lifetime'] = changes(original,identify(b,flows,pids,forward))
                    verify_budget(b,flows,False,forward,listener,forward)
                    with lock:
                        clients.clear()
                    phase[0] = -2
                doc['closed'] = round(TICK()-start,4)
                phase[0] = -3
                time.sleep(3 if pilot else COOLDOWN)
                b.verify()
                doc['after_close'] = int((b.group/'memory.current').read_text())
                doc['peak'] = int((b.group/'memory.peak').read_text())
                doc['events'] = {k:v-baseline[k] for k,v in numbers(b.group/'memory.events').items()}
                doc['elapsed'] = round(TICK()-start,4)
            finally:
                stop.set()
                set_rx()
                task.result()
        return doc


def main(name):
    pilot = name == 'pilot-45-0'
    check(pilot or name in jobs(), 'invalid job')
    _, count, repeat = name.split('-')
    n, rep = int(count), int(repeat)
    with sandbox() as (cpu,set_rx):
        docs = []
        for arm in order(rep):
            docs.append(arm_trial(cpu,set_rx,name,n,rep,arm,pilot))
            save(name,dict(sha=docs[0]['sha'],mode=name,arms=docs))


if __name__ == '__main__':
    main(sys.argv[1])
