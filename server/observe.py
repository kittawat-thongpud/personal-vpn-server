"""Read-only Linux socket metrics. Run in one service network namespace.

Output contains no addresses, devices, peer IDs, socket IDs or process names.
Use --hysteria-pid with the host PID inside the same network namespace.
--direct-only confirms the stock, single-listener direct egress profile.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time


def read(*args):
    return subprocess.check_output(['ss',*args],text=True,timeout=4,stderr=subprocess.PIPE,
                                   env={**os.environ,'LC_ALL':'C'})


def counter(line,pattern):
    match=re.search(pattern,line)
    return int(match[1]) if match else 0


def identity(line):
    match=re.search(r'\bino:(\d+)\s+sk:([0-9a-fA-F]+)',line)
    return match.groups() if match and int(match[1]) and int(match[2],16) else None


def udp_rows(output):
    """Keep only lifetime, shape and kernel counters. Never retain endpoints."""
    result = {}
    duplicates = set()
    unknown = 0
    for line in output.splitlines():
        parts=line.split()
        state = None
        if parts and parts[0] in ('udp', 'udp6'):
            parts = parts[1:]
        if parts and not parts[0].isdigit():
            state = parts[0]
            parts=parts[1:]
        if len(parts)<4 or not parts[0].isdigit() or not parts[1].isdigit():
            unknown+=1
            continue
        host, sep, port = parts[2].rpartition(':')
        key=identity(line)
        buf=re.search(r'skmem:\(r\d+,rb(\d+),[^)]*,d(\d+)\)',line)
        if not key or not sep or not port.isdigit() or not (0 < int(port) <= 65535) or not buf:
            unknown+=1
            continue
        if key in result or key in duplicates:
            unknown += 1 + int(key in result)
            result.pop(key, None)
            duplicates.add(key)
            continue
        unconnected = state == 'UNCONN' and parts[3] in ('*:*','0.0.0.0:*','[::]:*',':::*')
        wildcard = host in ('*','0.0.0.0','[::]','::')
        result[key] = (int(port), unconnected, wildcard, int(buf[1]), int(buf[2]))
    return result, unknown


def udp_snapshot(listener,verified=None):
    """Phase 5 compatibility. Port maps are only for isolated, disjoint fixtures."""
    rows, unknown = udp_rows(read('-HuanmeO'))
    result = {}
    for key,(port,_,_,budget,drops) in rows.items():
        # "forward" requires an exact fixture mapping. In production a
        # transient resolver or another socket can also use a high port.
        group='listener' if port==listener else 'forward' if verified and port in verified else 'other'
        result[key]=(group,budget,drops)
    return result,unknown


# Hysteria app/v2.13.0, Linux amd64 and arm64. Match the distribution pins.
DIRECT_BINARIES = {
    '907ba8c9693edb104b20582681fb7dc15639d5b64a9cbb616a7b539190a86691',
    'a68a61a84452ca250ce0368202521965ca9cc9d801a404f1dc9008ac6cf677a7',
}


class ScopeError(Exception):
    """Only fixed diagnostic codes may be printed by the CLI."""


def process_identity(proc):
    if (proc/'ns/net').stat().st_ino != Path('/proc/self/ns/net').stat().st_ino:
        raise ScopeError('wrong_network_namespace')
    # Field 22, past a parenthesized comm which can itself contain spaces and ')'.
    fields = (proc/'stat').read_bytes().rsplit(b') ', 1)[-1].split()
    if len(fields) < 20 or not fields[19].isdigit():
        raise ScopeError('process_identity_unavailable')
    exe = (proc/'exe').stat()
    return fields[19], exe.st_dev, exe.st_ino, exe.st_size, exe.st_mtime_ns


def socket_fds(proc):
    sockets = set()
    for entry in (proc/'fd').iterdir():
        try:
            link = os.readlink(entry)
        except FileNotFoundError:
            continue  # A transient FD can close during the scan.
        match = re.fullmatch(r'socket:\[(\d+)\]', link)
        if match:
            sockets.add((entry.name, match[1]))
    return sockets


def attribute(rows, listener, stable_inodes, ephemeral):
    lo, hi = ephemeral
    candidates = [key for key,(port,unconn,_,_,_) in rows.items()
                  if key[0] in stable_inodes and unconn and port == listener]
    if len(candidates) != 1:
        raise ScopeError('missing_or_ambiguous_listener')
    result = {}
    for key,(port,unconn,wildcard,budget,drops) in rows.items():
        role = 'other'
        if key == candidates[0]:
            role = 'listener'
        elif (lo <= port <= hi and port != listener and key[0] in stable_inodes
              and unconn and wildcard):
            # Only the pinned default direct implementation opens an unconnected
            # wildcard socket for each UDP session. Connected DNS stays other.
            role = 'forward'
        result[key] = role, budget, drops
    return result, candidates[0]


class HysteriaObserver:
    def __init__(self, pid, listener, direct_only):
        self.proc = Path('/proc') / str(pid)
        self.listener = listener
        self.listener_key = None
        self.identity = process_identity(self.proc)
        self.ephemeral = (1, 0)  # Empty unless the direct profile was confirmed.
        if direct_only:
            with (self.proc/'exe').open('rb') as stream:
                digest = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024*1024), b''):
                    digest.update(chunk)
            if digest.hexdigest() not in DIRECT_BINARIES:
                raise ScopeError('unsupported_hysteria_binary')
            # Read only enough to confirm the subcommand. Never read the config.
            with (self.proc/'cmdline').open('rb', buffering=0) as command:
                prefix = command.read(4096).partition(b'\0')[2]
            if not prefix.startswith(b'server\0'):
                raise ScopeError('not_hysteria_server')
            limits = Path('/proc/sys/net/ipv4/ip_local_port_range').read_text().split()
            if len(limits) != 2 or not all(x.isdigit() for x in limits) or not 0 < int(limits[0]) <= int(limits[1]) <= 65535:
                raise ScopeError('invalid_ephemeral_range')
            self.ephemeral = tuple(map(int, limits))

    def snapshot(self):
        if process_identity(self.proc) != self.identity:
            raise ScopeError('service_changed')
        before = socket_fds(self.proc)
        rows, skipped = udp_rows(read('-HuanmeO'))
        after = socket_fds(self.proc)
        if process_identity(self.proc) != self.identity:
            raise ScopeError('service_changed')
        stable = {inode for _, inode in before & after}
        unstable = {inode for _, inode in before ^ after} - stable
        for key in list(rows):
            if key[0] in unstable:
                del rows[key]
                skipped += 1
        mapped, listener_key = attribute(rows, self.listener, stable, self.ephemeral)
        if self.listener_key is not None and listener_key != self.listener_key:
            raise ScopeError('listener_replaced')
        self.listener_key = listener_key
        return mapped, skipped


def udp_delta(before,after):
    a,missing_before=before
    b,missing_after=after
    out=dict(closed=len(a.keys()-b.keys()),opened=len(b.keys()-a.keys()),
             untracked=missing_before+missing_after,resets=0)
    for group in ['listener','forward','other']:
        current=[size for role,size,_ in b.values() if role==group]
        dropped=matched=0
        for key in a.keys() & b.keys():
            if b[key][0]!=group:
                continue
            if a[key][0]!=group or b[key][2]<a[key][2]:
                out['resets']+=1
                continue
            dropped+=b[key][2]-a[key][2]
            matched+=1
        out[group]=dict(open=len(current),matched=matched,drops=dropped,
                        rb_min=min(current,default=None),rb_max=max(current,default=None))
    return out


def receive_errors():
    """Namespace context only. These counters cannot identify a socket."""
    values = {'ipv4': None, 'ipv6': None}
    try:
        rows = [line.split() for line in Path('/proc/net/snmp').read_text().splitlines()
                if line.startswith('Udp:')]
        if len(rows) == 2 and len(rows[0]) == len(rows[1]) and 'RcvbufErrors' in rows[0]:
            value = rows[1][rows[0].index('RcvbufErrors')]
            if value.isdigit():
                values['ipv4'] = int(value)
    except OSError:
        pass
    try:
        for line in Path('/proc/net/snmp6').read_text().splitlines():
            pair = line.split()
            if len(pair) == 2 and pair[0] == 'Udp6RcvbufErrors' and pair[1].isdigit():
                values['ipv6'] = int(pair[1])
    except OSError:
        pass
    return values


def udp_report(before, after, mode, previous_errors, errors):
    metrics = udp_delta(before, after)
    metrics['attribution'] = mode
    if mode != 'stock_direct_profile':
        metrics['forward'] = None
    metrics['partial'] = any(metrics[k] for k in ('opened', 'closed', 'untracked', 'resets'))
    deltas = {}
    for family, value in errors.items():
        old = previous_errors[family]
        deltas[family] = value - old if old is not None and value is not None and value >= old else None
    metrics['rcvbuf_errors'] = deltas
    # Separate reads and different kernel counters. Never assign a gap to
    # a particular role or silently equate a missing family with zero.
    metrics['rcvbuf_comparison'] = 'unavailable'
    if None not in deltas.values():
        observed = sum(metrics[k]['drops'] for k in ('listener', 'forward', 'other') if metrics[k])
        metrics['rcvbuf_comparison'] = 'equal' if sum(deltas.values()) == observed else 'different'
    return metrics


def tcp_snapshot(port):
    return tcp_parse(read('-HntieO','state','established','sport','=',':'+str(port)))


def tcp_parse(output):
    data={}
    skipped=0
    for line in output.splitlines():
        key=identity(line)
        rtt=re.search(r'\brtt:([\d.]+)/',line)
        # iproute2 ss omits each zero-valued last-data timer. Require
        # actual TCP_INFO counters before interpreting a missing timer as 0.
        gaps=[counter(line,r'\blast'+side+r':(\d+)') for side in ('snd','rcv')]
        if not key or not rtt or not re.search(r'\bsegs_out:\d+',line):
            skipped+=1
            continue
        data[key]=(float(rtt[1]),min(gaps),counter(line,r'\bretrans:\d+/(\d+)'),
                   counter(line,r'\bsegs_out:(\d+)'))
    return data,skipped


def tcp_delta(before,after):
    a,ma=before
    b,mb=after
    result=dict(opened=len(b.keys()-a.keys()),closed=len(a.keys()-b.keys()),
                untracked=ma+mb,resets=0,retrans=0,out=0)
    for key in a.keys() & b.keys():
        rx=b[key][2]-a[key][2]
        tx=b[key][3]-a[key][3]
        if min(rx,tx)<0:
            result['resets']+=1
            continue
        result['retrans']+=rx
        result['out']+=tx
    result['retrans_per_100_out']=round(result['retrans']*100/result['out'],4) if result['out'] else None
    for label in ['all','active','idle']:
        values=sorted(rtt for rtt,gap,_,_ in b.values() if label=='all' or (gap<=5000)==(label=='active'))
        result[label]=dict(n=len(values),p50=round(statistics.median(values),3) if values else None,
                           p95=values[math.ceil(.95*len(values))-1] if values else None)
    return result


def assess(history):
    """Advisory only. A missing payload observation differs from a failed challenge."""
    if len(history)<3:
        return 'unknown'
    last=history[-3:]
    payload=[ok for tick in last for ok in tick['apps'] if ok is not None]
    healthy=any(any(tick['monitors']) for tick in last)
    if not payload:
        return 'no_recent_payload' if healthy else 'unknown'
    if not any(payload):
        return 'unavailable'
    if not all(payload):
        return 'partial'
    return 'ok' if healthy else 'observer_fault'


def collect(args):
    if args.hysteria_pid is not None:
        grab = HysteriaObserver(args.hysteria_pid, args.port, args.direct_only).snapshot
        mode = 'stock_direct_profile' if args.direct_only else 'owned_listener_only'
    else:
        def grab():
            return udp_snapshot(args.port)
        mode = 'port_only'
    prev_udp, prev_errors, prev_tcp = grab(), receive_errors(), tcp_snapshot(args.port)
    start = time.monotonic()
    for _ in range(args.samples):
        time.sleep(args.seconds)
        udp, errors, tcp = grab(), receive_errors(), tcp_snapshot(args.port)
        end = time.monotonic()
        print(json.dumps(dict(elapsed_ms=round(1000*(end-start)),
                              udp=udp_report(prev_udp, udp, mode, prev_errors, errors),
                              tcp=tcp_delta(prev_tcp, tcp))), flush=True)
        prev_udp, prev_errors, prev_tcp, start = udp, errors, tcp, end


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=443)
    parser.add_argument('--samples',type=int,default=12)
    parser.add_argument('--seconds',type=int,default=5)
    parser.add_argument('--hysteria-pid', type=int, help='host PID of the Hysteria server')
    parser.add_argument('--direct-only', action='store_true',
                        help='confirm a stock, single-listener server with default direct UDP egress')
    args=parser.parse_args()
    if not 0<args.port<65536 or not 1<=args.samples<=3600 or not 1<=args.seconds<=300:
        parser.error('invalid sampling limit')
    if args.hysteria_pid is not None and args.hysteria_pid <= 0:
        parser.error('invalid service PID')
    if args.direct_only and args.hysteria_pid is None:
        parser.error('--direct-only requires --hysteria-pid')
    try:
        collect(args)
    except ScopeError as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    except (OSError, subprocess.SubprocessError, ValueError):
        print(json.dumps({'error': 'observation_unavailable'}), file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':
    sys.exit(main())
