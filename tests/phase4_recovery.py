"""Time the first authenticated payload after a blackout, including a fallback control."""
import contextlib
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from integration import Processes
from phase1_lab import TICK,check,millis,parallel,save,usage_delta
from phase4_lab import lab
from phase1_recovery import PersistentEcho,recover,reuse,warm
from phase2_health import heartbeat
from phase2_recovery import close_clients,start_clients
from phase4_lab import Engine,change,counters,document,path,sandbox


def compare(engine,rep,n,duration,arm):
    who=[(i+rep)%2 for i in range(n)]
    with contextlib.closing(Processes(engine.work)) as ps:
        active=warm(engine,who,ps)
        check(all(heartbeat(p,engine.tcp) for p,_ in active[:2]),'warm authenticated path')
        handles=[child for child,_ in ps.items]
        failed_core=not duration
        if failed_core:
            # Stopped client, server unaffected. Retained-stream policy must
            # give up after a bounded number of attempts and start a new client.
            ps.close()
        else:
            change(100)
        down=TICK()
        try:
            time.sleep(.2)
            blocked=parallel(active,lambda x:not heartbeat(x[0],engine.tcp))
            check(all(blocked),'negative controls')
            if duration:
                time.sleep(max(0,down+duration-TICK()))
        finally:
            if duration:
                change()
        start=TICK()
        usage=engine.usage()
        old=[]
        retained=[]
        fallback=False
        running=len(handles)==n and all(p.poll() is None for p in handles)
        if arm=='retain' or (arm=='smart' and running):
            with ThreadPoolExecutor(max_workers=2*n) as pool:
                prev=[pool.submit(reuse,s,start) for _,s in active]
                fresh=[pool.submit(recover,p,engine.tcp,start,3) for p,_ in active]
                retained=[x.result() for x in fresh]
                fresh_done=millis(start)
                # Resolve a failed transport before waiting for an idle stream.
                if any(x['ok_ms'] is None for x in retained):
                    fallback=True
                    close_clients(active,ps)
                    results=start_clients(engine,who,ps,start,0)
                else:
                    results=retained
                old=[x.result() for x in prev]
        else:
            fresh_done=None
            close_clients(active,ps)
            results=start_clients(engine,who,ps,start,0)
        engine.verify()
        return dict(arm=arm,n=n,rep=rep,down=duration,protocols=who,blocked=sum(blocked),running=running,
                    blackout_ms=round((start-down)*1000,2),fallback=fallback,prior=old,
                    retained=retained,trial_ms=fresh_done,results=results,
                    **usage_delta(usage,engine.usage()))


def main(name):
    rep=int(name[-1])
    with sandbox() as (cpu,_), lab(cpu,20,PersistentEcho) as b,path(b):
        engine=Engine(b,'singbox')
        doc=document(name)
        for n in ([2,20] if rep%2==0 else [20,2]):
            for duration in (5,15,60,0):
                for arm in (['retain','cold'] if rep in (0,3) else ['cold','retain']):
                    row=compare(engine,rep,n,duration,arm)
                    doc['rows'].append(row)
                    doc['queues']=counters()
                    save(name,doc)
                    print(arm,n,duration,'fallback',row['fallback'],flush=True)


if __name__=='__main__':
    main(sys.argv[1])
