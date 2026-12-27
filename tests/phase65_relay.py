"""Hosted fixture for the client-side UDP association, with a fixed QUIC listener."""
import contextlib
import select
import socket
import struct
import sys
from pathlib import Path

from integration import socks_request
from phase1_lab import HOST, TICK, check, parallel, save
from phase1_mixed import bind_probe
from phase65_soak import (BASE, MIB, Processes, activate, allocate_window, changes, identify,
                          lab, launch, metadata, path, process_stats, readbacks, sample,
                          sandbox, seed, targets)
from phase65_relay_plan import CASES, OFFERS, SECONDS, jobs, plan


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
            before = identify(b,flows,pids,forward,kb*1024)
            rb = readbacks(before)
            check(len(rb['client_other'])==n, 'client transport count')
            t0 = TICK()
            resources = [process_stats(p) for p in pids]
            udp = udp_counters()
            row = sample(b,flows,ports[rep%n],True,forward,offer,duration,listener,forward)
            during = TICK()-t0
            end = [process_stats(p) for p in pids]
            delta = changes(before,identify(b,flows,pids,forward,kb*1024))
            for label,field in [('relay','relay'),('reader','readers'),
                                ('listener','vpn'),('forward','forward')]:
                check(delta[label]==row['drops'][field], 'kernel parity '+label)
            late = late_packets(flows, 1)
            full = changes(before,identify(b,flows,pids,forward,kb*1024))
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
