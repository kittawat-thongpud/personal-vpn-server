"""Same server and clients under a common bottleneck and independent last miles."""
import contextlib
import sys

from integration import json_read, json_write
from phase1_controls import Engine
from phase1_lab import PROJECT, isolate, lab, metadata, run, save, shape
from phase1_mixed import Stream, trial


def address(i):
    return f'127.0.0.{i+10}'


class Account(Engine):
    def config(self,proto,user):
        port,cmd=super().config(proto,user)
        doc=json_read(cmd[-1])
        doc['outbounds'][0]['inet4_bind_address']=address(user)
        json_write(cmd[-1],doc)
        return port,cmd


@contextlib.contextmanager
def links(b,rtt,jitter,loss,rate,limit):
    # Group by tens to stay within the 16-band maximum per prio qdisc.
    # Only the client VPN outbound is bound to an account address.
    n=b.accounts
    def match(handle,field,i,band):
        run('tc','filter','add','dev','lo','protocol','ip','parent',f'{handle}:','prio','1',
            'u32','match','ip',field,address(i)+'/32','flowid',f'{handle}:{band:x}')
    run('tc','qdisc','add','dev','lo','root','handle','1:','prio','bands','5','priomap',*(['0']*16))
    try:
        for i in range(n):
            for direction,field in enumerate(['src','dst']):
                root=2+2*(i//10)+direction
                parent=10+root
                band=2+i%10
                if band==2:
                    run('tc','qdisc','add','dev','lo','parent',f'1:{root}','handle',f'{parent}:',
                        'prio','bands','11','priomap',*(['0']*16))
                run('tc','qdisc','add','dev','lo','parent',f'{parent}:{band:x}','handle',f'{100+2*i+direction}:',
                    'netem','limit',str(limit),'delay',f'{rtt/2:g}ms',f'{jitter}ms','loss',f'{loss}%',
                    'rate',f'{rate:g}mbit')
                match(parent,field,i,band)
                match(1,field,i,root)
        yield
    finally:
        run('tc','qdisc','del','dev','lo','root')


def main(mode):
    cpu=isolate()
    rep=int(mode[-1])
    doc=dict(**metadata(),mode=mode,core=json_read(PROJECT/'spec/contracts.json')['sing_box_revision'],rows=[])
    with lab(cpu,20,Stream) as b:
        engine=Account(b,'singbox')
        for n in [2,20]:
            engine.accounts=n
            modes=['shared','equal_total','per_user']
            if rep in (0,3):
                modes.reverse()
            for setting in modes:
                rate=50/n if setting=='equal_total' else 50
                row=trial(engine,[(i+rep)%2 for i in range(n)],100,20,.3,rate,30,
                          shaper=shape if setting=='shared' else links)
                row.update(setting=setting,rep=rep)
                doc['rows'].append(row)
                save(mode,doc)
                print(n,setting,len(row['queues']),row['goodput_mbps'],row['server_cpu'],flush=True)


if __name__=='__main__':
    main(sys.argv[1])
