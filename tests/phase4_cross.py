"""Test whether increasing only the kernel ceiling also helps downstream bursts."""
import contextlib
import sys

from integration import Processes
from phase1_lab import probe,save
from phase1_mixed import allocate_window
from phase4_lab import BASE,Engine,document,lab,path,restart,sandbox
from phase4_udp import make_flow,sample,seed,verify_budget

ARMS=[(BASE,BASE),(1<<20,BASE),(1<<20,1<<20),(4<<20,BASE),(4<<20,4<<20)]
LOADS=[('smooth' if ms==0 else 'burst',rate,ms)
       for rate in (2.47,3.54,4.85) for ms in (0,250)]+[('batch',56.5,40)]


def main(name):
    rep=int(name.split('-')[-1])
    with sandbox() as (cpu,set_rx),lab(cpu,1) as b:
        engine=Engine(b,'singbox')
        doc=dict(**document(name),engine=engine.flavor)
        for load in LOADS[::(-1 if rep%2 else 1)]:
            for cap,default in ARMS[rep:]+ARMS[:rep]:
                allocate_window()
                set_rx(cap,default)
                restart(b,1)
                set_rx()
                with path(b),contextlib.ExitStack() as stack:
                    ps=stack.enter_context(contextlib.closing(Processes(b.work)))
                    port=engine.launch(engine.config(1,0),ps)
                    probe(port,b.tcp)
                    endpoint=make_flow(stack,port)
                    try:
                        set_rx(cap,default)
                        flows=[seed(endpoint)]
                    finally:
                        set_rx()
                    observed=verify_budget(b,flows,False,default,cap)
                    row=sample(b,flows,port,False,default,load,6,cap)
                    row.update(size=default,cap=cap,listener_rb=observed['listener_rb'],
                               forward_rb=observed['forward_rb'])
                    print(load,cap,default,row['offered'],sum(row['counts']),row['drops'],flush=True)
                    doc['rows'].append(row)
                    b.verify()
                    save(name,doc)


if __name__=='__main__':
    main(sys.argv[1])
