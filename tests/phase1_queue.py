"""Queue-depth sensitivity of the artificial WAN. No server tuning."""
import sys

from phase1_controls import Engine
from phase1_lab import PROJECT, isolate, json_read, lab, metadata, save
from phase1_mixed import Stream, trial


def main(mode):
    cpu=isolate()
    rep=int(mode[-1])
    doc=dict(**metadata(),mode=mode,core=json_read(PROJECT/'spec/contracts.json')['sing_box_revision'],rows=[])
    with lab(cpu,20,Stream) as b:
        engine=Engine(b,'singbox')
        for n in (2,20):
            for j in (0,20):
                for cap in ([512,10000] if rep in (0,3) else [10000,512]):
                    row=trial(engine,[(i+rep)%2 for i in range(n)],100,j,.3,50,30,queue_limit=cap)
                    row.update(queue_limit=cap,rep=rep)
                    doc['rows'].append(row)
                    save(mode,doc)
                    print(n,j,cap,row['jain'],row['echo']['status'],flush=True)


if __name__=='__main__':
    main(sys.argv[1])
