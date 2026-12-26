"""Confirm TCP congestion and queue interactions using the pinned user-space core."""
from itertools import product
import sys

from phase1_lab import PROJECT, isolate, json_read, lab, metadata, save, shape
from phase1_links import Account
from phase1_mixed import Stream, trial
from phase2_cc import install
from phase2_queues import Scheduler


def main(name):
    rep=int(name[-1])
    cpu=isolate()
    doc=dict(**metadata(),mode=name,core=json_read(PROJECT/'spec/contracts.json')['sing_box_revision'],
             rows=[],observed={})
    with lab(cpu,20,Stream) as b:
        engine=Account(b,'singbox')
        base=b.work/'original.json'
        base.write_bytes(b.x.read_bytes())
        arms=['default','bbr']
        cells=list(product([2,20],[(100,20,.3),(300,50,5)],['tcp','phase1','fq','borrow','cake']))
        if rep in (1,2):
            arms.reverse()
        if rep>=2:
            cells.reverse()
        for arm in arms:
            doc['observed'][arm]=install(b,0,base,arm)
            for n,(rtt,jitter,loss),policy in cells:
                who=[0]*n if policy=='tcp' else [(j+rep)%2 for j in range(n)]
                shaper=shape if policy in ('tcp','phase1') else Scheduler(policy,n,'shared')
                row=trial(engine,who,rtt,jitter,loss,50,30,shaper=shaper)
                row.update(arm=arm,policy=policy,rep=rep)
                if shaper is not shape:
                    row['scheduler']=shaper.leaves
                doc['rows'].append(row)
                save(name,doc)
                print(arm,n,rtt,policy,row['goodput_mbps'],row['echo']['status'],flush=True)


if __name__=='__main__':
    main(sys.argv[1])
