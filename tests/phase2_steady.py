"""One continuous hour. Alternate actual authenticated health probes on a stable link."""
import contextlib
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from phase1_lab import (PROJECT,TICK,check,isolate,json_read,lab,metadata,save,shape,summary,usage_delta)
from phase1_soak import Persistent
from phase1_controls import Engine
from phase2_health import heartbeat


def main(name):
    cpu=isolate()
    rep=int(name[-1])
    doc=dict(**metadata(),mode=name,core=json_read(PROJECT/'spec/contracts.json')['sing_box_revision'],rows=[])
    with (lab(cpu,14) as b,shape(b),contextlib.ExitStack() as stack,ThreadPoolExecutor(max_workers=14) as pool):
        engine=Engine(b,'singbox')
        ports=[engine.launch(engine.config(i%2,i)) for i in range(14)]
        clients=[stack.enter_context(contextlib.closing(Persistent(p,b.tcp))) for p in ports[:10]]
        check(all(pool.map(Persistent.echo,clients)),'startup')
        check(all(pool.map(lambda p:heartbeat(p,b.tcp),ports[10:])),'witness startup')
        origin=TICK()
        for j in range(12):
            enabled=bool((j%4 in [1,2]) ^ bool(rep))
            before=b.usage()
            samples=[]
            fresh=[]
            witnesses=[]
            for k in range(60):
                time.sleep(max(0,origin+j*300+k*5-TICK()))
                tasks=[pool.submit(c.echo) for c in clients]
                if enabled and k%2==0:
                    witnesses.extend(pool.map(lambda p:heartbeat(p,b.tcp),ports[10:]))
                samples.extend(f.result() for f in tasks)
                if k%12==0:
                    fresh.extend(pool.map(Persistent.new_stream,clients))
            time.sleep(max(0,origin+300*(j+1)-TICK()))
            b.verify()
            row=dict(enabled=enabled,index=j,elapsed=round(TICK()-origin,3),
                     payload=summary([x for x in samples if x is not None]),missed=samples.count(None),
                     fresh=summary([x for x in fresh if x is not None]),new_missed=fresh.count(None),
                     reopens=sum(c.opens-1 for c in clients),heartbeat=len(witnesses),
                     failed=witnesses.count(False),**usage_delta(before,b.usage()))
            doc['rows'].append(row)
            save(name,doc)
            print(row,flush=True)


if __name__=='__main__':
    main(sys.argv[1])
