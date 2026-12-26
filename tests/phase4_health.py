"""Matched decision replay on the same live evidence. Neither policy restarts services."""
import contextlib
import os
import signal
import sys
import time

from integration import Processes
from phase1_lab import TICK,check,millis,parallel,save
from phase1_links import Account,address
from phase1_recovery import PersistentEcho,warm
from phase2_health import heartbeat
from phase4_lab import counters,document,lab,path,run,sandbox

FAULTS=['ok','silent','blind','no_app','one_user','all_users','link','stopped']


def decision(samples):
    # Only health responses, peer health and completed user challenges.
    last=samples[-3:]
    users=[x for s in last for x in s['apps'] if x is not None]
    monitors=[x for s in last for x in s['monitors']]
    peer_ok=all(s['peer'] for s in last)
    blind=not any(monitors)
    old='alarm' if blind and peer_ok else 'ok' if any(monitors) else 'unknown'
    if users and not any(users):
        new='unavailable'
    elif users and not all(users):
        new='partial'
    elif users:
        new='observer_fault' if blind else 'ok'
    elif blind:
        new='unknown'
    else:
        new='no_recent_payload'
    return old,new


def exercise(engine,k,fault):
    # Target 0,1 users. 2 is held out. 3,4 and 5 are independent monitors.
    # 6 is a different-protocol control. No decision has the fault label.
    who=[k]*6+[1-k]
    with contextlib.closing(Processes(engine.work)) as ps:
        active=warm(engine,who,ps)
        ports=[p for p,_ in active]
        def test(i):
            return heartbeat(ports[i],engine.tcp)
        check(all(parallel(range(7),test)),'pre-fault payload')
        blocks={'blind':[3,4,5],'no_app':[3,4,5],'one_user':[0],'all_users':[0,1,2],
                'link':list(range(7))}.get(fault,[])
        pid=engine.servers[k]
        history=[]
        try:
            for i in blocks:
                for field in ('src','dst'):
                    run('tc','filter','add','dev','lo','egress','protocol','ip','prio','5','u32',
                        'match','ip',field,address(i)+'/32','action','drop')
            if fault=='stopped':
                engine.verify()
                pid.send_signal(signal.SIGSTOP)
            start=TICK()
            for tick in range(4):
                time.sleep(max(0,start+tick-TICK()))
                # No test payload is counted as recent when the app is silent.
                skip=fault in ('no_app','silent')
                results=parallel(range(7),lambda i:None if skip and i<2 else test(i))
                history.append(dict(at=millis(start),apps=results[:2],held_out=results[2],
                                    monitors=results[3:6],peer=results[6]))
        finally:
            if fault=='stopped':
                pid.send_signal(signal.SIGCONT)
            if blocks:
                run('tc','filter','del','dev','lo','egress','protocol','ip','prio','5')
        engine.verify()
        for _,s in active:
            s.close()
        old,new=decision(history)
        return dict(k=k,fault=fault,history=history,old=old,new=new)


def main(name):
    _,k,rep=name.split('-')
    with sandbox() as (cpu,_),lab(cpu,7,PersistentEcho) as b,path(b):
        doc=document(name)
        engine=Account(b,'singbox')
        order=FAULTS[int(rep):]+FAULTS[:int(rep)]
        for fault in order:
            row=exercise(engine,int(k),fault)
            doc['rows'].append(row)
            doc['queues']=counters()
            save(name,doc)
            print(fault,row['old'],row['new'],flush=True)


if __name__=='__main__':main(sys.argv[1])
