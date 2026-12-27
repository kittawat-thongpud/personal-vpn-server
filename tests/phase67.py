"""Staging only. Same socket, same account, and a separate peer on a shaped loopback."""
import contextlib
import json
import os
from pathlib import Path
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

from phase66 import (TICK, BASE, MIB, STEPS, HZ, HEADER, SMALL, check, parallel, save, lab,
                     wait_until, allocate_window, launch_group, activate, metadata, numbers,
                     sandbox, path, monitor, wave, snapshot, test_offer, make_flow, targets, seed,
                     challenge, read_frames, send_small, delays, score, interactive, usage_delta,
                     after_burst, readbacks, counters, changes, time, verify_budget, summary)
from phase65_soak import identify
from phase67_plan import (PROFILES, ORDERS, USERS, WAVES, COOL, FOLLOW, jobs, plan, loads, arrivals)

MEM='alloc inuse idle released heap_sys objects stack sys total_alloc gc forced pause_ns goroutines'.split()


def start_lab(b,set_rx,arm,role,name):
    d=metadata(b,name)
    file=b.work/'runtime67.jsonl'
    f,rate=PROFILES[arm]
    env={'PVPN_LAB_LOG':str(file),'PVPN_LAB_HEAP':str(int(role=='heap')),
         'PVPN_LAB_PACING':str(rate)}
    check(not set(env).intersection(os.environ),'lab variables already set')
    try:
        os.environ.update(env)
        listener,forward=activate(b,set_rx,'control' if f==208 else 'f384')
    finally:
        for k in env:
            os.environ.pop(k,None)
    check(listener==BASE and forward==f*1024,'receive sizes')
    d.update(arm=arm,rate=rate,mem_columns=MEM)
    return d,file,forward


def events(file):
    lines=file.read_bytes().split(b'\n')[:-1]
    return [json.loads(s) for s in lines]


def complete(doc,file):
    data=events(file)
    check(len(data)>=2 and all(r['paced']==bool(doc['rate']) for r in data),'profile')
    check(data[-1]['packets']>0 and (doc['rate'] or data[-1]['waits']==0),'activity')
    for r in data:
        r['at']=round((r.pop('ns')-doc['start_ns'])/1e9,4)
    doc.pop('start_ns')
    doc['runtime']=data


def bulk_send(flows,trace,token,start):
    times=[]
    for i,offset in enumerate(arrivals(trace['segments'])):
        wait_until(start+offset)
        dest=flows[i%trace['width']]
        now=TICK()
        dest[2].sendto(HEADER.pack(i,now)+token,dest[4])
        times.append(now)
    return times


def observed(b,flows,clients,forward):
    state=identify(b,flows,clients,forward,BASE)
    check(len(state['client_other'])==len(clients) and
          all(x[1]==2*BASE for x in state['client_other']),'one QUIC transport per account')
    verify_budget(b,flows,False,forward,BASE,forward)
    return state


def traffic(b,flows,clients,port,forward,origin,case,trace):
    n=len(clients)
    indexes={0:'shared',n:'sibling'}
    if n>1:
        indexes[n-1]='other'
    seconds=trace['seconds']
    small={i:os.urandom(SMALL-HEADER.size) for i in indexes}
    bulk=os.urandom(1000-HEADER.size)
    state=observed(b,flows,clients,forward)
    changes(origin,state)
    q0=counters()
    begin=TICK()+.1
    with ThreadPoolExecutor(max_workers=6) as pool:
        rx=pool.submit(read_frames,flows,bulk,small,begin+seconds+1,trace['width'])
        tx=pool.submit(bulk_send,flows,trace,bulk,begin)
        echo=pool.submit(challenge,port,b.tcp,begin,seconds)
        rt={i:pool.submit(send_small,flows[i],v,begin,seconds*HZ) for i,v in small.items()}
        wait_until(begin)
        t0=b.usage()
        arrivals_by_key,copies=rx.result()
        usage=usage_delta(t0,b.usage())
        stamps=tx.result()
        results={indexes[i]:interactive(arrivals_by_key[i],task.result(),begin) for i,task in rt.items()}
        tcp=echo.result()
    q1=counters()
    drops=changes(state,observed(b,flows,clients,forward))
    queues={k:[x-y for x,y in zip(q1[k],q0[k])] for k in q0}
    post=parallel(flows,after_burst)
    b.verify()
    skew=[(t-(begin+dt))*1000 for t,dt in zip(stamps,arrivals(trace['segments']),strict=True)]
    check(not stamps or stamps[-1]<begin+seconds+.1,'unfinished offer')
    return dict(load=case,trace=trace,bulk=score(len(stamps),delays(arrivals_by_key[-1],stamps),trace['width']),
                bulk_dispatch=summary(skew),rt=results,copies=copies,tcp=tcp,post=post,
                queues=queues,drops=drops,**usage)


def realtime(b,set_rx,d,n,rep,forward,pilot):
    with contextlib.ExitStack() as stack:
        clients=[]
        ports,flows=launch_group(stack,b,set_rx,clients,threading.Lock(),0,n)
        # A second association on the same local SOCKS port. One sing-box
        # process, one client QUIC socket, two server forwarding sockets.
        extra=make_flow(stack,ports[0],next(targets))
        try:
            set_rx(MIB)
            flows.append(seed(extra))
        finally:
            set_rx()
        original=observed(b,flows,clients,forward)
        d['rb']=readbacks(original)
        for case in (['idle','hot40','mixed'] if pilot else loads(rep)):
            t=plan(rep,n,case,pilot)
            d['rows'].append(traffic(b,flows,clients,ports[0],forward,original,case,t))
        d['lifetime']=changes(original,observed(b,flows,clients,forward))


def heap(b,set_rx,d,file,forward,windows,pilot):
    phase,clients,samples=[-1],[],[]
    before=numbers(b.group/'memory.events')
    lock=threading.Lock()
    start=TICK()
    d['start_ns']=time.time_ns()
    with ThreadPoolExecutor(max_workers=1) as pool:
        stop=threading.Event()
        task=pool.submit(monitor,b,clients,lock,start,stop,phase,samples)
        try:
            with contextlib.ExitStack() as stack:
                _,flows=launch_group(stack,b,set_rx,clients,lock,0,1)
                origin=snapshot(b,flows,clients,forward)
                for idx,window in enumerate(windows):
                    r=wave(b,set_rx,clients,lock,forward,flows[0],origin,phase,start,idx,pilot,window)
                    d['rows'].append(r)
                    check(not task.done(),'monitor stopped')
                    print(d['arm'],'wave',idx+1,'samples',len(samples),'MiB',b.usage()['mib'],flush=True)
                phase[0]=-2
            d['closed']=round(TICK()-start,4)
            phase[0]=-3
            time.sleep(3 if pilot else COOL)
            # The entire natural observation ends before either diagnostic intervention.
            for i,action in enumerate(['gc','free'],1):
                d[action+'_request']=round(TICK()-start,4)
                phase[0]=-3-i
                Path(str(file)+'.'+action).touch(exist_ok=False)
                time.sleep(3 if pilot else FOLLOW)
                check(events(file)[-1]['stage']==i,'missing heap diagnostic')
            b.verify()
            d.update(peak=int((b.group/'memory.peak').read_text()),samples=samples,
                     elapsed=round(TICK()-start,4),
                     events={k:v-before[k] for k,v in numbers(b.group/'memory.events').items()})
        finally:
            stop.set()
            task.result()


def main(name):
    pilot=name.startswith('pilot-')
    check(name in jobs() or name in ('pilot-heap-0','pilot-rt-0'),'job')
    role,tag,index=name.split('-')
    rep=int(index)
    if pilot:
        role=tag
        schedule=[(45 if role=='heap' else 5,'pace')]
    elif role=='heap':
        schedule=[(45,tag)]
    else:
        schedule=[(n,arm) for n in USERS[::(-1 if rep%2 else 1)] for arm in ORDERS[rep]]
    with sandbox() as (cpu,set_rx):
        docs=[]
        for n,arm in schedule:
            with lab(cpu,n) as b:
                if role=='heap':
                    ns=os.stat('/proc/self/ns/net').st_ino
                    windows=[(ns,*allocate_window()) for _ in range(1 if pilot else WAVES)]
                allocate_window()
                doc,file,forward=start_lab(b,set_rx,arm,role,name)
                doc.update(users=n,start_ns=time.time_ns())
                with path(b):
                    if role=='heap':
                        heap(b,set_rx,doc,file,forward,windows,pilot)
                    else:
                        realtime(b,set_rx,doc,n,rep,forward,pilot)
                complete(doc,file)
                if arm=='pace':
                    check(doc['runtime'][-1]['waits']>0,'pacing inactive')
                print(n,arm,doc['runtime'][-1],flush=True)
                docs.append(doc)
                save(name,dict(mode=name,sha=doc['sha'],arms=docs))


if __name__=='__main__':
    main(sys.argv[1])
