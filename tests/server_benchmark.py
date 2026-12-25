"""Compare both server generations in a disposable Linux network namespace."""
import concurrent.futures
import contextlib
import json
import math
import os
from pathlib import Path
import socket
import socketserver
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time

from integration import (PROJECT, Processes, binaries, exact, fixture, free_port, json_read,
                         json_write, ready, socks_request)

LEGACY = 'f536226ed9264ec9c32eedd220a06a830ee56898'
# Same loopback-only fixture as compose_lifecycle. Preserve production egress ACLs.
HOST = '192.31.196.33'
BLOCK = os.urandom(65536)
WAN = '--wan' in sys.argv
BLOCKS = 64 if WAN else 1024
CLOCK = time.perf_counter
SAMPLES = 40
NAMES = ('REALITY', 'Hysteria2')


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(*args):
    return subprocess.check_output(args, timeout=30, text=True).strip()


def receive(sock):
    for _ in range(BLOCKS):
        check(exact(sock, len(BLOCK)) == BLOCK, 'data mismatch')


def send(sock):
    for _ in range(BLOCKS):
        sock.sendall(BLOCK)


class TCP(socketserver.BaseRequestHandler):
    def handle(self):
        sock = self.request
        sock.settimeout(20)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        cmd = exact(sock, 1)
        if cmd == b'D':
            send(sock)
        elif cmd == b'U':
            receive(sock)
            sock.sendall(b'K')
        elif cmd == b'E':
            while data := sock.recv(1024):
                sock.sendall(data)


class UDP(socketserver.BaseRequestHandler):
    def handle(self):
        body, sock = self.request
        sock.sendto(body, self.client_address)


@contextlib.contextmanager
def listener(cls, handler):
    with cls((HOST, 0), handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()
            worker.join()


def connect(proxy, port):
    sock = (socks_request(proxy, port, host=HOST)[0] if proxy
            else socket.create_connection((HOST, port), timeout=4))
    sock.settimeout(20)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return sock


def times(fn):
    result = []
    for i in range(SAMPLES+3):
        start = CLOCK()
        fn()
        if i >= 3:
            result.append(round((CLOCK()-start)*1000, 4))
    return result


def latency(proxy, tcp, udp):
    data = os.urandom(64)

    def exchange(sock, new):
        sock.sendall((b'E' if new else b'')+data)
        check(exact(sock, len(data)) == data, 'TCP response mismatch')

    def new_stream():
        with connect(proxy, tcp) as sock:
            exchange(sock, True)

    first = times(new_stream)
    with connect(proxy, tcp) as sock:
        exchange(sock, True)
        warm = times(lambda: exchange(sock, False))
    with contextlib.ExitStack() as stack:
        remote = (HOST, udp)
        header = b''
        if proxy:
            control, remote = socks_request(proxy, 0, command=3)
            stack.enter_context(control)
            if remote[0] in ('0.0.0.0', '::'):
                remote = ('127.0.0.1', remote[1])
            header = b'\0\0\0\1'+socket.inet_aton(HOST)+struct.pack('!H', udp)
        udp_client = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        udp_client.settimeout(4)

        def udp_exchange():
            payload = os.urandom(256)
            udp_client.sendto(header+payload, remote)
            resp, _ = udp_client.recvfrom(2048)
            check(resp == header+payload, 'UDP response mismatch')
        udp_samples = times(udp_exchange)
    return {'new_stream_ms': first, 'tcp_rtt_ms': warm, 'udp_rtt_ms': udp_samples}


def transfer(proxy, port, down):
    with connect(proxy, port) as sock:
        if down:
            sock.sendall(b'D')
            receive(sock)
        else:
            sock.sendall(b'U')
            send(sock)
            check(exact(sock, 1) == b'K', 'upload not acknowledged')


def measure(proxies, port, down, group):
    def cpu():
        if not group:
            return 0
        stats = dict(line.split() for line in (group/'cpu.stat').read_text().splitlines())
        return int(stats['usage_usec'])/1e6

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(proxies)) as pool:
        before = cpu()
        start = CLOCK()
        futures = [pool.submit(transfer, proxy, port, down) for proxy in proxies]
        for f in futures:
            f.result(timeout=40)
        elapsed = CLOCK()-start
        used = cpu()-before
    size = BLOCKS*len(BLOCK)*len(proxies)
    return {'mbps': round(size*8/elapsed/1e6, 2), 'seconds': round(elapsed, 5),
            'server_cpu_pct': round(100*used/elapsed, 2), 'server_ms_mib': round(used*1000*2**20/size, 3)}


def bulk(proxies, tcp, group=None):
    return {label: [measure(proxies, tcp, down, group) for _ in range(3)]
            for label, down in (('down', True), ('up', False))}


@contextlib.contextmanager
def server_group():
    # Only the two server processes are placed in this cgroup.
    group = Path('/sys/fs/cgroup')/('pvn-bench-'+str(os.getpid()))
    group.mkdir()
    try:
        check((group/'memory.max').exists(), 'cgroup v2 memory controller required')
        (group/'memory.max').write_text(str(1024**3))
        (group/'memory.swap.max').write_text('0')
        yield group
    finally:
        group.rmdir()


@contextlib.contextmanager
def traffic_control(config_x, config_h, loss):
    # Delay the VPN transport only, not the destination, decoy or SOCKS listener.
    ports = [(6, config_x['inbounds'][0]['port']), (17, int(config_h['listen'].rsplit(':',1)[1]))]
    run('tc', 'qdisc', 'add', 'dev', 'lo', 'root', 'handle', '1:', 'prio', 'bands', '3',
        'priomap', *(['0']*16))
    try:
        run('tc', 'qdisc', 'add', 'dev', 'lo', 'parent', '1:3', 'handle', '30:', 'netem',
            'limit', '10000', 'delay', '50ms', 'loss', str(loss)+'%')
        for proto, port in ports:
            for field in ('sport', 'dport'):
                run('tc', 'filter', 'add', 'dev', 'lo', 'protocol', 'ip', 'parent', '1:', 'prio', '1',
                    'u32', 'match', 'ip', 'protocol', str(proto), '0xff',
                    'match', 'ip', field, str(port), '0xffff', 'flowid', '1:3')
        yield
    finally:
        run('tc', 'qdisc', 'del', 'dev', 'lo', 'root')


def wan_sample(proxy, tcp, group):
    with connect(proxy, tcp) as sock:
        data = os.urandom(64)
        sock.sendall(b'E'+data)
        check(exact(sock, len(data)) == data, 'echo mismatch')

        def echo_ms():
            start = CLOCK()
            sock.sendall(data)
            check(exact(sock, len(data)) == data, 'echo mismatch')
            return round((CLOCK()-start)*1000, 3)

        quiet = [echo_ms() for _ in range(20)]
        check(statistics.median(quiet) >= 90, 'netem not on transport path')
        loaded, transfers = [], []
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            for _ in range(6):
                f = pool.submit(measure, [proxy], tcp, True, group)
                while not f.done():
                    loaded.append(echo_ms())
                transfers.append(f.result())
        check(loaded, 'no RTT measurements during transfer')
        return dict(quiet_ms=quiet, loaded_ms=loaded, down=transfers)


def wan_summary(doc):
    lines = ['# Simulated transport, Peregrine', '',
             '50 ms one way, loss per direction. Four fresh process pairs per condition.',
             'Clients start under netem immediately before their own echo probes.',
             'Each client downloads 6 × 4 MiB. First download is after echo probes, not cold start.',
             'Loaded RTT on a separate established echo stream includes samples at transfer boundaries.',
             '', '| Loss | Protocol | Idle median ms | Loaded median/p95 ms | Loaded n | First Mbps | Later Mbps | All Mbps median [p10, p90] | CPU % |',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for loss in (0, 0.3):
        runs = [r for r in doc['runs'] if r['loss'] == loss]
        check(len(runs)==4 and sum(r['first']==NAMES[0] for r in runs)==2, 'counterbalance')
        for proto in NAMES:
            rows = [r[proto] for r in runs]
            quiet = [v for row in rows for v in row['quiet_ms']]
            busy = sorted(v for row in rows for v in row['loaded_ms'])
            first = [row['down'][0]['mbps'] for row in rows]
            later = [s['mbps'] for row in rows for s in row['down'][1:]]
            rates = sorted(first+later)
            check(len(rates)==24, 'missing transfer')
            cpu = [s['server_cpu_pct'] for row in rows for s in row['down']]
            lines.append('| {:.1f}% | {} | {:.1f} | {:.1f}/{:.1f} | {} | {:.2f} | {:.2f} | {:.2f} [{:.2f}, {:.2f}] | {:.1f} |'.format(
                loss, proto, statistics.median(quiet), statistics.median(busy),
                busy[math.ceil(.95*len(busy))-1], len(busy), statistics.median(first),
                statistics.median(later), statistics.median(rates), rates[2], rates[-3], statistics.median(cpu)))
    return '\n'.join(lines)+'\n'


def trial(work, legacy, tools, cpu, tls, tcp, udp, reverse, loss=0):
    work.mkdir()
    script = PROJECT/'vpnctl.py'
    if legacy:
        script = work/'vpnctl.py'
        script.write_text(run('git', '-c', 'safe.directory='+str(PROJECT), 'show', LEGACY+':vpnctl.py')+'\n')
    cli = (sys.executable, script, '--root', work)
    run(*cli, 'init', '--endpoint', '127.0.0.1', '--reality-target', f'127.0.0.1:{tls}',
        '--reality-sni', 'localhost', '--bind', '127.0.0.1',
        '--reality-port', str(free_port()), '--hy2-port', str(free_port(socket.SOCK_DGRAM)))
    run(*cli, 'add-device', 'bench')
    run(*cli, 'doctor')
    runtime = work/'runtime'
    xdir = runtime if legacy else runtime/'xray'
    hdir = runtime if legacy else runtime/'hysteria'
    hy = json_read(hdir/'hysteria.json')
    hy['tls'] = {'cert': str(hdir/'tls.crt'), 'key': str(hdir/'tls.key')}
    json_write(work/'server.json', hy)
    client = work/'exports/bench'
    xclient = json_read(client/'xray.json')
    hclient = json_read(client/'hysteria.json')
    ports = [free_port(), free_port()]
    while ports[0] == ports[1]:
        ports[1] = free_port()
    xclient['inbounds'][0]['port'] = ports[0]
    hclient['socks5']['listen'] = '127.0.0.1:'+str(ports[1])
    json_write(work/'xc.json', xclient)
    json_write(work/'hc.json', hclient)
    data = {'version': '0.1.1' if legacy else 'Peregrine'}
    procs = Processes(work)
    with server_group() as group, contextlib.closing(procs):
        # Move the process before exec, so all worker threads share this one CPU and RAM limit.
        prefix = ['sh', '-ec', 'echo $$ > "$1/cgroup.procs"; shift; exec "$@"', 'server',
                  group, 'taskset', '-c', str(cpu), 'env', 'GOMAXPROCS=1']
        servers = [
            procs.start('x', [*prefix, tools[0], 'run', '-config', xdir/'xray.json']),
            procs.start('h', [*prefix, tools[1], 'server', '-c', work/'server.json'])]
        time.sleep(.65)
        for server in servers:
            check(server.poll() is None and os.sched_getaffinity(server.pid) == {cpu}, 'server CPU')
            check(str(server.pid) in (group/'cgroup.procs').read_text().split(), 'server memory group')
        def launch_client(i):
            if i == 0:
                ready(procs.start('xc', [tools[0], 'run', '-config', work/'xc.json']), ports[0])
            else:
                ready(procs.start('hc', [tools[1], 'client', '-c', work/'hc.json']), ports[1])
        data['idle_mib'] = round(int((group/'memory.current').read_text())/2**20, 2)
        if WAN:
            data['loss'] = loss
            with traffic_control(json_read(xdir/'xray.json'), hy, loss):
                for i in ([1, 0] if reverse else [0, 1]):
                    print('WAN loss', loss, NAMES[i], flush=True)
                    # Shape all transport traffic from first launch and give both protocols
                    # the same pre-download activity regardless of measurement order.
                    launch_client(i)
                    data[NAMES[i]] = wan_sample(ports[i], tcp, group)
                data['qdisc'] = run('tc', '-s', 'qdisc', 'show', 'dev', 'lo')
                data['peak_mib'] = round(int((group/'memory.peak').read_text())/2**20, 2)
            return data
        launch_client(0)
        launch_client(1)
        for i in ([1, 0] if reverse else [0, 1]):
            print(data['version'], NAMES[i], flush=True)
            data[NAMES[i]] = {**latency(ports[i], tcp, udp), **bulk([ports[i]], tcp, group)}
        data['mixed'] = bulk(ports, tcp, group)
        check(all(p.poll() is None for p, _ in procs.items), 'process exited')
        data['peak_mib'] = round(int((group/'memory.peak').read_text())/2**20, 2)
    return data


def summary(doc):
    lines = ['# Personal VPN server benchmark', '',
             'Isolated loopback, shared one CPU and 1 GiB server cgroup. No live VPS traffic.',
             'New stream includes SOCKS and first echo on a running client. Mixed is aggregate.',
             'Median throughput for verified 64 MiB streams. Latencies in ms, nearest-rank p95.',
             '', '| Profile | Protocol | New p50/p95 | TCP p50/p95 | UDP p50/p95 | Down/up Mbps | CPU % down/up | CPU ms/MiB down/up |',
             '|---|---|---:|---:|---:|---:|---:|---:|']
    for name in ('Direct', '0.1.1', 'Peregrine'):
        runs = [r for r in doc['runs'] if r['version'] == name]
        for proto in (['raw'] if name == 'Direct' else [*NAMES, 'mixed']):
            def fields(key):
                return [v for r in runs for v in r[proto][key]]

            def percentiles(key):
                if proto == 'mixed':
                    return '—'
                values = sorted(fields(key))
                return f'{statistics.median(values):.3f}/{values[math.ceil(.95*len(values))-1]:.3f}'

            def pair(key):
                return '/'.join(f'{statistics.median(v[key] for v in fields(d)):.2f}' for d in ('down', 'up'))
            row = [name, proto, *[percentiles(k) for k in ('new_stream_ms', 'tcp_rtt_ms', 'udp_rtt_ms')],
                   pair('mbps'), pair('server_cpu_pct') if name != 'Direct' else '—',
                   pair('server_ms_mib') if name != 'Direct' else '—']
            lines.append('| '+' | '.join(row)+' |')
    for name in ('0.1.1', 'Peregrine'):
        rows = [r for r in doc['runs'] if r['version'] == name]
        lines.append(f"\n{name} server pair peak memory {max(r['peak_mib'] for r in rows):.2f} MiB.")
    return '\n'.join(lines)+'\n'


def main():
    check(os.environ.get('GITHUB_ACTIONS') == 'true' and os.geteuid() == 0, 'CI only')
    check(socket.if_nameindex() == [(1, 'lo')], 'requires an empty network namespace')
    run('ip', 'link', 'set', 'lo', 'up')
    run('ip', 'addr', 'add', HOST+'/32', 'dev', 'lo')
    if WAN:
        run('ip', 'link', 'set', 'dev', 'lo', 'mtu', '1500')
        run('ethtool', '-K', 'lo', 'tso', 'off', 'gso', 'off', 'gro', 'off')
    tools = binaries(False)
    cpus = sorted(os.sched_getaffinity(0))
    check(len(cpus) >= 2, 'separate client CPU needed')
    os.sched_setaffinity(0, cpus[:-1])
    report = {'source': run('git', '-c', 'safe.directory='+str(PROJECT), 'rev-parse', 'HEAD'),
              'legacy': LEGACY, 'cpus': cpus, 'server_cpu': cpus[-1],
              'model': next(line.split(':')[-1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                            if line.startswith('model name')),
              'runs': []}
    with (tempfile.TemporaryDirectory() as temp, fixture(Path(temp), tls=True) as tls,
          listener(socketserver.ThreadingTCPServer, TCP) as tcp, listener(socketserver.UDPServer, UDP) as udp):
        if WAN:
            # Each condition gets four new process pairs, twice leading with each protocol.
            for i, loss in enumerate([0, 0.3, 0.3, 0, 0.3, 0, 0, 0.3]):
                row = trial(Path(temp)/str(i), False, tools, cpus[-1], tls, tcp, udp, i%2, loss)
                row['first'] = NAMES[i%2]
                report['runs'].append(row)
        else:
            report['runs'].append({'version': 'Direct', 'raw': {**latency(None, tcp, udp), **bulk([None], tcp)}})
            # Counterbalance order and reinitialize all processes between measurements.
            for i, legacy in enumerate([True, False, False, True]):
                report['runs'].append(trial(Path(temp)/str(i), legacy, tools, cpus[-1], tls, tcp, udp, i >= 2))
    output = Path('benchmark-results')
    output.mkdir()
    (output/'samples.json').write_text(json.dumps(report, indent=2)+'\n')
    table = wan_summary(report) if WAN else summary(report)
    (output/'summary.md').write_text(table)
    print(table)


if __name__ == '__main__':
    main()
