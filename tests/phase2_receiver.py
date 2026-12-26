"""Recheck the clustered zero-byte result, controlling receiver pre-payload idle timeout."""
import select
import socket
import sys

from phase1_lab import PROJECT, TICK, isolate, json_read, lab, metadata, millis, save, shape
from phase1_links import Account
from phase1_mixed import Stream, trial
from phase2_cc import install
from phase2_queues import Scheduler


class TimedStream(Stream):
    def handle(self):
        trace=type(self).trace
        start=TICK()
        try:
            if not select.select([self.request],[],[],trace['limit'])[0]:
                trace['idle_closes']+=1
                return
            cmd=self.request.recv(1,socket.MSG_PEEK)
            if cmd==b'D':
                trace['wait_ms'].append(millis(start))
            elif not cmd:
                trace['closed_before_data']+=1
            super().handle()
        except OSError:
            trace['errors']+=1


def main(name):
    rep=int(name[-1])
    cpu=isolate()
    doc=dict(**metadata(),mode=name,core=json_read(PROJECT/'spec/contracts.json')['sing_box_revision'],
             rows=[],observed={})
    with lab(cpu,20,TimedStream) as b:
        engine=Account(b,'singbox')
        base=b.work/'original.json'
        base.write_bytes(b.x.read_bytes())
        # Bind the instrumented listener's counters without changing transport configuration.
        TimedStream.trace={'limit':8,'wait_ms':[],'idle_closes':0,'closed_before_data':0,'errors':0}
        arms=['default','bbr']
        if rep in (1,2):
            arms.reverse()
        for arm in arms:
            doc['observed'][arm]=install(b,0,base,arm)
            for repeat in range(2):
                for policy in ['phase1','fq','borrow']:
                    for idle in ([8,90] if (rep+repeat)%2==0 else [90,8]):
                        trace=dict(limit=idle,wait_ms=[],idle_closes=0,closed_before_data=0,errors=0)
                        TimedStream.trace=trace
                        # Probe REALITY first to reproduce the original failing cell.
                        who=[j%2 for j in range(20)]
                        shaper=shape if policy=='phase1' else Scheduler(policy,20,'shared')
                        row=trial(engine,who,300,50,5,50,30,shaper=shaper)
                        row.update(arm=arm,policy=policy,rep=rep,repeat=repeat,receiver=trace)
                        doc['rows'].append(row)
                        save(name,doc)
                        print(arm,policy,idle,trace['idle_closes'],sum(x[0]==0 for x in row['downloads']),flush=True)


if __name__=='__main__':
    main(sys.argv[1])
