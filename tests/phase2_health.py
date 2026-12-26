"""Container-local, authenticated liveness experiment in the disposable CI lab."""
import contextlib
import os
from pathlib import Path
import signal
import socket
import struct
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from integration import Processes
from phase1_lab import (HOST,PROJECT,TICK,check,isolate,json_read,lab,metadata,millis,
                        parallel,probe,run,save,shape)
from phase1_links import Account,address
from phase1_recovery import PersistentEcho,docker_pair,recover,reuse,state,warm


def validate(cid,k):
    pid,seq=state(cid)
    check(pid>1 and Path(f'/proc/{pid}/exe').resolve().name==['xray','hysteria'][k] and
          os.stat(f'/proc/{pid}/ns/net').st_ino==os.stat('/proc/self/ns/net').st_ino,'CI process identity')
    return pid,seq


def block(indices):
    run('tc','qdisc','add','dev','lo','clsact')
    for j in indices:
        for field in ('src','dst'):
            run('tc','filter','add','dev','lo','egress','protocol','ip','prio','1','u32',
                'match','ip',field,address(j)+'/32','action','drop')


def heartbeat(port,tcp):
    try:
        # The Phase 1 SOCKS helper gives the CONNECT reply its own four
        # seconds. For watchdog decisions bound the entire challenge instead.
        deadline=TICK()+.7
        with socket.create_connection(('127.0.0.1',port),timeout=.7) as s:
            def read(n):
                data=bytearray()
                while len(data)<n:
                    left=deadline-TICK()
                    if left<=0:
                        raise TimeoutError
                    s.settimeout(left)
                    part=s.recv(n-len(data))
                    if not part:
                        raise ConnectionError
                    data.extend(part)
                return bytes(data)
            s.sendall(bytes([5,1,0]))
            if read(2)!=bytes([5,0]):
                return False
            s.sendall(bytes([5,1,0,1])+socket.inet_aton(HOST)+struct.pack('!H',tcp))
            head=read(4)
            if head[:3]!=bytes([5,0,0]) or head[3] not in (1,3,4):
                return False
            length=read(1)[0] if head[3]==3 else (4 if head[3]==1 else 16)
            read(length+2)
            data=os.urandom(64)
            s.sendall(b'E'+data)
            check(read(len(data))==data,'watchdog content mismatch')
            return TICK()<=deadline
    except OSError:
        return False


def observe(ids,b,active,before,start,enabled):
    # The decision has no access to the fault, target or scheduled restoration.
    history=[]
    streak=[0,0]
    decisions=[]
    for tick in range(7):
        time.sleep(max(0,start+.15+tick-TICK()))
        # Two warm witnesses per service. Independent confirmation uses a third identity.
        results=parallel(active[10:14],lambda x:heartbeat(x[0],b.tcp))
        history.append(dict(at_ms=millis(start),ok=results))
        for i in [0,1]:
            streak[i]=streak[i]+1 if not any(results[i::2]) else 0
            if streak[i]!=3 or not all(results[1-i::2]):
                continue
            decision=dict(service=i,at_ms=millis(start),action='hold')
            decisions.append(decision)
            if heartbeat(active[14+i][0],b.tcp):
                decision['action']='healthy_confirmation'
            elif state(ids[i])!=before[i]:
                decision['action']='process_changed'
            elif enabled:
                check(validate(ids[i],i)==before[i],'process changed before intervention')
                run('docker','restart','--time','1',ids[i])
                decision.update(action='restart',done_ms=millis(start))
            else:
                decision['action']='observe'
        if decisions:
            break
    return history,decisions


def exercise(ids,b,which,fault,enabled):
    who=[0,1]*8
    with contextlib.closing(Processes(b.work)) as ps:
        active=warm(b,who,ps)
        before=[validate(cid,i) for i,cid in enumerate(ids)]
        pid=before[which][0]
        stopped=fault in ('hang','brief')
        blocked={'wan':range(10),'global':range(16),'witness':[10+which,12+which],
                 'blind':[10+which,12+which,14+which]}
        if fault in blocked:
            block(blocked[fault])
        start=TICK()
        if stopped:
            os.kill(pid,signal.SIGSTOP)
        elif fault=='crash':
            os.kill(pid,signal.SIGKILL)

        def release():
            if not stopped and fault not in blocked:
                return None
            time.sleep(max(0,start+(.9 if fault=='brief' else 12)-TICK()))
            if stopped and state(ids[which])[0]==pid:
                check(validate(ids[which],which)==before[which],'release identity')
                os.kill(pid,signal.SIGCONT)
            if fault in blocked:
                run('tc','qdisc','del','dev','lo','clsact')
            return millis(start)

        def new_identity_check():
            # Same account, fresh local process. Fixed offset is identical in both arms.
            if fault not in ('hang','crash'):
                return None
            time.sleep(max(0,start+5.5-TICK()))
            with contextlib.closing(Processes(b.work)) as new:
                port=b.launch(b.config(which,which),new)
                return recover(port,b.tcp,start,limit=60)

        with ThreadPoolExecutor(max_workers=13) as pool:
            cleanup=pool.submit(release)
            watch=pool.submit(observe,ids,b,active,before,start,enabled)
            newcomer=pool.submit(new_identity_check)
            tests=[pool.submit(recover,port,b.tcp,start,60) for port,_ in active[:10]]
            history,decisions=watch.result()
            released=cleanup.result()
            fresh=[task.result() for task in tests]
        old=parallel(active[:10],lambda pair:reuse(pair[1],TICK()))
        for _,sock in active[10:]:
            sock.close()
        after=[validate(cid,i) for i,cid in enumerate(ids)]
        def post(i):
            # Retain the original .7 s check followed by the same 10 s retry test.
            # A failure is a recorded negative result. Continue for timing only.
            port=active[14+i][0]
            mark=TICK()
            immediate=heartbeat(port,b.tcp)
            first=immediate or recover(port,b.tcp,TICK(),10)['ok_ms'] is not None
            ms=millis(mark) if first else recover(port,b.tcp,mark,60)['ok_ms']
            return dict(immediate=immediate,passed_10s=first,ms=ms)
        post_health=parallel([0,1],post)
        print(fault,enabled,'post-fault health',post_health,flush=True)
        return dict(fault=fault,target=which,enabled=enabled,checks=history,decisions=decisions,
                    post_health=post_health,restored_ms=released,fresh=fresh,old=old,new_process=newcomer.result(),
                    changed=[a[0]!=b0[0] for a,b0 in zip(after,before)],
                    restarts=[a[1]-b0[1] for a,b0 in zip(after,before)])


def main(name):
    cpu=isolate()
    suite,k,rep=name.split('-')
    k,rep=int(k),int(rep)
    faults=['hang','wan','brief','witness','global','crash']
    if suite=='blind':
        faults=['blind']
    if suite=='pilot':
        faults=['hang','witness','global','crash']
    doc=dict(**metadata(),mode=name,core=json_read(PROJECT/'spec/contracts.json')['sing_box_revision'],rows=[])
    with lab(cpu,16,PersistentEcho,external=True) as b,docker_pair(b) as ids,shape(b):
        engine=Account(b,'singbox')
        for fault in faults:
            for enabled in ([False,True] if rep in (0,3) else [True,False]):
                row=exercise(ids,engine,k,fault,enabled)
                doc['rows'].append(row)
                save(name,doc)
                print(k,fault,enabled,row['changed'],row['decisions'],flush=True)
                if any(row['changed']):
                    time.sleep(11)


if __name__=='__main__':
    main(sys.argv[1])
