"""GitHub-only test fixture. No physical interface, production state, or API tokens."""
import contextlib
import json
import math
import os
from pathlib import Path
import socket
import socketserver
import statistics
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

from integration import (PROJECT, Processes, binaries, exact, fixture, free_port,
                         json_read, json_write, ready)
from server_benchmark import (HOST, CLOCK, NAMES, check, connect, listener, run,
                              server_group, TCP, UDP)

TICK = time.monotonic
OUT = Path('measurements')


def isolate():
    check(os.getenv('GITHUB_ACTIONS') == 'true' and os.geteuid() == 0, 'CI only')
    check([n for _, n in socket.if_nameindex()] == ['lo'], 'require fresh network namespace')
    run('ip', 'link', 'set', 'lo', 'up')
    run('ip', 'link', 'set', 'lo', 'mtu', '1500')
    run('ip', 'addr', 'add', HOST+'/32', 'dev', 'lo')
    run('ethtool', '-K', 'lo', 'tso', 'off', 'gso', 'off', 'gro', 'off')
    cpus = sorted(os.sched_getaffinity(0))
    check(len(cpus) >= 2, 'need a separate client CPU')
    os.sched_setaffinity(0, cpus[:-1])
    OUT.mkdir(exist_ok=True)
    return cpus[-1]


def percentile(values, q):
    if not values:
        return None
    return sorted(values)[math.ceil(len(values)*q/100)-1]


def summary(values):
    if not values:
        return {'n': 0}
    return dict(n=len(values), p50=round(statistics.median(values), 3),
                p95=percentile(values, 95), p99=percentile(values, 99), max=max(values))


def parallel(items, fn):
    with ThreadPoolExecutor(max_workers=len(items)) as pool:
        return list(pool.map(fn, items))


def metadata():
    return dict(sha=run('git', '-c', 'safe.directory='+str(PROJECT), 'rev-parse', 'HEAD'),
                cpu=next(s.split(':')[-1].strip() for s in Path('/proc/cpuinfo').read_text().splitlines()
                         if s.startswith('model name')), cap_mib=1024, cpu_count=1)


def save(name, doc):
    path = OUT/(name+'.json')
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(doc, separators=(',', ':'), allow_nan=False)+'\n')
    tmp.replace(path)


def millis(start):
    return round((TICK()-start)*1000, 3)


def request(sock, new, size=64):
    data = os.urandom(size)
    sock.sendall((b'E' if new else b'')+data)
    check(exact(sock, len(data)) == data, 'echo data mismatch')


def probe(port, tcp, timeout=4):
    start = TICK()
    with connect(port, tcp) as s:
        s.settimeout(timeout)
        request(s, True)
    return millis(start)


class Echo(TCP):
    def handle(self):
        try:
            super().handle()
        except OSError:
            pass  # Broken connections are counted by the authenticated clients.


class Service(socketserver.ThreadingTCPServer):
    request_queue_size = 128
    daemon_threads = True


class Lab:
    def __init__(self, work, cpu, group, procs, tls, tcp, udp, users):
        self.work, self.cpu, self.group, self.procs = work, cpu, group, procs
        self.tools = binaries(False)
        self.tcp, self.udp = tcp, udp
        self.transport = [free_port(), free_port(socket.SOCK_DGRAM)]
        self.used = set(self.transport+[tcp, udp, tls])
        cmd = [sys.executable, PROJECT/'vpnctl.py', '--root', work]
        run(*cmd, 'init', '--endpoint', '127.0.0.1', '--reality-target', '127.0.0.1:'+str(tls),
            '--reality-sni', 'localhost', '--bind', '127.0.0.1', '--reality-port', str(self.transport[0]),
            '--hy2-port', str(self.transport[1]))
        self.users = ['test%02d'%i for i in range(users)]
        for user in self.users:
            run(*cmd, 'add-device', user)
        run(*cmd, 'doctor')
        self.x = work/'runtime/xray/xray.json'
        hdir = work/'runtime/hysteria'
        self.h = work/'server.json'
        hy = json_read(hdir/'hysteria.json')
        hy['tls'] = {'cert': str(hdir/'tls.crt'), 'key': str(hdir/'tls.key')}
        json_write(self.h, hy)
        ids = json_read(self.x)['inbounds'][0]['settings']['users']
        check(len({v['id'] for v in ids}) == users and
              len(set(hy['auth']['userpass'].values())) == users, 'distinct accounts')
        self.servers = [None, None]
        self.seq = 0

    def start(self, i):
        prefix = ['sh', '-ec', 'echo $$ > "$1/cgroup.procs"; shift; exec "$@"', 'server',
                  self.group, 'taskset', '-c', str(self.cpu), 'env', 'GOMAXPROCS=1']
        args = ['run', '-config', self.x] if i == 0 else ['server', '-c', self.h]
        self.servers[i] = self.procs.start('server'+str(i), [*prefix, self.tools[i], *args])

    def verify(self):
        for p in self.servers:
            check(p.poll() is None and os.sched_getaffinity(p.pid) == {self.cpu}, 'server stopped or unpinned')
            check(str(p.pid) in (self.group/'cgroup.procs').read_text().split(), 'memory control')

    def config(self, i, user):
        port = free_port()
        while port in self.used:
            port = free_port()
        self.used.add(port)
        self.seq += 1
        path = self.work/f'client-{self.seq}.json'
        c = json_read(self.work/'exports'/self.users[user]/('xray.json' if not i else 'hysteria.json'))
        if i == 0:
            c['inbounds'][0]['port'] = port
            args = ['run', '-config']
        else:
            c['socks5']['listen'] = '127.0.0.1:'+str(port)
            args = ['client', '-c']
        json_write(path, c)
        return port, ['env', 'GOMAXPROCS=1', self.tools[i], *args, path]

    def launch(self, cfg, procs=None):
        port, cmd = cfg
        p = (procs or self.procs).start('client'+str(port), cmd)
        ready(p, port)
        return port

    def usage(self):
        stats = dict(line.split() for line in (self.group/'cpu.stat').read_text().splitlines())
        return dict(seconds=round(TICK(), 4), cpu_us=int(stats['usage_usec']),
                    mib=round(int((self.group/'memory.current').read_text())/2**20, 3),
                    peak_mib=round(int((self.group/'memory.peak').read_text())/2**20, 3),
                    fd=sum(len(list(Path('/proc',str(p.pid),'fd').iterdir())) for p in self.servers))


@contextlib.contextmanager
def lab(cpu, users, handler=Echo, external=False):
    with (tempfile.TemporaryDirectory() as tmp, fixture(Path(tmp), tls=True) as tls,
          listener(Service, handler) as tcp, listener(socketserver.UDPServer, UDP) as udp,
          server_group() as group, contextlib.closing(Processes(Path(tmp))) as procs):
        b = Lab(Path(tmp), cpu, group, procs, tls, tcp, udp, users)
        if not external:
            for i in (0, 1):
                b.start(i)
            time.sleep(.6)
            b.verify()
        yield b


@contextlib.contextmanager
def shape(b, rtt=100, jitter=0, loss=0, rate=100, queue_limit=10000):
    # Use separate downstream/upstream queues, shared by all accounts and protocols.
    # Only encrypted transport ports are selected. Neither SOCKS nor the target is shaped.
    run('tc','qdisc','add','dev','lo','root','handle','1:','prio','bands','3','priomap',*(['0']*16))
    try:
        for band, field in ((2,'sport'), (3,'dport')):
            params = ['delay',f'{rtt/2:g}ms']
            if jitter:
                params += [f'{jitter}ms']
            if loss:
                params += ['loss',f'{loss}%']
            params += ['rate',f'{rate}mbit']
            run('tc','qdisc','add','dev','lo','parent',f'1:{band}','handle',f'{band}0:',
                'netem','limit',str(queue_limit),*params)
            for proto, port in zip((6,17),b.transport):
                run('tc','filter','add','dev','lo','protocol','ip','parent','1:', 'prio','1',
                    'u32','match','ip','protocol',str(proto),'0xff',
                    'match','ip',field,str(port),'0xffff','flowid',f'1:{band}')
        yield
    finally:
        run('tc','qdisc','del','dev','lo','root')


def usage_delta(a,b):
    return dict(server_cpu=round((b['cpu_us']-a['cpu_us'])/(b['seconds']-a['seconds'])/10000, 3),
                mem_mib=b['mib'], peak_mib=b['peak_mib'], fd=b['fd'])
