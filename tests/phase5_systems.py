"""Rerun the Phase 4 link, outage and observer fixtures with Phase 5 controls."""
import sys

from phase1_lab import PROJECT,check,save
from phase1_links import Account
from phase1_recovery import PersistentEcho
from phase4_lab import Engine,document,lab,path,restart,sandbox
from phase4_health import FAULTS,exercise
from phase4_tcp import LOSSES,RATES,measure
from phase4_recovery import compare
from phase5_udp import activate,candidate

sys.path.insert(0,str(PROJECT))
from server.observe import assess,tcp_parse,tcp_delta


def run_tcp(b,set_rx,index,rep):
    engine=Engine(b,'singbox')
    for loss in LOSSES[rep:]+LOSSES[:rep]:
        for stale in ([False,True] if rep%2==0 else [True,False]):
            restart(b,0)
            sequence=[]
            row=measure(engine,RATES[index],loss,stale,sequence.append)
            first,*snapshots,last=map(tcp_parse,sequence)
            check(len(snapshots)==4,'sample count')
            for raw,s in zip(snapshots,row['samples']):
                stats=tcp_delta(first,raw)
                for group in ('all','active','idle'):
                    for metric in ('p50','p95','n'):
                        check(stats[group][metric]==s[group].get(metric),
                              'TCP attribution '+group+' '+metric+' '+str(stats)+' vs '+str(s[group]))
            observed=tcp_delta(first,last)
            check(observed['retrans']==row['counters']['retrans'] and observed['out']==row['counters']['out'],
                  'segment accounting')
            row['observer']=observed
            yield row


def run_health(b,set_rx,index,rep):
    engine=Account(b,'singbox')
    for arm in (['stock','forward'] if rep%2==0 else ['forward','stock']):
        activate(b,set_rx,arm)
        for fault in FAULTS[rep:]+FAULTS[:rep]:
            row=exercise(engine,index,fault)
            # Pass only allowed signals. No hidden control or fault label.
            ticks=[dict(apps=s['apps'],monitors=s['monitors']) for s in row['history']]
            result=assess(ticks)
            check(result==row['new'],'health decision parity')
            row.update(server=arm,advisory=result)
            yield row


def run_outage(b,set_rx,n,rep):
    engine=Engine(b,'singbox')
    # Compare cold and blind retain on the original build, smart on both.
    arms=[('stock','retain'),('stock','cold'),('stock','smart'),('forward','smart')]
    for server,action in arms[rep:]+arms[:rep]:
        activate(b,set_rx,server)
        for duration in (5,15,60,0):
            row=compare(engine,rep,n,duration,action)
            if action=='smart':
                check(row['running']==bool(row['retained']),'reuse must match observed client liveness')
            row.update(server=server)
            yield row


def main(name):
    role,idx,r=name.split('-')
    index,rep=int(idx),int(r)
    count={'tcp':20,'health':7,'outage':index}[role]
    test={'tcp':run_tcp,'health':run_health,'outage':run_outage}[role]
    with sandbox() as (cpu,set_rx),lab(cpu,count,PersistentEcho) as b,path(b):
        doc=dict(**document(name),images=candidate(b),engine='singbox')
        for row in test(b,set_rx,index,rep):
            doc['rows'].append(row)
            save(name,doc)
            print(name,len(doc['rows']),row.get('arm'),row.get('fault'),row.get('loss'),flush=True)


if __name__=='__main__':
    main(sys.argv[1])
