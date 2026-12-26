"""Compare live TCP RTT estimators on identical server sockets with known echo truth."""
import contextlib
import os
import re
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from integration import Processes
from phase1_lab import TICK,check,millis,parallel,request,run,save,summary,usage_delta
from phase1_mixed import wait_until
from phase1_recovery import PersistentEcho,warm
from phase4_lab import Engine,change,counters,document,lab,path,sandbox,restart

RATES=[1.05,12.76,56.5]
LOSSES=[0,.55,1.1,3]
SPAN=12


def snapshot(port,observe=None):
    text=run('ss','-HntieO','state','established','sport','=',':'+str(port))
    if observe is not None:
        observe(text)
    data={}
    for row in text.splitlines():
        def number(pat):
            m=re.search(pat,row)
            return int(m[1]) if m else 0
        k=number(r'\bino:(\d+)')
        r=re.search(r'\brtt:([\d.]+)/([\d.]+)',row)
        check(k and k not in data and r and re.search(r'\bbbr\b',row),'live BBR socket')
        gap=min(number(r'\blastsnd:(\d+)'),number(r'\blastrcv:(\d+)'))
        data[k]=dict(rtt=float(r[1]),var=float(r[2]),gap=gap,retrans=number(r'\bretrans:\d+/(\d+)'),
                     out=number(r'\bsegs_out:(\d+)'),sent=number(r'\bbytes_sent:(\d+)'),
                     again=number(r'\bbytes_retrans:(\d+)'))
    return data


def send(sock,start,block,rate):
    sent=0
    wait_until(start)
    try:
        for j in range(SPAN*100):
            wait_until(start+j/100)
            if TICK()>=start+SPAN:
                break
            sock.sendall(block)
            sent+=len(block)
    except OSError:
        pass
    return sent


def read(sock,start,block):
    received=0
    try:
        while TICK()<start+SPAN:
            try:
                data=sock.recv(65536)
            except socket.timeout:
                continue
            if not data or TICK()>=start+SPAN:
                break
            i=received%len(block)
            check((block*(2+len(data)//len(block)))[i:i+len(data)]==data,'echo bytes')
            received+=len(data)
    except OSError:
        pass
    return received


def interaction(sock,start):
    times=[]
    sock.settimeout(2)
    wait_until(start)
    while TICK()<start+SPAN:
        mark=TICK()
        try:
            request(sock,False)
        except OSError:
            return times,False
        times.append(millis(mark))
    return times,True


def measure(engine,rate,loss,stale,observe=None):
    # Different idle RTT histories, then the same active path. No injected
    # loss during setup. The low-traffic echo reference has its own stream.
    with contextlib.closing(Processes(engine.work)) as ps:
        change(0,'178000us' if stale else '56300us')
        idle=warm(engine,[0]*15,ps)
        change()
        class Extra(Engine):
            def config(self,proto,user):
                return super().config(proto,user+15)
        active=warm(Extra(engine.b,'singbox'),[0]*5,ps)
        streams=[item[1] for item in active]
        for s in streams:s.settimeout(.6)
        block=os.urandom(round(rate*1e6/8/4/100))
        time.sleep(.4)
        before=snapshot(engine.transport[0],observe)
        check(len(before)==20,'expected twenty established sessions')
        change(loss)
        q0=counters()
        start=TICK()+.15
        samples=[]
        with ThreadPoolExecutor(max_workers=9) as pool:
            sends=[pool.submit(send,s,start,block,rate) for s in streams[:4]]
            reads=[pool.submit(read,s,start,block) for s in streams[:4]]
            probe=pool.submit(interaction,streams[-1],start)
            wait_until(start)
            usage=engine.usage()
            for offset in [6,8,10,11.8]:
                wait_until(start+offset)
                snap=snapshot(engine.transport[0],observe)
                known=[s for k,s in snap.items() if k in before]
                busy=[s for s in known if s['gap']<=5000]
                quiet=[s for s in known if s['gap']>5000]
                samples.append(dict(at=offset,all=summary([s['rtt'] for s in known]),
                                    active=summary([s['rtt'] for s in busy]),
                                    idle=summary([s['rtt'] for s in quiet])))
            wait_until(start+SPAN)
            final=engine.usage()
            after=snapshot(engine.transport[0],observe)
            echoes,ok=probe.result()
            sent=[s.result() for s in sends]
            completed=[s.result() for s in reads]
        q1=counters()
        change()
        for _,s in idle+active:
            s.close()
        engine.verify()
        common=before.keys() & after.keys()
        values={key:sum(after[k][key]-before[k][key] for k in common)
                for key in ('retrans','out','sent','again')}
        check(values['out']>0 and min(values.values())>=0,'TCP counters')
        return dict(rate=rate,loss=loss,stale=stale,samples=samples,retained=len(common),
                    duration=SPAN,sent=sent,completed=completed,echo=echoes,echo_ok=ok,
                    counters=values,wire=[[q1[k][i]-q0[k][i] for i in (0,1)] for k in q0],
                    **usage_delta(usage,final))


def main(name):
    _,index,rep=name.split('-')
    rate,rep=RATES[int(index)],int(rep)
    with sandbox() as (cpu,_),lab(cpu,20,PersistentEcho) as b,path(b):
        engine=Engine(b,'singbox')
        doc=document(name)
        for loss in LOSSES[rep:]+LOSSES[:rep]:
            for stale in ([False,True] if rep%2==0 else [True,False]):
                restart(b,0)
                row=measure(engine,rate,loss,stale)
                doc['rows'].append(row)
                save(name,doc)
                print(rate,loss,stale,row['retained'],row['counters'],flush=True)


if __name__=='__main__':main(sys.argv[1])
