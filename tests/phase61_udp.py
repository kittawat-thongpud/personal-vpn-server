"""GitHub-only listener/forward attribution test in a fresh loopback namespace."""
import contextlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys

from integration import Processes
from phase1_lab import HOST, PROJECT, check, isolate, lab, metadata, parallel, save
from phase4_lab import BASE, lab as calibrated_lab, sandbox
from phase4_udp import make_flow, seed

sys.path.insert(0, str(PROJECT))
from server import observe as obs


def kernel():
    # Independent of ss and of the observer's FD scan. /proc/net/udp{,6}
    # provides local endpoints, inodes and cumulative kernel drop counts.
    result = {}
    for table in ('udp', 'udp6'):
        for line in Path('/proc/net', table).read_text().splitlines()[1:]:
            fields = line.split()
            host, port = fields[1].split(':')
            inode = fields[9]
            check(inode != '0' and inode not in result, 'ambiguous kernel row')
            result[inode] = (host, int(port, 16), int(fields[-1]))
    return result


def expected_roles(listener, flows):
    # The authenticated echo destinations know the real server source ports.
    # The instrument under test receives neither this map nor any peer info.
    ports = {f[-1][1] for f in flows}
    check(len(ports) == len(flows) and listener not in ports, 'unique forwarding ports')
    expected = {}
    for inode, (address, port, _) in kernel().items():
        if port == listener and address == '0100007F':
            expected[inode] = 'listener'
        elif port in ports and int(address, 16) == 0:
            expected[inode] = 'forward'
        else:
            expected[inode] = 'other'
    check(list(expected.values()).count('listener') == 1, 'kernel listener mapping')
    check(list(expected.values()).count('forward') == len(flows), 'kernel forwarding mapping')
    return expected


def observed(observer, expected):
    snapshot = observer.snapshot()
    entries, skipped = snapshot
    actual = {key[0]: v[0] for key, v in entries.items()}
    check(not skipped and len(actual) == len(entries), 'untracked socket')
    check(actual == expected, 'role mismatch against independent endpoints')
    return snapshot


def cli(pid, port, n):
    # Exercise the standalone stdin deployment path, without writing a script
    # inside the service or importing any of the test harness into the reader.
    source = (PROJECT/'server/observe.py').read_bytes()
    def run(owner):
        return subprocess.run([sys.executable, '-B', '-', '--hysteria-pid', str(owner),
                               '--direct-only', '--port', str(port), '--samples', '1', '--seconds', '1'],
                              input=source, capture_output=True, timeout=15)
    bad = run(os.getpid())
    check(bad.returncode == 1 and not bad.stdout and
          json.loads(bad.stderr) == {'error':'unsupported_hysteria_binary'}, 'foreign process accepted')
    reply = run(pid)
    check(reply.returncode == 0 and not reply.stderr, 'standalone observer failed')
    check(not any(s in reply.stdout for s in (HOST.encode(), b'127.0.0.', b'ino:', b'sk:',
                                              b'users:', b'pid=', b'/proc/', b'cmdline')), 'identifier leak')
    result = json.loads(reply.stdout)
    udp = result['udp']
    check(udp['attribution'] == 'stock_direct_profile' and not udp['partial'], 'standalone coverage')
    check(udp['listener']['matched'] == 1 and udp['forward']['matched'] == n, 'standalone matching')
    check(all(udp[k]['drops'] == 0 for k in ('listener','forward','other')), 'unexpected idle drops')
    return result


def fixture_socket(stack, address, port=0):
    family = socket.AF_INET6 if ':' in address else socket.AF_INET
    sock = stack.enter_context(socket.socket(family, socket.SOCK_DGRAM))
    sock.bind((address, port))
    return sock


def fill(sender, dest, inode):
    # Force queue saturation without changing host buffer settings. Each
    # destination is bound locally and the namespace has no external link.
    check(dest[0] in ('127.0.0.1', '127.0.0.2', '::1', HOST), 'nonlocal destination')
    start = kernel()[inode][2]
    for _ in range(64):
        for _ in range(512):
            sender.sendto(b'x'*1200, dest)
        if kernel()[inode][2] > start:
            return
    raise RuntimeError('local receive queue did not overflow')


@contextlib.contextmanager
def frozen(processes):
    # Only Popen handles created by this fixture. Resume in reverse order
    # (server before clients) even when a counter assertion fails.
    with contextlib.ExitStack() as cleanup:
        for process in processes:
            process.send_signal(signal.SIGSTOP)
            cleanup.callback(process.send_signal, signal.SIGCONT)
            check(os.WIFSTOPPED(os.waitpid(process.pid, os.WUNTRACED)[1]), 'fixture did not pause')
        yield


def qualify(b, clients, flows, stack, observer, initial, profile):
    proc, port = b.servers[1], b.transport[1]
    # Same port on a different address, a wildcard high port, an established
    # UDP socket and unrelated IPv6 traffic must never be assigned to Hysteria.
    collision = fixture_socket(stack, '127.0.0.2', port)
    foreign = fixture_socket(stack, '0.0.0.0')
    ipv6 = fixture_socket(stack, '::1')
    sender = fixture_socket(stack, '127.0.0.1')
    sender6 = fixture_socket(stack, '::1')
    connected = fixture_socket(stack, '127.0.0.1')
    connected.connect(collision.getsockname())
    expected = expected_roles(port, flows)
    for sock in (collision, foreign, ipv6, connected):
        check(expected[str(os.fstat(sock.fileno()).st_ino)] == 'other', 'negative control mapping')
    ready = observed(observer, expected)
    opening = obs.udp_delta(initial, ready)
    check(opening['listener']['matched'] == 1 and opening['forward']['open'] == len(flows)
          and opening['forward']['matched'] == 0 and opening['opened'] >= len(flows)
          and opening['forward']['drops'] == 0, 'first sample charged to new flows')
    conservative = obs.HysteriaObserver(proc.pid, port, False).snapshot()
    check(not any(role == 'forward' for role, _, _ in conservative[0].values()), 'unconfirmed scope')
    quiet = cli(proc.pid, port, len(flows))
    if profile == 'phase4':
        for role, size in [('listener', BASE*2), ('forward', BASE)]:
            group = quiet['udp'][role]
            check(group['rb_min'] == group['rb_max'] == size, 'effective receive buffer mismatch')
    by_port = {p:ino for ino, (_,p,_) in kernel().items() if expected[ino] == 'forward'}
    listener = next(ino for ino in expected if expected[ino] == 'listener')
    windows = {}

    def window(scenario, groups):
        before = observed(observer, expected)
        first, start = kernel(), obs.receive_errors()
        if scenario == 'active':
            echoed = parallel([f[:4] for f in flows], seed)
            check([f[-1] for f in echoed] == [f[-1] for f in flows], 'echo session changed')
        else:
            if 'other' in groups:
                for sock, tx in [(collision,sender), (ipv6,sender6)]:
                    fill(tx, sock.getsockname(), str(os.fstat(sock.fileno()).st_ino))
            if 'forward' in groups:
                for _, _, target, _, endpoint in flows:
                    fill(target, endpoint, by_port[endpoint[1]])
            if 'listener' in groups:
                fill(sender, ('127.0.0.1', port), listener)
        after = observed(observer, expected)
        last, end = kernel(), obs.receive_errors()
        check(first.keys() == last.keys() == expected.keys(), 'unexpected socket churn')
        metrics = obs.udp_report(before, after, 'stock_direct_profile', start, end)
        check(not metrics['partial'], 'incomplete observation')
        truth = {}
        for role in ('listener','forward','other'):
            inodes = [i for i in expected if expected[i] == role]
            truth[role] = sum(last[i][2]-first[i][2] for i in inodes)
            check((truth[role] > 0) == (role in groups), 'wrong queue overflowed in '+scenario)
            check(metrics[role]['matched'] == len(inodes), 'identity mismatch in '+scenario)
            check(metrics[role]['drops'] == truth[role],
                  f"{scenario} {role} ss={metrics[role]['drops']} proc={truth[role]}")
        # Only assert equality in these controlled queue overflows.
        values = metrics['rcvbuf_errors']
        check(metrics['rcvbuf_comparison'] == 'equal' and None not in values.values()
              and sum(values.values()) == sum(truth.values()), 'namespace accounting mismatch in '+scenario)
        if 'other' in groups:
            check(values['ipv6'] > 0, 'missing IPv6 negative control')
        windows[scenario] = dict(kernel_deltas=truth, observer=metrics)
        print(scenario, truth, 'matched')

    window('active', ())
    # Quiesce authenticated clients after the live echo. Otherwise a delayed
    # QUIC ACK may land between the ss and proc reads of a full listener.
    peers = [client for client, _ in clients.items]
    check(len(peers) == len(flows), 'unexpected client pool')
    with frozen([*peers, proc]):
        window('quiet', ())
        window('unrelated', ('other',))
        window('forward', ('forward',))
        window('listener', ('listener',))
        window('mixed', ('listener','forward','other'))
    b.verify()
    return dict(cli=quiet, opening=opening, windows=windows)


@contextlib.contextmanager
def environment(n, profile):
    if profile == 'phase4':
        with sandbox() as (cpu, _), calibrated_lab(cpu, n) as b:
            yield b
    else:
        os.unshare(os.CLONE_NEWNET)
        check(os.stat('/proc/self/ns/net').st_ino != os.stat('/proc/1/ns/net').st_ino, 'isolation')
        with lab(isolate(), n) as b:
            yield b


def main(n, profile):
    check(n in (1,5,20) and profile in ('hosted', 'phase4') and sys.platform == 'linux' and os.geteuid() == 0 and
          os.environ.get('GITHUB_ACTIONS') == 'true' and
          os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted', 'hosted CI only')
    with environment(n, profile) as b, contextlib.ExitStack() as stack:
        observer = obs.HysteriaObserver(b.servers[1].pid, b.transport[1], True)
        initial = observer.snapshot()
        # The calibrated lab instruments b.procs.start for servers and
        # b.launch for clients. Keep their capability drops independent.
        clients = stack.enter_context(contextlib.closing(Processes(b.work)))
        ports = [b.launch(b.config(1, i), clients) for i in range(n)]
        flows = parallel([make_flow(stack, p, 10000+i) for i,p in enumerate(ports)], seed)
        result = qualify(b, clients, flows, stack, observer, initial, profile)
    save(f'udp-{profile}-{n}', dict(sha=metadata()['sha'], users=n, profile=profile, **result))


if __name__ == '__main__':
    main(int(sys.argv[1]), sys.argv[2])
