"""Exercise the isolated path and verify actual receive budgets before the A/B runs."""
import contextlib
import sys
from integration import Processes
from phase1_lab import check,probe,save
from phase4_lab import lab
from phase4_lab import BASE,SIZES,Engine,counters,document,path,restart,sandbox,sockets


def main(name):
    with sandbox() as (cpu,set_rx),lab(cpu,1) as b,path(b):
        doc=document(name)
        for size in SIZES:
            set_rx(size)
            restart(b,1)
            server=sockets()[b.transport[1]]
            set_rx()
            with contextlib.closing(Processes(b.work)) as ps:
                engine=Engine(b,'native')
                times=[probe(engine.launch(engine.config(i,0),ps),b.tcp) for i in [0,1]]
            row=dict(size=size,listener=server,ms=times,queues=counters())
            doc['rows'].append(row)
            print(row,flush=True)
            save(name,doc)
            check(min(times)>=100 and all(c[0]>0 for c in row['queues'].values()),'link delay')
            check(server['rb']==2*size and server['tb']==2*BASE,'actual socket budgets')


if __name__=='__main__':main(sys.argv[1])
