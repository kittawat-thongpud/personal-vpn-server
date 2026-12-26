"""Server-side paired congestion controls. Run only in an Actions test namespace."""
import contextlib
import itertools
import random
import sys
import time

from integration import Processes, json_read, json_write
from phase1_lab import check, connect, isolate, lab, metadata, request, run, save
from phase1_mixed import Stream, trial, matrix


def install(b, proto, base, treatment):
    path = b.h if proto else b.x
    server = b.servers[proto]
    server.terminate()
    server.wait(timeout=5)
    config = json_read(base)
    if proto == 0:
        check(treatment in ('default','bbr'), 'TCP arm')
        if treatment == 'bbr':
            stream = config['inbounds'][0]['streamSettings']
            stream.setdefault('sockopt',{})['tcpCongestion']='bbr'
    else:
        check(config['ignoreClientBandwidth'] and
              config['congestion']==dict(type='bbr',bbrProfile='standard'),'HY2 baseline drift')
        if treatment in ('conservative','aggressive'):
            config['congestion']['bbrProfile']=treatment
        elif treatment=='reno':
            config['congestion']={'type':'reno'}
        else:
            check(treatment=='default','QUIC arm')
    json_write(path,config)
    b.start(proto)
    time.sleep(.45)
    b.verify()
    with contextlib.closing(Processes(b.work)) as ps:
        port=b.launch(b.config(proto,0),ps)
        with connect(port,b.tcp) as sock:
            request(sock,True)
            if proto==0:
                cc='cubic' if treatment=='default' else treatment
                info=run('ss','-tinH','state','established','sport','=',':'+str(b.transport[0]))
                check(cc in info.split(), 'TCP congestion control not active: '+cc)
                return cc
            return config['congestion'].get('bbrProfile',config['congestion']['type'])


def main(name):
    cpu=isolate()
    parts=name.split('-')
    proto=int(parts[1])
    extra=parts[0]=='extra'
    smoke=parts[0]=='smoke'
    order=int(parts[-1])
    arms=['default','conservative' if proto else 'bbr']
    if extra or (smoke and proto):
        arms+=['reno','aggressive']
    if extra:
        arms=arms[order:]+arms[:order]
    elif order:
        arms.reverse()
    if smoke:
        cases=[([proto]*n,100,20,.3,50,5) for n in [2,20]]
    elif extra:
        cases=[([1]*n,r,j,l,50,30) for n in (2,20) for r,j,l in [(100,20,.3),(300,50,5)]]
    else:
        cases=matrix('grid-'+'-'.join(parts[1:4]))
        # Within each shard, randomize in a reproducible order then use opposite
        # block order for alternate cells, with both arms on the same runner.
        random.Random('p2-'+str(parts[1:4])).shuffle(cases)
        cases=cases[order::2]
    doc=dict(**metadata(),mode=name,arms=arms,rows=[],observed={})
    with lab(cpu,20,Stream) as b:
        base=b.work/'original.json'
        base.write_bytes((b.h if proto else b.x).read_bytes())
        for arm in arms:
            doc['observed'][arm]=install(b,proto,base,arm)
            for k,params in enumerate(cases):
                row=trial(b,*params)
                row.update(arm=arm,pair=k)
                doc['rows'].append(row)
                save(name,doc)
                print(arm,k,row['n'],row['goodput_mbps'],row['echo']['status'],flush=True)


if __name__=='__main__':
    main(sys.argv[1])
