"""Cross-check recovery with the same pinned transport build and a SOCKS ingress."""
import sys

from phase1_controls import Engine
from phase1_lab import PROJECT, isolate, json_read, lab, metadata, save, shape
from phase1_recovery import PersistentEcho, protocols, outage, storm


def main(mode):
    cpu=isolate()
    doc=dict(**metadata(),mode=mode,core=json_read(PROJECT/'spec/contracts.json')['sing_box_revision'],rows=[])
    def record(row):
        doc['rows'].append(row)
        save(mode,doc)
        print(mode,len(doc['rows']),len(row['protocols']),sum(
            x['ok_ms'] is not None for x in row.get('fresh',row.get('clients'))),flush=True)
    kind=mode.split('-')[1]
    with lab(cpu,20,PersistentEcho) as b:
        transport=Engine(b,'singbox')
        if mode.startswith('storm-'):
            with shape(b,jitter=5,loss=.3):
                for rep in range(4):
                    for n in (1,2,5,10,20):
                        if n>1 or kind!='mix':
                            record(storm(transport,protocols(kind,n,rep)))
        else:
            with shape(b):
                for rep in range(3):
                    for n in (5,20):
                        record(outage(transport,protocols(kind,n,rep),int(mode.split('-')[-1])))


if __name__=='__main__':
    main(sys.argv[1])
