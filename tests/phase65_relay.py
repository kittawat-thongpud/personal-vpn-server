"""Hosted fixture for the client-side UDP association, with a fixed QUIC listener."""
import contextlib
import os
import re
import select
import socket
import struct
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from integration import socks_request
from phase1_lab import HOST, TICK, check, parallel, run, save, summary, usage_delta
from phase1_mixed import bind_probe, wait_until
from phase4_lab import DELAY, counters
from phase4_udp import PACK, challenge, offer as send_load, receive, verify_budget
from phase65_soak import (BASE, MIB, Processes, activate, allocate_window, changes, identify,
                          lab, launch, metadata, path, process_stats, readbacks,
                          sandbox, seed, targets)
from phase65_relay_plan import CASES, OFFERS, SECONDS, jobs, plan
from server.observe import read, udp_rows


def relay_flow(stack, port, set_rx, requested):
    # QUIC already authenticated. Only create the SOCKS UDP association
    # in this interval. Verify identities and all effective sizes after seeding.
    set_rx(MIB, requested)
    try:
        control, relay = socks_request(port, 0, command=3)
        stack.enter_context(control)
    finally:
        set_rx()
    if relay[0] in ('0.0.0.0','::'):
        relay = ('127.0.0.1',relay[1])
    local = stack.enter_context(socket.socket(socket.AF_INET,socket.SOCK_DGRAM))
    bind_probe(local)
    target = stack.enter_context(socket.socket(socket.AF_INET,socket.SOCK_DGRAM))
    target.bind((HOST,next(targets)))
    header = b'\0\0\0\1'+socket.inet_aton(HOST)+struct.pack('!H',target.getsockname()[1])
    return local,relay,target,header


def udp_counters():
    lines = [s.split() for s in Path('/proc/net/snmp').read_text().splitlines()
             if s.startswith('Udp:')]
    stats = dict(zip(lines[0],lines[1],strict=True))
    return {k:int(stats[k]) for k in
            ('RcvbufErrors','InErrors','SndbufErrors','NoPorts','InDatagrams','OutDatagrams')}


def late_packets(flows, duration):
    # Only count datagrams reaching the same isolated destinations after
    # the normal drain. Do not convert them into verified goodput.
    readers = {flow[2]:flow[-1] for flow in flows}
    deadline = TICK()+duration
    n = 0
    while TICK()<deadline:
        ready = select.select(readers, [], [], max(0,deadline-TICK()))[0]
        for sock in ready:
            data, source = sock.recvfrom(2048)
            check(source == readers[sock] and len(data)==1000, 'late frame identity')
            n += 1
    return n


def snapshot(raw, identities, ports):
    # One kernel dump per boundary. The socket-cookie decoder and the
    # independent port decoder must agree on every measured socket.
    rows, unknown = udp_rows(raw)
    check(not unknown, 'counter parse')
    by_port = {}
    for line in raw.splitlines():
        items = line.split()
        if items[0] in ('udp','udp6'):
            items = items[1:]
        offset = 2 if items[0].isdigit() else 3
        port = int(items[offset].rsplit(':',1)[1])
        fields = re.search(r'skmem:\(([^)]+)\)',line).group(1).split(',')
        rb, tb, drop = [int(next(s[len(k):] for s in fields if s.startswith(k)))
                        for k in ('rb','tb','d')]
        check(port not in by_port, 'ambiguous counters')
        by_port[port] = rb,tb,drop
    current = {}
    totals = {}
    for group, pairs in identities.items():
        current[group] = []
        for key, rb, _ in pairs:
            port, _, _, budget, drop = rows[key]
            check(budget==rb, 'socket budget changed')
            current[group].append((key,budget,drop))
        if group=='client_other':
            continue
        check(len(pairs)==len(ports[group]), 'coverage')
        for (key,rb,drop),p in zip(current[group],ports[group],strict=True):
            check(rows[key][0]==p and by_port[p][::2]==(rb,drop), 'decoder parity '+group)
            if group in ('listener','forward'):
                check(by_port[p][1]==(2*BASE if group=='listener' else BASE),'send budget')
        totals[group] = sum(by_port[p][2] for p in ports[group])
    return current,totals


def measure(b, flows, tcp_port, load, duration, identities):
    label, rate, batch = load
    params = ['slot',str(batch)+'ms'] if batch else []
    run('tc','qdisc','replace','dev','ifb1','root','handle','10:','netem','limit','10000',
        'delay',DELAY,*params)
    ports = dict(listener=[b.transport[1]], forward=[f[-1][1] for f in flows],
                 relay=[f[1][1] for f in flows],
                 reader=[f[i].getsockname()[1] for f in flows for i in (0,2)])
    first, start_counts = snapshot(read('-HuanmeO'),identities,ports)
    q0 = counters()
    token = os.urandom(PACK-12)
    start = TICK()+.1
    finish = start+duration+1
    mem = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        rx = pool.submit(receive,flows,True,token,finish)
        tx = pool.submit(send_load,flows,True,token,rate,batch,duration,start)
        echo = pool.submit(challenge,tcp_port,b.tcp,start,duration)
        wait_until(start)
        usage = b.usage()
        while TICK()<finish:
            mem.append(int((b.group/'memory.current').read_text())/MIB)
            time.sleep(.05)
        end = b.usage()
        last, end_counts = snapshot(read('-HuanmeO'),identities,ports)
        q1 = counters()
        times = tx.result()
        received,copies = rx.result()
        probes = echo.result()
    n = len(flows)
    counts = [0]*n
    delay = {}
    for seq,(ts,stamp) in received.items():
        check(seq<len(times) and times[seq]==ts and stamp>=ts,'sequence or time')
        delay[seq] = round((stamp-ts)*1000,3)
        counts[seq%n] += 1
    jitter = [round(abs(x-delay[i-n]),3) for i,x in delay.items() if i-n in delay]
    check(times[-1]<start+duration+.1 and len(times)==round(rate*duration*125),'load shortfall')
    drops = {field:end_counts[group]-start_counts[group] for group,field in
             [('listener','vpn'),('forward','forward'),('relay','relay'),('reader','readers')]}
    queues = {k:[v-w for v,w in zip(q1[k],q0[k])] for k in q0}
    check(min(drops.values())>=0 and min(v[0] for v in queues.values())>0,'counter discontinuity')
    row = dict(load=label,rate=rate,batch=batch,seconds=duration,n=n,offered=len(times),
               sent_span_ms=round((times[-1]-times[0])*1000,2),counts=counts,duplicates=copies,
               wire_ms=summary(list(delay.values())),jitter_ms=summary(jitter),echo=probes,
               queues=queues,drops=drops,mem_max=round(max(mem),3),**usage_delta(usage,end))
    return row,first,changes(first,last)


def trial(b, set_rx, n, rep, offer, arm, kb, duration, hz):
    allocate_window()
    listener, forward = activate(b,set_rx,arm)
    check(listener==BASE, 'listener size')
    with path(b), contextlib.ExitStack() as stack:
        ps = stack.enter_context(contextlib.closing(Processes(b.work)))
        ports, pids = launch(b,ps,n)
        endpoints = [relay_flow(stack,p,set_rx,kb*1024) for p in ports]
        try:
            set_rx(MIB)
            flows = parallel(endpoints,seed)
            verify_budget(b,flows,True,forward,listener,forward)
            before = identify(b,flows,pids,forward,kb*1024)
            rb = readbacks(before)
            check(len(rb['client_other'])==n, 'client transport count')
            t0 = TICK()
            resources = [process_stats(p) for p in pids]
            udp = udp_counters()
            row,first,delta = measure(b,flows,ports[rep%n],offer,duration,before)
            during = TICK()-t0
            end = [process_stats(p) for p in pids]
            for label,field in [('relay','relay'),('reader','readers'),
                                ('listener','vpn'),('forward','forward')]:
                check(delta[label]==row['drops'][field], 'kernel parity '+label)
            late = late_packets(flows, 1)
            full = changes(first,identify(b,flows,pids,forward,kb*1024))
            verify_budget(b,flows,True,forward,listener,forward)
            check(all(full[k]>=v for k,v in delta.items()), 'drain boundary')
            snmp = {k:value-udp[k] for k,value in udp_counters().items()}
            tick_delta = [y[1]-x[1] for x,y in zip(resources,end)]
            check(min(tick_delta)>=0 and min(snmp.values())>=0, 'counter discontinuity')
            row.update(arm=arm,relay_kib=kb,rb=rb,kernel=delta,late=late,post_kernel=full,
                       snmp=snmp,clients_cpu=round(sum(tick_delta)*100/(hz*during),3),
                       max_client_cpu=round(max(tick_delta)*100/(hz*during),3),
                       clients_pages=sum(rss for rss,_ in end))
            b.verify()
            return row
        finally:
            set_rx()


def main(name):
    pilot = name == 'warm-5-0'
    check(pilot or name in jobs(), 'job')
    _,count,r = name.split('-')
    n,rep = int(count),int(r)
    with sandbox() as (cpu,set_rx), lab(cpu,n) as b:
        doc = metadata(b,name)
        schedule = [(OFFERS[6],a,k) for a,k in CASES] if pilot else plan(rep)
        for offer,arm,kb in schedule:
            row = trial(b,set_rx,n,rep,offer,arm,kb,3 if pilot else SECONDS,doc['hz'])
            doc['rows'].append(row)
            save(name,doc)
            print(name,offer[0],arm,kb,row['kernel'],row['offered']-sum(row['counts']),flush=True)


if __name__ == '__main__':
    main(sys.argv[1])
