"""Bidirectional, sequence-checked UDP A/B using disposable accounts and echo destinations."""
import contextlib
import itertools
import os
import select
import socket
import struct
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from integration import Processes,socks_request
from phase1_lab import HOST,TICK,check,parallel,probe,run,save,summary,usage_delta
from phase1_mixed import allocate_window,bind_probe,wait_until
from phase4_lab import BASE,SIZES,DELAY,Engine,counters,document,lab,path,restart,sandbox,sockets

# Total payload rate (Mbps) and arrival grouping (ms). No link cap.
LOADS=[('light',4.85,0),('short',4.85,250),('peak',56.5,0),
       ('batch',56.5,40),('surge',56.5,140)]
PACK=1000


def make_flow(stack,port,target_port=0):
    control,relay=socks_request(port,0,command=3)
    stack.enter_context(control)
    if relay[0] in ('0.0.0.0','::'):
        relay=('127.0.0.1',relay[1])
    local=stack.enter_context(socket.socket(socket.AF_INET,socket.SOCK_DGRAM))
    bind_probe(local)
    target=stack.enter_context(socket.socket(socket.AF_INET,socket.SOCK_DGRAM))
    target.bind((HOST,target_port))
    header=b'\0\0\0\1'+socket.inet_aton(HOST)+struct.pack('!H',target.getsockname()[1])
    return local,relay,target,header


def seed(flow):
    local,relay,target,header=flow
    token=os.urandom(64)
    target.settimeout(4)
    local.settimeout(4)
    local.sendto(header+token,relay)
    msg,endpoint=target.recvfrom(2048)
    check(msg==token,'seed target')
    target.sendto(msg,endpoint)
    msg,peer=local.recvfrom(2048)
    check(msg==header+token and peer==relay,'seed client')
    return local,relay,target,header,endpoint


def verify_budget(b,flows,up,size,listener_size=None,forward_size=None):
    if forward_size is None:
        forward_size=BASE if up else size
    if listener_size is None:
        listener_size=size if up else BASE
    ports=sockets()
    front=ports[b.transport[1]]
    back=[ports[f[-1][1]] for f in flows]
    check(front['rb']==2*listener_size and front['tb']==BASE*2,'transport buffer')
    check(len(set(f[-1][1] for f in flows))==len(flows),'forward ports')
    check(all(v['rb']==forward_size and v['tb']==BASE for v in back),
          'forward buffer '+str([(v['rb'],v['tb']) for v in back]))
    return dict(vpn=front['drops'],forward=sum(m['drops'] for m in back),
                relay=sum(ports[f[1][1]]['drops'] for f in flows if f[1][1] in ports),
                readers=sum(ports[f[j].getsockname()[1]]['drops'] for f in flows for j in (0,2)),
                listener_rb=front['rb'],forward_rb=back[0]['rb'])


def offer(flows,up,token,rate,batch,duration,start):
    total=round(duration*rate*1e6/(8*PACK))
    spacing=duration/total
    # Upstream grouping happens after encryption. Downstream bursts are
    # responses from the mock internet destination to the forward socket.
    group=max(1,round(batch/1000/spacing)) if not up else 1
    times=[]
    for i in range(total):
        if i%group==0:
            wait_until(start+i*spacing)
        local,relay,target,header,endpoint=flows[i%len(flows)]
        stamp=TICK()
        data=struct.pack('!Id',i,stamp)+token
        if up:
            local.sendto(header+data,relay)
        else:
            target.sendto(data,endpoint)
        times.append(stamp)
    return times


def receive(flows,up,token,end):
    readers={f[2 if up else 0]:i for i,f in enumerate(flows)}
    received={}
    copies=0
    while TICK()<end:
        ready=select.select(readers,[],[],max(0,end-TICK()))[0]
        for sock in ready:
            msg,peer=sock.recvfrom(2048)
            stamp=TICK()
            k=readers[sock]
            local,relay,target,header,endpoint=flows[k]
            check(peer==(endpoint if up else relay),'wrong source')
            if not up:
                check(msg[:10]==header,'wrong destination')
                msg=msg[10:]
            check(len(msg)==PACK and msg[12:]==token,'content mismatch')
            seq,ts=struct.unpack('!Id',msg[:12])
            check(seq%len(flows)==k,'cross-account frame')
            if seq in received:
                copies+=1
            else:
                received[seq]=(ts,stamp)
    return received,copies


def challenge(port,tcp,start,duration):
    times=[]
    for i in range(int(duration)):
        wait_until(start+i)
        try:
            times.append(probe(port,tcp,2))
        except OSError:
            times.append(None)
    return times


def sample(b,flows,port,up,size,load,duration,listener_size=None,forward_size=None):
    label,rate,batch=load
    if up:
        params=['slot',str(batch)+'ms'] if batch else []
        run('tc','qdisc','replace','dev','ifb1','root','handle','10:','netem','limit','10000',
            'delay',DELAY,*params)
    before=verify_budget(b,flows,up,size,listener_size,forward_size)
    q0=counters()
    token=os.urandom(PACK-12)
    start=TICK()+.10
    finish=start+duration+1
    mem=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        rx=pool.submit(receive,flows,up,token,finish)
        tx=pool.submit(offer,flows,up,token,rate,batch,duration,start)
        echo=pool.submit(challenge,port,b.tcp,start,duration)
        wait_until(start)
        usage=b.usage()
        while TICK()<finish:
            mem.append(int((b.group/'memory.current').read_text())/2**20)
            time.sleep(.05)
        end=b.usage()
        times=tx.result()
        received,copies=rx.result()
        probes=echo.result()
    after=verify_budget(b,flows,up,size,listener_size,forward_size)
    q1=counters()
    n=len(flows)
    counts=[0]*n
    latency={}
    for seq,(ts,stamp) in received.items():
        check(seq<len(times) and times[seq]==ts and stamp>=ts,'sequence or time')
        latency[seq]=round((stamp-ts)*1000,3)
        counts[seq%n]+=1
    jitter=[round(abs(x-latency[i-n]),3) for i,x in latency.items() if i-n in latency]
    check(times[-1]<start+duration+.1 and len(times)==round(rate*duration*125),'load shortfall')
    delta={k:after[k]-before[k] for k in ('vpn','forward','readers','relay')}
    queues={k:[v-w for v,w in zip(q1[k],q0[k])] for k in q0}
    check(min(delta.values())>=0 and min(v[0] for v in queues.values())>0,'counter discontinuity')
    return dict(load=label,rate=rate,batch=batch,seconds=duration,n=n,offered=len(times),
                sent_span_ms=round((times[-1]-times[0])*1000,2),counts=counts,duplicates=copies,
                wire_ms=summary(list(latency.values())),jitter_ms=summary(jitter),echo=probes,
                queues=queues,drops=delta,mem_max=round(max(mem),3),**usage_delta(usage,end))


def main(name):
    role,count,repeat=name.split('-')
    up=role in ('front','preup')
    pilot=role.startswith('pre')
    n,rep=int(count),int(repeat)
    order=[0,1,2,3,4]
    if not pilot:
        order=order[rep%5:]+order[:rep%5]
        if rep>=5:
            order.reverse()
    with sandbox() as (cpu,set_rx),lab(cpu,n) as b:
        engine=Engine(b,'native' if pilot else 'singbox')
        doc=dict(**document(name),engine=engine.flavor,order=order)
        # Each cell gets a new transport, distinct probe and ephemeral ranges,
        # and a new netem instance. No previous pacing window or late frames.
        for load in (LOADS[::4] if pilot else LOADS[::(-1 if rep%2 else 1)]):
            for idx in order:
                size=SIZES[idx]
                allocate_window()
                set_rx(size if up else BASE)
                restart(b,1)
                set_rx()
                with path(b),contextlib.ExitStack() as stack:
                    ps=stack.enter_context(contextlib.closing(Processes(b.work)))
                    configs=[engine.config(1,i) for i in range(n)]
                    ports=parallel(configs,lambda c:engine.launch(c,ps))
                    parallel(ports,lambda p:probe(p,b.tcp))
                    endpoints=[make_flow(stack,p) for p in ports]
                    try:
                        if not up:
                            set_rx(size,size)
                        flows=parallel(endpoints,seed)
                    finally:
                        set_rx()
                    observed=verify_budget(b,flows,up,size)
                    print(role,n,size,observed,flush=True)
                    row=sample(b,flows,ports[rep%n],up,size,load,2 if pilot else 6)
                    row.update(size=size,listener_rb=observed['listener_rb'],forward_rb=observed['forward_rb'])
                    print(idx,row['load'],row['offered'],sum(row['counts']),row['drops'],flush=True)
                    doc['rows'].append(row)
                    b.verify()
                    save(name,doc)


if __name__=='__main__':
    main(sys.argv[1])
