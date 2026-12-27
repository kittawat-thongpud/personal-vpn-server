"""Isolate Hysteria forwarding and listener receive budgets in disposable CI."""
import contextlib
import os
import itertools
import socket
import sys

from integration import Processes
from phase1_lab import PROJECT,TICK,millis,check,parallel,probe,save
from phase1_mixed import allocate_window
from phase4_lab import BASE,Engine,document,lab,path,restart,sandbox,sockets
from phase4_udp import make_flow,seed,verify_budget,sample
from phase5_udp import candidate
from phase64_matrix import SIZES, LOADS, jobs, schedule

sys.path.insert(0,str(PROJECT))
from server.observe import udp_snapshot,udp_delta

# Separate the fixture destination from 12k probes and 15k+ relay
# ports. Different local addresses can bind the same numeric port.
targets=itertools.count(6000)
MIB=1<<20


def activate(b,set_rx,arm):
    f_kib,l_kib=SIZES[arm]
    b.tools[1]=b.images[int(arm!='stock')]
    check('PVPN_RX_PROFILE' not in os.environ,'external profile')
    try:
        # Every staging arm has the same ceiling; defaults and send limits stay pinned.
        if arm!='stock':
            set_rx(MIB)
            os.environ['PVPN_RX_PROFILE']=arm
        else:
            set_rx()
        restart(b,1)
    finally:
        os.environ.pop('PVPN_RX_PROFILE',None)
        set_rx()
    check(sockets()[b.transport[1]]['rb']==l_kib*1024,'listener readback')
    # verify_budget expects half the listener readback and the full forward readback.
    return l_kib*512,f_kib*1024


def after_burst(flow):
    """One bidirectional UDP echo per existing flow after the one-second drain."""
    local,relay,target,header,endpoint=flow
    token=os.urandom(64)
    start=TICK()
    try:
        local.sendto(header+token,relay)
        for sock,expected,source in ((target,token,endpoint),(local,header+token,relay)):
            while True:
                left=start+2-TICK()
                if left<=0:
                    return None
                sock.settimeout(left)
                data,peer=sock.recvfrom(2048)
                check(source==peer,'post-burst echo source')
                if len(data)==len(expected):
                    check(data==expected,'post-burst echo mismatch')
                    break
                check(len(data) in (1000,1010),'unexpected late frame')
            if sock is target:
                target.sendto(token,endpoint)
        return millis(start)
    except TimeoutError:
        return None


def window(b,set_rx,engine,arm,rep,n,up,load,seconds):
    allocate_window()
    listener,forward=activate(b,set_rx,arm)
    with path(b),contextlib.ExitStack() as stack:
        ps=stack.enter_context(contextlib.closing(Processes(b.work)))
        ports=parallel([engine.config(1,i) for i in range(n)],lambda c:engine.launch(c,ps))
        parallel(ports,lambda p:probe(p,b.tcp))
        endpoints=[make_flow(stack,p,next(targets)) for p in ports]
        try:
            if arm!='stock':
                set_rx(MIB)
            flows=parallel(endpoints,seed)
            # The default for unrelated sockets remains unchanged.
            stats=sockets()
            for flow in flows:
                target=flow[2]
                port=target.getsockname()[1]
                actual=target.getsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF)
                check(port<12000 and stats[port]['rb']==actual==BASE,
                      f"target budget: kernel={actual}, ss={stats[port]['rb']}")
            v=verify_budget(b,flows,up,forward,listener,forward)
            verified={flow[-1][1] for flow in flows}
            before=udp_snapshot(b.transport[1],verified)
            row=sample(b,flows,ports[rep%n],up,forward,load,seconds,listener,forward)
            result=udp_delta(before,udp_snapshot(b.transport[1],verified))
            for key,count in [('listener',1),('forward',n)]:
                check(result[key]['matched']==count,'missing socket identity '+str(result))
                check(result[key]['drops']==row['drops']['vpn' if key=='listener' else 'forward'],
                      'socket accounting mismatch '+str(result))
            row['observer']=result
            row['post_ms']=parallel(flows,after_burst)
        finally:
            set_rx()
        row.update(arm=arm,size=forward,listener_rb=v['listener_rb'],forward_rb=v['forward_rb'])
        print(arm,load,sum(row['counts']),row['drops'],flush=True)
        b.verify()
        return row


def main(name):
    pilot=name=='pilot-45-0'
    check(pilot or name in jobs(),'invalid job')
    role,count,r=name.split('-')
    n,rep=int(count),int(r)
    with sandbox() as (cpu,set_rx),lab(cpu,n) as b:
        doc=dict(**document(name),images=candidate(b),engine='singbox')
        engine=Engine(b,'singbox')
        plan=((LOADS[0],arm) for arm in SIZES) if pilot else schedule(role,rep)
        for load,arm in plan:
            up=(arm.startswith('l') if pilot else role=='front')
            row=window(b,set_rx,engine,arm,rep,n,up,load,2 if pilot else 6)
            doc['rows'].append(row)
            save(name,doc)


if __name__=='__main__':
    main(sys.argv[1])
