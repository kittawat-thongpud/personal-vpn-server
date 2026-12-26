"""WAN factorial and longer, mixed-protocol controls. Data and destinations stay inside the netns."""
import contextlib
import itertools
import os
from pathlib import Path
import random
import re
import select
import socket
import struct
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from integration import Processes, exact, socks_request
from phase1_lab import (HOST, NAMES, TICK, TCP, check, connect, isolate, lab, metadata, millis,
                        parallel, request, run, save, shape, summary, usage_delta)

BLOCK = os.urandom(16384)
RTTS = [30, 100, 200, 300]
LOSSES = [0, .3, 1, 3, 5]
RATES = [10, 50, 100, 500]
USERS = [1, 2, 5, 10, 20]
JITTER = [5, 20, 50]


class Stream(TCP):
    def handle(self):
        s = self.request
        s.settimeout(8)
        try:
            if s.recv(1, socket.MSG_PEEK) == b'D':
                exact(s,1)
                while True:
                    s.sendall(BLOCK)
            else:
                super().handle()
        except OSError:
            pass


def wait_until(t):
    time.sleep(max(0, t-TICK()))


def download(sock, start, end):
    received = 0
    first = None
    wait_until(start)
    if not sock:
        return [0, None, 'no_connection']
    with sock:
        try:
            sock.settimeout(.5)
            sock.sendall(b'D')
            while TICK() < end:
                try:
                    data = sock.recv(65536)
                except socket.timeout:
                    continue
                if not data:
                    return [received, first, 'closed']
                if TICK() > end:
                    break
                # Verify the whole byte stream even on partial TCP reads.
                at = received % len(BLOCK)
                check(data == REPEAT[at:at+len(data)], 'bulk content mismatch')
                if first is None:
                    first = millis(start)
                received += len(data)
            return [received, first, 'ok' if received else 'no_bytes']
        except OSError as ex:
            return [received, first, type(ex).__name__]


REPEAT = BLOCK*5


def interactive(sock, start, end):
    samples = []
    wait_until(start)
    if not sock:
        return dict(samples=[], status='unavailable')
    with sock:
        try:
            while TICK() < end:
                sock.settimeout(3)
                t = TICK()
                request(sock, False)
                samples.append(millis(t))
                wait_until(t+.05)
        except OSError as ex:
            return dict(samples=samples, status=type(ex).__name__)
    return dict(samples=samples, status='ok')


# The proxy clients bind ephemeral QUIC and SOCKS sockets on the same loopback
# host. A delayed datagram for an old client can arrive at a reused port.
# Assign a unique UDP probe port per trial outside that allocator instead.
probe_ports = itertools.count(12000)
windows = itertools.count()


def allocate_window():
    # In the isolated Actions network namespace, separate the whole ephemeral
    # pool per window, including the server UDP egress and client QUIC ports.
    check(os.environ.get('GITHUB_ACTIONS')=='true' and
          os.stat('/proc/self/ns/net').st_ino!=os.stat('/proc/1/ns/net').st_ino and
          socket.if_nameindex()==[(1,'lo')], 'requires isolated CI network')
    low=15000+next(windows)*800
    high=low+799
    check(high<=65535,'too many windows in a single namespace')
    path=Path('/proc/sys/net/ipv4/ip_local_port_range')
    path.write_text(f'{low} {high}\n')
    check(list(map(int,path.read_text().split()))==[low,high],'ephemeral isolation')
    return [low,high]


def bind_probe(d):
    low = int(Path('/proc/sys/net/ipv4/ip_local_port_range').read_text().split()[0])
    chosen = next(probe_ports)
    check(chosen < low, 'probe port overlaps ephemeral range')
    d.bind(('127.0.0.1',chosen))


def video(proxy, target, start, end):
    # 25 paced, bidirectional 1000-byte datagrams/s. Each carries a unique ID.
    sent = {}
    samples = {}
    reordered = 0
    highest = -1
    status = 'ok'
    try:
        control, relay = socks_request(proxy, 0, command=3)
        with control, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as d:
            if relay[0] in ('0.0.0.0','::'):
                relay = ('127.0.0.1',relay[1])
            try:
                bind_probe(d)
            except OSError as exc:
                raise RuntimeError('UDP probe allocation failed') from exc
            header = b'\0\0\0\1'+socket.inet_aton(HOST)+struct.pack('!H',target)
            data = os.urandom(996)
            wait_until(start)
            next_at = start
            while TICK() < end+1:
                now = TICK()
                if next_at < end and now >= next_at and now < end:
                    seq = len(sent)
                    sent[seq] = now
                    d.sendto(header+struct.pack('!I',seq)+data, relay)
                    next_at = start+len(sent)*.04
                timeout = max(0,min(next_at if next_at<end else end+1, end+1)-TICK())
                if select.select([d],[],[],timeout)[0]:
                    pkt, sender = d.recvfrom(2048)
                    if not (sender==relay and len(pkt)==1010 and pkt[:10]==header and pkt[14:]==data):
                        # Never include payloads, addresses or credentials in an error.
                        raise RuntimeError('UDP content mismatch '+str(dict(
                            size=len(pkt),from_relay=sender==relay,from_target_port=sender[1]==target,
                            prefix_ok=pkt[:4]==header[:4],header_ok=pkt[:10]==header,
                            body_ok=pkt[14:]==data,sent=len(sent),received=len(samples))))
                    seq = struct.unpack('!I',pkt[10:14])[0]
                    check(seq in sent, 'unexpected frame')
                    if seq not in samples:
                        samples[seq] = millis(sent[seq])
                        reordered += int(seq < highest)
                        highest = max(highest,seq)
                if TICK()>=end and len(sent)==len(samples):
                    break
    except OSError as ex:
        status = type(ex).__name__
    # Adjacent transmitted sequence numbers only. Missing frames count toward loss.
    delta = [round(abs(samples[i]-samples[i-1]),3) for i in samples if i-1 in samples]
    return dict(sent=len(sent), received=len(samples), reordered=reordered,
                rtt=summary(list(samples.values())), abs_delta=summary(delta), status=status)


def trial(b, participants, rtt, jitter, loss, rate, duration, queue_limit=10000, shaper=shape):
    ports=allocate_window()
    with shaper(b,rtt,jitter,loss,rate,queue_limit), contextlib.closing(Processes(b.work)) as clients:
        cfgs = [b.config(proto,j) for j,proto in enumerate(participants)]
        # Do not let failures disappear from the per-user throughput vector.
        barrier = threading.Barrier(len(cfgs),timeout=20)
        def launch(cfg):
            barrier.wait()
            start = TICK()
            port = None
            try:
                port = b.launch(cfg,clients)
                with connect(port,b.tcp) as s:
                    s.settimeout(5)
                    request(s,True)
                return port, millis(start), 'ok'
            except (OSError,RuntimeError) as ex:
                if isinstance(ex,RuntimeError) and 'Core exited' not in str(ex) and 'listener' not in str(ex):
                    raise
                return port, None, type(ex).__name__
        auth = parallel(cfgs,launch)
        def get_stream(cred):
            if not cred[0]:
                return None
            try:
                return connect(cred[0], b.tcp)
            except OSError:
                return None
        sockets = parallel(auth,get_stream)
        port = next((a[0] for a in auth if a[0]),None)
        echo = None
        idle = []
        if port:
            try:
                echo = connect(port,b.tcp)
                echo.settimeout(4)
                request(echo, True)
                for _ in range(4):
                    mark = TICK()
                    request(echo,False)
                    idle.append(millis(mark))
            except OSError:
                if echo:
                    echo.close()
                echo = None
        initial = b.usage()
        with ThreadPoolExecutor(max_workers=len(auth)+2) as pool:
            start = TICK()+.20
            end = start+duration
            streams = [pool.submit(download,s,start,end) for s in sockets]
            rtt_task = pool.submit(interactive,echo,start,end)
            udp_task = pool.submit(video,port,b.udp,start,end) if port else None
            wait_until(start)
            initial = b.usage()
            wait_until(end)
            final = b.usage()
            received = [t.result() for t in streams]
            rtts = rtt_task.result()
            call = udp_task.result() if udp_task else dict(sent=0,received=0,status='unavailable',
                                                            reordered=0,rtt={'n':0},abs_delta={'n':0})
        b.verify()
        sizes = [x[0] for x in received]
        denom = len(auth)*sum(v*v for v in sizes)
        if hasattr(shaper,'counters'):
            queues,expected_queues=shaper.counters()
        else:
            queues = re.findall(r'netem (\d+):.*?Sent \d+ bytes (\d+) pkt \(dropped (\d+)',run('tc','-s','qdisc','show','dev','lo'),re.S)
            expected_queues=2 if shaper is shape else 2*len(participants)
        check(len(queues)==expected_queues, 'missing netem counters')
        if shaper is not shape:
            check(all(int(sent)>0 for _,sent,_ in queues),'inactive account link')
        return dict(port_range=ports,idle_ms=idle,queues=queues,n=len(auth),
                    rtt=rtt,jitter=jitter,loss=loss,rate=rate,seconds=duration,
                    protocols=participants,auth_ms=[a[1] for a in auth], auth_status=[a[2] for a in auth],
                    downloads=received, goodput_mbps=round(8*sum(sizes)/1e6/duration,4),
                    jain=round(sum(sizes)**2/denom,5) if denom else None,
                    echo=rtts,video=call,**usage_delta(initial,final))


def matrix(mode):
    # 4 RTTs x 5 loss settings x 2 transports per shard, with a unique shard for each pair.
    if mode.startswith('pilot-'):
        p = int(mode[-1])
        return [([p]*n,r,j,l,rate,6) for n,r,j,l,rate in
                [(1,100,0,0,50),(5,100,5,.3,10),(20,300,50,5,500),(2,30,20,1,100)]]
    if mode.startswith('grid-'):
        _, proto, rtt, loss = mode.split('-')
        p, r, l = int(proto), RTTS[int(rtt)], LOSSES[int(loss)]
        return [([p]*n,r,j,l,rate,10) for n,j,rate in itertools.product(USERS,JITTER,RATES)]
    if mode.startswith('focus-'):
        _, kind, rep = mode.split('-')
        return [([int(kind)]*n if kind!='mix' else [(i+int(rep))%2 for i in range(n)],
                 100,jitter,.3,50,30) for n in USERS for jitter in (0,20) if n>1 or kind!='mix']
    raise ValueError(mode)


def main(mode):
    cpu = isolate()
    cases = matrix(mode)
    random.Random('phase1-'+mode).shuffle(cases)
    doc = dict(**metadata(),mode=mode, expected=len(cases),rows=[])
    with lab(cpu,20,Stream) as b:
        for args in cases:
            row = trial(b,*args)
            doc['rows'].append(row)
            save(mode,doc)
            print(len(doc['rows']),len(cases),row['n'],row['goodput_mbps'],row['jain'],
                  row['video']['received'],row['echo']['status'],flush=True)


if __name__=='__main__':
    main(sys.argv[1])
