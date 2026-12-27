"""Hosted Linux staging only. Real Hysteria and sing-box in a loopback namespace."""
import contextlib
import os
import select
import struct
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from phase1_lab import TICK, check, parallel, probe, save, summary, usage_delta
from phase1_mixed import wait_until
from phase4_lab import counters
from phase4_udp import challenge, offer
from phase64_matrix import SIZES
from phase65_soak import (BASE, MIB, Engine, Processes, activate, after_burst, allocate_window,
                          changes, identify, lab, make_flow, metadata, monitor, numbers, path,
                          readbacks, sandbox, seed, targets, verify_budget)
from phase66_plan import ARMS, COOLDOWN, HZ, ORDERS, SECONDS, STEPS, WAVES, jobs, schedule, score

SIZES['f384'] = (384,416)
HEADER = struct.Struct('!Id')
SMALL = 128


def launch_group(stack,b,set_rx,clients,lock,first,end):
    """Bring up new client processes with distinct identities. Never restart the server."""
    ps=stack.enter_context(contextlib.closing(Processes(b.work)))
    engine=Engine(b,'singbox')
    cfg=[engine.config(1,i) for i in range(first,end)]
    ports=parallel(cfg,lambda c:engine.launch(c,ps))
    parallel(ports,lambda p:probe(p,b.tcp))
    streams=[make_flow(stack,p,next(targets)) for p in ports]
    try:
        set_rx(MIB)
        flows=parallel(streams,seed)
    finally:
        set_rx()
    pids=[child.pid for child,_ in ps.items]
    with lock:
        clients.extend(pids)
    def remove():
        with lock:
            for p in pids:
                clients.remove(p)
    stack.callback(remove)
    return ports,flows


def snapshot(b,flows,pids,forward):
    state=identify(b,flows,pids,forward,BASE)
    check(len(state['client_other'])==len(flows) and
          all(v[1]==2*BASE for v in state['client_other']),'QUIC transport budget')
    verify_budget(b,flows,False,forward,BASE,forward)
    return state


def send_small(flow,token,begin,count):
    _,_,target,_,dest=flow
    times=[]
    for i in range(count):
        wait_until(begin+i/HZ)
        now=TICK()
        target.sendto(HEADER.pack(i,now)+token,dest)
        times.append(now)
    return times


def read_frames(flows,bulk,small,end,width):
    index={f[0]:i for i,f in enumerate(flows)}
    messages={-1:{}}
    for i in small:
        messages[i]={}
    copies=0
    while TICK()<end:
        for sock in select.select(list(index),[],[],max(0,end-TICK()))[0]:
            msg,peer=sock.recvfrom(2048)
            stamp=TICK()
            i=index[sock]
            check(peer==flows[i][1] and msg[:10]==flows[i][3],'unexpected origin')
            data=msg[10:]
            small_packet=len(data)==SMALL
            label=i if small_packet else -1
            check((not small_packet or i in small) and
                  data[HEADER.size:]==(small[i] if small_packet else bulk),'unexpected frame')
            seq,ts=HEADER.unpack_from(data)
            if not small_packet:
                check(seq % width==i,'bulk cross-account')
            if seq in messages[label]:
                copies+=1
            else:
                messages[label][seq]=ts,stamp
    return messages,copies


def delays(observed,times):
    out={}
    for i,(ts,end) in observed.items():
        check(i<len(times) and times[i]==ts and end>=ts,'sequence or timestamp')
        out[i]=(end-ts)*1000
    return out


def interactive(observed,times,start):
    wire=delays(observed,times)
    elapsed={i:(end-(start+i/HZ))*1000 for i,(_,end) in observed.items()}
    skew=[(t-(start+i/HZ))*1000 for i,t in enumerate(times)]
    check(min(skew,default=0)>=-0.01,'early scheduling')
    count=len(times)
    return dict(deadline=score(count,elapsed),wire=score(count,wire),dispatch=summary(skew))


def test_offer(b,flows,port,clients,forward,origin,case,seconds):
    label,rate,batch,hot=case
    width=5 if label=='pulse' else (1 if hot else len(flows))
    bulk=os.urandom(1000-HEADER.size)
    small={i:os.urandom(SMALL-HEADER.size) for i in sorted({0,len(flows)-1})}
    before=snapshot(b,flows,clients,forward)
    changes(origin,before)
    q0=counters()
    start=TICK()+.10
    finish=start+seconds+1
    with ThreadPoolExecutor(max_workers=5) as pool:
        receiver=pool.submit(read_frames,flows,bulk,small,finish,width)
        tx=pool.submit(offer,flows[:width],False,bulk,rate,batch,seconds,start) if rate else None
        probes=pool.submit(challenge,port,b.tcp,start,seconds)
        rt={i:pool.submit(send_small,flows[i],token,start,seconds*HZ) for i,token in small.items()}
        wait_until(start)
        usage=b.usage()
        arrivals,copies=receiver.result()
        end=b.usage()
        stamps=tx.result() if tx else []
        check(len(stamps)==round(rate*seconds*125) and
              (not stamps or stamps[-1]<start+seconds+.1),'incomplete offer')
        small_scores={('shared' if i==0 else 'peer'):interactive(arrivals[i],task.result(),start)
                      for i,task in rt.items()}
        echo=probes.result()
    q1=counters()
    delta=changes(before,snapshot(b,flows,clients,forward))
    queue={k:[a-b for a,b in zip(q1[k],q0[k])] for k in q0}
    check(all(x>0 and y>=0 for x,y in queue.values()),'qdisc delta')
    post=parallel(flows,after_burst)
    b.verify()
    return dict(load=label,mbps=rate,group_ms=batch,bulk_accounts=width,seconds=seconds,
                bulk=score(len(stamps),delays(arrivals[-1],stamps),width),**small_scores,
                copies=copies,echo=echo,post=post,drops=delta,queues=queue,**usage_delta(usage,end))


def realtime(b,set_rx,doc,n,rep,forward,pilot):
    with contextlib.ExitStack() as stack:
        clients=[]
        ports,flows=launch_group(stack,b,set_rx,clients,threading.Lock(),0,n)
        original=snapshot(b,flows,clients,forward)
        doc['rb']=readbacks(original)
        loads=schedule(rep)
        for i,case in enumerate((loads[0],loads[5],loads[-1]) if pilot else loads):
            row=test_offer(b,flows,ports[(i+rep)%n],clients,forward,original,case,2 if pilot else SECONDS)
            doc['rows'].append(row)
            print(doc['mode'],doc['arm'],case[0],row['shared']['deadline'],flush=True)
        doc['lifetime']=changes(original,snapshot(b,flows,clients,forward))


def sentinel(flow,token,start,done):
    times=[]
    while not done.is_set():
        wait_until(start+len(times)/HZ)
        now=TICK()
        flow[2].sendto(HEADER.pack(len(times),now)+token,flow[4])
        times.append(now)
    return times


def collect_sentinel(flow,token,done):
    observed={}
    end=None
    while end is None or TICK()<end:
        if end is None and done.is_set():
            end=TICK()+1
        if not select.select([flow[0]],[],[],.05)[0]:
            continue
        msg,peer=flow[0].recvfrom(2048)
        stamp=TICK()
        check(peer==flow[1] and msg[:10]==flow[3] and msg[10+HEADER.size:]==token,'sentinel identity')
        seq,ts=HEADER.unpack_from(msg,10)
        check(seq not in observed,'duplicate sentinel frame')
        observed[seq]=ts,stamp
    return observed


def wave(b,set_rx,clients,lock,forward,keep,origin,phase,start,idx,pilot,window):
    # One persistent user measures the impact of each join and leave on the same connection.
    stages=[]
    def step(name):
        phase[0]=idx*len(STEPS)+len(stages)
        stages.append((name,TICK()))
    def hold(sec):
        time.sleep(.25 if pilot else sec)
    # The lab reserves disjoint ranges while only loopback exists. Select the
    # next reserved range without dismantling the IFB delay path mid-session.
    ns,low,high=window
    check(ns==os.stat('/proc/self/ns/net').st_ino!=os.stat('/proc/1/ns/net').st_ino
          and 15000<=low<high<=65535 and high-low==799,'reserved netns range')
    ports_path=Path('/proc/sys/net/ipv4/ip_local_port_range')
    ports_path.write_text(f'{low} {high}\n')
    check(list(map(int,ports_path.read_text().split()))==[low,high],'active range')
    token=os.urandom(SMALL-HEADER.size)
    done=threading.Event()
    with ThreadPoolExecutor(max_workers=2) as pool, contextlib.ExitStack() as life:
        listener=pool.submit(collect_sentinel,keep,token,done)
        step('base')
        initial=stages[0][1]
        tx=pool.submit(sentinel,keep,token,initial,done)
        try:
            hold(2)
            ports,flows=[],[]
            groups=[]
            for lo,hi in [(1,5),(5,20),(20,45)]:
                step('join'+str(hi))
                stack=life.enter_context(contextlib.ExitStack())
                p,f=launch_group(stack,b,set_rx,clients,lock,lo,hi)
                groups.append((lo,stack,round((TICK()-stages[-1][1])*1000,3)))
                ports.extend(p)
                flows.extend(f)
                check(len(clients)==hi,'join count')
                hold(2)
            step('full')
            rb=readbacks(snapshot(b,[keep]+flows,clients,forward))
            before=snapshot(b,flows,clients[1:],forward)
            pulse=test_offer(b,flows,ports[0],clients[1:],forward,before,
                             ('pulse',56.5,140,False),2 if pilot else 6)
            for lo,stack,_ in reversed(groups):
                step('leave'+str(lo))
                stack.close()
                check(len(clients)==lo,'leave count')
                hold(2)
            step('rest')
            hold(5)
        finally:
            done.set()
        times=tx.result()
        obs=listener.result()
    check([s for s,t in stages]==list(STEPS),'churn order')
    summaries=[]
    for j,(name,t) in enumerate(stages):
        until=stages[j+1][1] if j+1<len(stages) else float('inf')
        indices=[i for i in range(len(times)) if t<=initial+i/HZ<until]
        check(indices,'missing step')
        offset=indices[0]
        obs2={i-offset:obs[i] for i in indices if i in obs}
        summaries.append(dict(stage=name,t_s=round(t-start,4),
                         **interactive(obs2,[times[i] for i in indices],initial+offset/HZ)))
    check(sum(r['deadline']['sent'] for r in summaries)==len(times),'slot accounting')
    changes(origin,snapshot(b,[keep],clients,forward))
    return dict(wave=idx+1,rb=rb,stages=summaries,join_ms=[r[2] for r in groups],pulse=pulse)


def churn(b,set_rx,doc,forward,pilot,windows):
    phase,clients,samples=[-1],[],[]
    baseline=numbers(b.group/'memory.events')
    lock=threading.Lock()
    start=TICK()
    with ThreadPoolExecutor(max_workers=1) as pool:
        stop=threading.Event()
        task=pool.submit(monitor,b,clients,lock,start,stop,phase,samples)
        try:
            with contextlib.ExitStack() as stack:
                _,flows=launch_group(stack,b,set_rx,clients,lock,0,1)
                origin=snapshot(b,flows,clients,forward)
                for i,window in enumerate(windows):
                    rec=wave(b,set_rx,clients,lock,forward,flows[0],origin,phase,start,i,pilot,window)
                    doc['rows'].append(rec)
                    check(not task.done(),'RAM monitor stopped')
                    print(doc['mode'],doc['arm'],i+1,len(samples),b.usage(),flush=True)
                phase[0]=-2
            doc['closed']=round(TICK()-start,4)
            phase[0]=-3
            time.sleep(3 if pilot else COOLDOWN)
            b.verify()
            doc.update(peak=int((b.group/'memory.peak').read_text()),samples=samples,
                       elapsed=round(TICK()-start,4),
                       events={k:v-baseline[k] for k,v in numbers(b.group/'memory.events').items()})
        finally:
            stop.set()
            task.result()


def main(name):
    pilot=name.startswith('pilot-')
    check(name in jobs() or name in ['pilot-45-0','pilot-5-0'],'job')
    role,n,r=name.split('-')
    n,rep=int(n),int(r)
    arms=[]
    with sandbox() as (cpu,set_rx):
        for arm in (['f384'] if pilot else ORDERS[rep]):
            with lab(cpu,n) as b:
                doc=metadata(b,name)
                is_churn=role=='churn' or (pilot and n==45)
                if is_churn:
                    ns=os.stat('/proc/self/ns/net').st_ino
                    windows=[(ns,*allocate_window()) for _ in range(1 if pilot else WAVES)]
                allocate_window()
                listener,forward=activate(b,set_rx,arm)
                check(listener==BASE and forward==ARMS[arm]*1024,'budgets')
                doc.update(arm=arm,users=n)
                with path(b):
                    if is_churn:
                        churn(b,set_rx,doc,forward,pilot,windows)
                    else:
                        realtime(b,set_rx,doc,n,rep,forward,pilot)
                arms.append(doc)
                save(name,dict(mode=name,sha=doc['sha'],arms=arms))


if __name__=='__main__':
    main(sys.argv[1])
