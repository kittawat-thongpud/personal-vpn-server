"""Attribution controls with the client release's pinned sing-box transport on Linux."""
import base64
import contextlib
import json
import os
from pathlib import Path
import signal
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from integration import Processes, json_read, json_write
from phase1_lab import (TICK, PROJECT, check, isolate, lab, metadata, millis, parallel, probe,
                        save, shape)
from phase1_mixed import Stream, trial
from phase1_recovery import PersistentEcho, docker_pair, recover, state


def config(b,proto,user,engine):
    port,cmd=b.config(proto,user)
    if engine=='native':
        return port,cmd
    path=cmd[-1]
    c=json_read(path)
    # Same outbound fields as Android Model.kt. No TUN or application recovery FSM.
    tls=dict(enabled=True)
    out=dict(type='hysteria2' if proto else 'vless',tag='tunnel',server='127.0.0.1',
             server_port=b.transport[proto],tls=tls)
    if proto:
        out['password']=c['auth']
        tls.update(server_name=c['tls']['sni'],certificate_sha256=[
            base64.b64encode(bytes.fromhex(c['tls']['pinSHA256'])).decode()])
        if 'obfs' in c:
            out['obfs']=dict(type='salamander',password=c['obfs']['salamander']['password'])
    else:
        native=c['outbounds'][0]
        out['uuid']=native['settings']['vnext'][0]['users'][0]['id']
        out['flow']='xtls-rprx-vision'
        r=native['streamSettings']['realitySettings']
        tls.update(server_name=r['serverName'],utls=dict(enabled=True,fingerprint='chrome'),
                   reality=dict(enabled=True,public_key=r['password'],short_id=r['shortId']))
    json_write(path,dict(log=dict(disabled=True),inbounds=[dict(type='socks',listen='127.0.0.1',
              listen_port=port)],outbounds=[out]))
    return port,['env','GOMAXPROCS=1',PROJECT/'.cache/phase1-core','run','-c',path]


class Engine:
    def __init__(self,b,flavor):
        self.b=b
        self.flavor=flavor

    def config(self,proto,user):
        return config(self.b,proto,user,self.flavor)

    def __getattr__(self,attr):
        return getattr(self.b,attr)


def compare(b,ids,round_id):
    # Existing and newly launched clients use identical credentials. Each PID
    # remains alive for the entire observation period unless it exits on its own.
    engines=['native','singbox']*5
    with contextlib.closing(Processes(b.work)) as procs:
        configs=[config(b,1,j,engine) for j,engine in enumerate(engines)]
        fresh=[config(b,1,j,engine) for j,engine in enumerate(engines)]
        def start(cfg):
            port=b.launch(cfg,procs)
            probe(port,b.tcp)
            return port
        ports=parallel(configs,start)
        processes={int(Path(log.name).stem.removeprefix('client')):p for p,log in procs.items}
        before=state(ids[1])
        pid=before[0]
        check(pid>1 and Path(f'/proc/{pid}/exe').resolve().name=='hysteria' and
              os.stat(f'/proc/{pid}/ns/net').st_ino==os.stat('/proc/self/ns/net').st_ino,'wrong namespace')
        t=TICK()
        os.kill(pid,signal.SIGKILL)
        def newcomer(cfg):
            time.sleep(max(0,t+2-TICK()))
            mark=TICK()
            try:
                port=b.launch(cfg,procs)
            except RuntimeError:
                return dict(start_ms=millis(t),ok_ms=None,attempts=0)
            return dict(start_ms=round((mark-t)*1000,3),**recover(port,b.tcp,t,limit=120))
        with ThreadPoolExecutor(max_workers=20) as pool:
            a=[pool.submit(recover,p,b.tcp,t,120) for p in ports]
            f=[pool.submit(newcomer,c) for c in fresh]
            old=[v.result() for v in a]
            new=[v.result() for v in f]
        after=state(ids[1])
        check(after[1]==before[1]+1,'expected exactly one Docker restart')
        return dict(round=round_id,engines=engines,old=old,new=new,
                    exits=[processes[p].poll() for p in ports],restarts=after[1]-before[1])


def main(mode):
    cpu=isolate()
    doc=dict(**metadata(),mode=mode,core=json_read(PROJECT/'spec/contracts.json')['sing_box_revision'],rows=[])
    if mode=='hy2-resume':
        with lab(cpu,10,PersistentEcho,external=True) as b, docker_pair(b) as ids, shape(b):
            for rep in range(3):
                r=compare(b,ids,rep)
                doc['rows'].append(r)
                save(mode,doc)
                print('round',rep,'original client ms',[v['ok_ms'] for v in r['old']],
                      'new client ms',[v['ok_ms'] for v in r['new']],flush=True)
                time.sleep(11)
    else:
        rep=int(mode[-1])
        with lab(cpu,20,Stream) as b:
            for n in (2,10,20):
                for j in (0,20):
                    for flavor in (['singbox','native'] if rep%2 else ['native','singbox']):
                        row=trial(Engine(b,flavor),[(i+rep)%2 for i in range(n)],100,j,.3,50,30)
                        row.update(flavor=flavor,rep=rep)
                        doc['rows'].append(row)
                        save(mode,doc)
                        print(n,j,flavor,row['jain'],row['echo']['status'],flush=True)


if __name__=='__main__':
    main(sys.argv[1])
