"""Per-user recovery evidence in disposable network namespaces only."""
import contextlib
import json
import os
from pathlib import Path
import signal
import socket
import socketserver
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import yaml

from integration import Processes, exact
from phase1_lab import (TICK, PROJECT, NAMES, check, connect, isolate, lab, metadata, millis,
                        parallel, probe, request, run, save, shape, usage_delta)


class PersistentEcho(socketserver.BaseRequestHandler):
    # A 60 s network outage must not be confused with a short fixture idle timeout.
    def handle(self):
        self.request.settimeout(240)
        self.request.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            check(exact(self.request,1)==b'E', 'echo protocol')
            while data := self.request.recv(2048):
                self.request.sendall(data)
        except OSError:
            pass


def protocols(kind,n,rep):
    return [int(kind)]*n if kind!='mix' else [(j+rep)%2 for j in range(n)]


def warm(b, who, procs):
    cfgs = [b.config(proto,j) for j,proto in enumerate(who)]
    def one(cfg):
        port = b.launch(cfg,procs)
        sock = connect(port,b.tcp)
        sock.settimeout(6)
        request(sock,True)
        return port, sock
    return parallel(cfgs,one)


def recover(port,tcp,start,limit=30):
    attempts = 0
    while TICK()-start < limit:
        attempts += 1
        try:
            probe(port,tcp,1.5)
            ms = millis(start)
            return dict(ok_ms=ms if ms<=1000*limit else None,attempts=attempts)
        except OSError:
            time.sleep(.25)
    return dict(ok_ms=None,attempts=attempts)


def reuse(sock,start):
    try:
        sock.settimeout(15)
        request(sock,False)
        return millis(start)
    except OSError:
        return None
    finally:
        sock.close()


def storm(b, who):
    # Recreate all previously active clients together, generating distinct authentications.
    with contextlib.closing(Processes(b.work)) as procs:
        old = warm(b,who,procs)
        for _,s in old:
            s.close()
    with contextlib.closing(Processes(b.work)) as procs:
        cfgs = [b.config(proto,j) for j,proto in enumerate(who)]
        gate = threading.Barrier(len(who),timeout=10)
        def one(cfg):
            gate.wait()
            start = TICK()
            try:
                port = b.launch(cfg,procs)
            except RuntimeError:
                return dict(first_ms=None,ok_ms=None,attempts=0,listener=False)
            try:
                probe(port,b.tcp,4)
                ms=millis(start)
                return dict(first_ms=ms,ok_ms=ms,attempts=1,listener=True)
            except OSError:
                result = recover(port,b.tcp,start)
                return dict(first_ms=None,ok_ms=result['ok_ms'],attempts=1+result['attempts'],listener=True)
        t0=b.usage()
        clients=parallel(cfgs,one)
        b.verify()
        return dict(protocols=who,clients=clients,**usage_delta(t0,b.usage()))


def change_link(blocked):
    for band in (2,3):
        run('tc','qdisc','change','dev','lo','parent',f'1:{band}','handle',f'{band}0:',
            'netem','limit','10000','delay','50ms','loss','100%' if blocked else '0%','rate','100mbit')


def outage(b,who,seconds):
    with contextlib.closing(Processes(b.work)) as procs:
        active = warm(b,who,procs)
        change_link(True)
        start = TICK()
        try:
            time.sleep(.2)
            # Concurrent negative controls also exercise client transport recovery.
            with ThreadPoolExecutor(max_workers=len(active)) as pool:
                def blocked(pair):
                    try:
                        probe(pair[0],b.tcp,1)
                    except OSError:
                        return True
                    return False
                controls = list(pool.map(blocked,active))
            check(all(controls),'transport did not drop every control')
            time.sleep(max(0,start+seconds-TICK()))
        finally:
            change_link(False)
        restored = TICK()
        with ThreadPoolExecutor(max_workers=2*len(active)) as pool:
            streams = [pool.submit(reuse,s,restored) for _,s in active]
            fresh = [pool.submit(recover,port,b.tcp,restored) for port,_ in active]
            results = [x.result() for x in fresh]
            resumed = [x.result() for x in streams]
        b.verify()
        return dict(protocols=who,blackout_s=seconds,actual_s=round(restored-start,3),
                    controls_blocked=sum(controls),fresh=results,existing_ms=resumed)


@contextlib.contextmanager
def docker_pair(b):
    # The anchor has only loopback. Keep the release restart policy, runtime
    # mounts, images and service identities. Expose no container ports.
    spec = yaml.safe_load((PROJECT/'compose.yaml').read_text())
    spec.pop('x-runtime')
    spec.pop('networks')
    spec['name']='pvn-phase1-ci'
    del spec['services']['hysteria-acme']
    for svc in spec['services'].values():
        for key in ('ports','networks','build','sysctls'):
            svc.pop(key,None)
        check(svc['restart']=='unless-stopped','restart policy drift')
        svc.update(network_mode='container:pvn-isolated-ci', cpuset=str(b.cpu),
                   mem_limit='512m', memswap_limit='512m', environment={'GOMAXPROCS':'1'})
    check(os.stat('/proc/self/ns/net').st_ino==os.stat('/proc/'+
          run('docker','inspect','--format','{{.State.Pid}}','pvn-isolated-ci')+'/ns/net').st_ino,'wrong lab')
    path = b.work/'compose.yaml'
    path.write_text(yaml.safe_dump(spec))
    compose = ['docker','compose','-f',path,'--profile','hy2']
    try:
        run(*compose,'up','-d','--no-build','--pull','never')
        time.sleep(12)
        yield [run(*compose,'ps','-q',service) for service in ('xray','hysteria')]
    finally:
        run(*compose,'down','-v')


def state(cid):
    raw = json.loads(run('docker','inspect',cid))[0]
    check(raw['Config']['Labels']['com.docker.compose.project']=='pvn-phase1-ci','unowned container')
    check(raw['HostConfig']['NetworkMode'].startswith('container:'),'wrong namespace')
    return raw['State']['Pid'],raw['RestartCount']


def crash(b,ids,which,hang):
    who = [0,1]*5
    with contextlib.closing(Processes(b.work)) as procs:
        active = warm(b,who,procs)
        before = [state(cid) for cid in ids]
        pid=before[which][0]
        expected = ['xray','hysteria'][which]
        check(pid>1 and Path(f'/proc/{pid}/exe').resolve().name==expected and
              os.stat(f'/proc/{pid}/ns/net').st_ino==os.stat('/proc/self/ns/net').st_ino,
              'not the expected isolated service')
        sent = TICK()
        if hang:
            run('docker','pause',ids[which])
        else:
            # Process death, not a manual stop issued to the Docker daemon.
            os.kill(pid,signal.SIGKILL)
        with ThreadPoolExecutor(max_workers=2*len(active)) as pool:
            fresh = [pool.submit(recover,port,b.tcp,sent) for port,_ in active]
            if hang:
                try:
                    time.sleep(12)
                    paused = state(ids[which])
                finally:
                    run('docker','unpause',ids[which])
                check(before[which]==paused,'pause was restarted')
            streams = [pool.submit(reuse,s,TICK()) for _,s in active]
            results = [x.result() for x in fresh]
            resumed = [x.result() for x in streams]
        after = [state(cid) for cid in ids]
        check(after[1-which]==before[1-which],'healthy service also restarted')
        changed=after[which][1]-before[which][1]
        return dict(protocols=who, target=which, fault='pause_12s' if hang else 'kill',
                    restarts=changed,other_restarts=0,existing_ms=resumed,fresh=results)


def main(mode):
    cpu = isolate()
    doc = dict(**metadata(),mode=mode,rows=[])
    def record(row):
        doc['rows'].append(row)
        print(mode, len(doc['rows']),row.get('fault',''),row.get('restarts',''),
              len(row['protocols']),sum(c['ok_ms'] is not None for c in row.get('fresh',row.get('clients'))),
              flush=True)
        save(mode,doc)
    if mode=='crash':
        with (lab(cpu,10,PersistentEcho,external=True) as b, docker_pair(b) as ids, shape(b)):
            for i in [0,1,1,0,0,1]:
                record(crash(b,ids,i,False))
                time.sleep(11)
            for i in (0,1):
                record(crash(b,ids,i,True))
    elif mode.startswith('storm-'):
        with lab(cpu,20,PersistentEcho) as b, shape(b,jitter=5,loss=.3):
            for rep in range(4):
                for n in (1,2,5,10,20):
                    if n>1 or mode!='storm-mix':
                        record(storm(b,protocols(mode.split('-')[1],n,rep)))
    else:
        _,kind,seconds=mode.split('-')
        with lab(cpu,20,PersistentEcho) as b, shape(b):
            for rep in range(3):
                for n in (5,20):
                    record(outage(b,protocols(kind,n,rep),int(seconds)))


if __name__=='__main__':
    main(sys.argv[1])
