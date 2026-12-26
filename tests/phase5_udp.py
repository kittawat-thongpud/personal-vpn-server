"""Compare stock and opt-in Hysteria builds without changing the system default."""
import contextlib
import hashlib
import os
import itertools
import socket
import shutil
import sys
from pathlib import Path

from integration import Processes
from phase1_lab import PROJECT,check,parallel,probe,save
from phase1_mixed import allocate_window
from phase4_lab import BASE,Engine,document,lab,path,restart,sandbox,sockets
from phase4_udp import LOADS,make_flow,seed,verify_budget,sample
from phase4_cross import LOADS as CONTROLS

sys.path.insert(0,str(PROJECT))
from server.observe import udp_snapshot,udp_delta

# Separate the fixture destination from 12k probes and 15k+ relay
# ports. Different local addresses can bind the same numeric port.
targets=itertools.count(10000)
MIB=1<<20
ARMS=['stock','rebuilt','forward','listener','both']


def candidate(b):
    stock=b.tools[1]
    staging=shutil.copy(PROJECT/'.cache/phase5-hy',b.work/'candidate')
    b.images=(stock,staging)
    return [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in b.images]


def activate(b,set_rx,arm):
    check(arm in ARMS,'arm')
    b.tools[1]=b.images[int(arm!='stock')]
    prev=os.environ.pop('PVPN_RX_PROFILE',None)
    try:
        # Only ceiling changes, never rmem_default. The pinned listener
        # and each outbound socket must demonstrate their actual budgets.
        if arm in ('forward','listener','both'):
            set_rx(MIB)
            os.environ['PVPN_RX_PROFILE']=arm
        else:
            set_rx()
        restart(b,1)
    finally:
        os.environ.pop('PVPN_RX_PROFILE',None)
        if prev is not None:
            os.environ['PVPN_RX_PROFILE']=prev
        set_rx()
    listener=MIB if arm in ('listener','both') else BASE
    forward=MIB if arm in ('forward','both') else BASE
    check(sockets()[b.transport[1]]['rb']==listener*2,'listener ceiling')
    return listener,forward


def window(b,set_rx,engine,arm,rep,n,up,load,seconds):
    allocate_window()
    listener,forward=activate(b,set_rx,arm)
    with path(b),contextlib.ExitStack() as stack:
        ps=stack.enter_context(contextlib.closing(Processes(b.work)))
        ports=parallel([engine.config(1,i) for i in range(n)],lambda c:engine.launch(c,ps))
        parallel(ports,lambda p:probe(p,b.tcp))
        endpoints=[make_flow(stack,p,next(targets)) for p in ports]
        try:
            if arm in ('forward','listener','both'):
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
        finally:
            set_rx()
        row.update(arm=arm,size=forward,listener_rb=v['listener_rb'],forward_rb=v['forward_rb'])
        print(arm,load,sum(row['counts']),row['drops'],flush=True)
        b.verify()
        return row


def main(name):
    role,count,r=name.split('-')
    n,rep=int(count),int(r)
    pilot=role=='pilot'
    loads=LOADS[:1] if pilot else CONTROLS if role=='cross' else LOADS
    with sandbox() as (cpu,set_rx),lab(cpu,n) as b:
        doc=dict(**document(name),images=candidate(b),engine='singbox')
        engine=Engine(b,'singbox')
        for load in loads[::(-1 if rep%2 else 1)]:
            for arm in ARMS[rep:]+ARMS[:rep]:
                row=window(b,set_rx,engine,arm,rep,n,role=='front',load,2 if pilot else 6)
                doc['rows'].append(row)
                save(name,doc)


if __name__=='__main__':
    main(sys.argv[1])
