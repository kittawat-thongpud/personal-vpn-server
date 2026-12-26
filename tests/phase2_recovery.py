"""Paired recovery after complete path loss and simultaneous cold reconnects."""
import contextlib
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from integration import Processes
from phase1_controls import Engine
from phase1_lab import (PROJECT,TICK,check,isolate,json_read,lab,metadata,millis,parallel,
                        probe,save,shape,usage_delta)
from phase1_recovery import PersistentEcho,change_link,protocols,recover,reuse,warm


def start_clients(engine,who,ps,start,spread):
    configs=[engine.config(p,j) for j,p in enumerate(who)]
    barrier=threading.Barrier(len(who),timeout=15)
    def launch(item):
        i,cfg=item
        barrier.wait()
        release=spread*i/max(1,len(who)-1)
        time.sleep(max(0,start+release/1000-TICK()))
        begin=TICK()
        try:
            port=engine.launch(cfg,ps)
        except RuntimeError:
            return dict(first_ms=None,ok_ms=None,attempts=0,listener=False,delay_ms=millis(start))
        try:
            probe(port,engine.tcp,4)
            t=millis(start)
            result=dict(first_ms=t,ok_ms=t if t<=30000 else None,attempts=1)
        except OSError:
            result=recover(port,engine.tcp,start)
            result.update(attempts=1+result['attempts'],first_ms=None)
        result.update(delay_ms=round(1000*(begin-start),3),listener=True)
        return result
    return parallel(list(enumerate(configs)),launch)


def close_clients(pairs,ps):
    for _,sock in pairs:
        sock.close()
    ps.close()


def measure(engine,who,duration,arm):
    with contextlib.closing(Processes(engine.work)) as ps:
        active=warm(engine,who,ps)
        blocked=0
        if duration:
            change_link(True)
            down=TICK()
            try:
                time.sleep(.2)
                def negative(pair):
                    try:
                        probe(pair[0],engine.tcp,1)
                        return False
                    except OSError:
                        return True
                blocked=sum(parallel(active,negative))
                check(blocked==len(who),'unexpected traffic during blackout')
                time.sleep(max(0,down+duration-TICK()))
            finally:
                change_link(False)
        else:
            close_clients(active,ps)
        start=TICK()
        before=engine.usage()
        old=[]
        if arm=='retain':
            with ThreadPoolExecutor(max_workers=len(who)*2) as pool:
                existing=[pool.submit(reuse,s,start) for _,s in active]
                fresh=[pool.submit(recover,p,engine.tcp,start) for p,_ in active]
                results=[x.result() for x in fresh]
                old=[x.result() for x in existing]
        else:
            if duration:
                close_clients(active,ps)
            results=start_clients(engine,who,ps,start,250 if arm=='spread' else 0)
        engine.verify()
        return dict(arm=arm,protocols=who,blackout_s=duration,actual_s=round(start-down,3) if duration else 0,
                    controls_blocked=blocked,fresh=results,existing_ms=old,**usage_delta(before,engine.usage()))


def main(name):
    cpu=isolate()
    _,kind,seconds=name.split('-')
    duration=int(seconds)
    doc=dict(**metadata(),mode=name,core=json_read(PROJECT/'spec/contracts.json')['sing_box_revision'],rows=[])
    with lab(cpu,20,PersistentEcho) as b:
        engine=Engine(b,'singbox')
        params={} if duration else dict(jitter=5,loss=.3)
        with shape(b,**params):
            for rep in range(4):
                for n in ([5,20] if duration else [1,2,5,10,20]):
                    if kind=='mix' and n==1:
                        continue
                    who=protocols(kind,n,rep)
                    arms=['retain','cold'] if duration else ['simultaneous','spread']
                    if rep in (1,2):
                        arms.reverse()
                    for arm in arms:
                        row=measure(engine,who,duration,arm)
                        row['rep']=rep
                        doc['rows'].append(row)
                        save(name,doc)
                        print(n,arm,rep,sum(x['ok_ms'] is not None for x in row['fresh']),flush=True)


if __name__=='__main__':
    main(sys.argv[1])
