"""Disposable Actions lab. Never point a client, a probe or a counter at a live host."""
import contextlib
import json
import os
from pathlib import Path
import re
import socket
import sys
import time

from phase1_lab import PROJECT, check, isolate, lab as base_lab, metadata, run, save
from phase1_controls import Engine

BASE=208*1024
SIZES=[BASE, 1<<20, 2<<20, 4<<20, 8<<20]
DELAY='56300us'


@contextlib.contextmanager
def sandbox():
    # Some kernels expose net.core socket ceilings only to the initial netns.
    # Open those numeric knobs in the temporary hosted VM before unsharing.
    check(sys.platform=='linux' and os.environ.get('GITHUB_ACTIONS')=='true' and
          os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.geteuid()==0,'hosted VM only')
    knobs=('rmem_max','rmem_default','wmem_max','wmem_default')
    with contextlib.ExitStack() as stack:
        paths={k:Path('/proc/sys/net/core')/k for k in knobs}
        files={k:stack.enter_context(open(p,'r+')) for k,p in paths.items()}
        os.unshare(os.CLONE_NEWNET)
        cpu=isolate()
        check(os.stat('/proc/self/ns/net').st_ino!=os.stat('/proc/1/ns/net').st_ino,'isolation')
        for k,p in paths.items():
            if p.exists() and os.access(p,os.W_OK) and p.stat().st_mode & 0o200:
                files[k]=stack.enter_context(open(p,'r+'))
        def get(k):
            f=files[k]
            f.seek(0)
            return int(f.read())
        old={k:get(k) for k in knobs}
        def put(k,n):
            if get(k)==n:
                return
            f=files[k]
            f.seek(0)
            f.write(str(n)+'\n')
            f.flush()
            check(get(k)==n,'socket setting '+k)
        def set_rx(cap=BASE,default=BASE):
            check(cap in SIZES and default in SIZES and default<=cap,'allowed limits')
            if default<get('rmem_default'):
                put('rmem_default',default)
            put('rmem_max',cap)
            put('rmem_default',default)
        try:
            set_rx()
            put('wmem_max',BASE)
            put('wmem_default',BASE)
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as test:
                check(test.getsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF)==BASE,'default receive')
                test.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,8<<20)
                check(test.getsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF)==2*BASE,'ceiling')
            Path('/proc/sys/net/ipv4/tcp_congestion_control').write_text('bbr\n')
            check(Path('/proc/sys/net/ipv4/tcp_congestion_control').read_text().strip()=='bbr','BBR')
            run('tc','qdisc','add','dev','lo','root','handle','1:','fq_codel')
            yield cpu,set_rx
        finally:
            for k in knobs:
                put(k,old[k])


def document(name):
    return dict(**metadata(),mode=name,core=json.loads((PROJECT/'spec/contracts.json').read_text())['sing_box_revision'],
                tcp='bbr',root='fq_codel',base_bytes=BASE,delay_us=56300,rows=[])


@contextlib.contextmanager
def path(b):
    # One access emulator per direction, behind an unshaped FQ-CoDel.
    # Only encrypted packets on the disposable server ports are delayed.
    with contextlib.ExitStack() as stack:
        run('tc','qdisc','add','dev','lo','clsact')
        stack.callback(run,'tc','qdisc','del','dev','lo','clsact')
        for index,field in enumerate(('sport','dport')):
            dev='ifb'+str(index)
            run('ip','link','add',dev,'type','ifb')
            stack.callback(run,'ip','link','del',dev)
            run('ip','link','set',dev,'mtu','1500','txqueuelen','20000','up')
            run('tc','qdisc','add','dev',dev,'root','handle','10:','netem','limit','10000','delay',DELAY)
            for proto,port in zip((6,17),b.transport):
                run('tc','filter','add','dev','lo','ingress','protocol','ip','prio','1',
                    'u32','match','ip','protocol',str(proto),'0xff','match','ip',field,str(port),'0xffff',
                    'action','mirred','egress','redirect','dev',dev)
        yield


def change(loss=0,delay=DELAY):
    for dev in ('ifb0','ifb1'):
        run('tc','qdisc','change','dev',dev,'root','handle','10:','netem','limit','10000',
            'delay',delay,'loss',str(loss)+'%')


def counters():
    t={}
    for dev,kind in [('lo','fq_codel'),('ifb0','netem'),('ifb1','netem')]:
        q,=[m for m in json.loads(run('tc','-s','-j','qdisc','show','dev',dev)) if m['kind']==kind]
        t[dev]=[q[k] for k in ('packets','drops')]
    return t


def sockets():
    data={}
    for row in run('ss','-HuanmeO').splitlines():
        a=row.split()
        if not a[0].isdigit():
            a=a[1:]
        if not a[2].rsplit(':',1)[-1].isdigit():
            continue
        m=re.search(r'skmem:\(r(\d+),rb(\d+),t\d+,tb(\d+),[^)]*,d(\d+)\)',row)
        if m:
            port=int(a[2].rsplit(':',1)[-1])
            data[port]=dict(zip(('rx','rb','tb','drops'),map(int,m.groups())))
    return data


def restart(b,proto):
    old=b.servers[proto]
    old.terminate()
    old.wait(timeout=6)
    b.start(proto)
    time.sleep(.45)
    b.verify()


# Emulate the deployment's cap_drop: ALL. A privileged QUIC process can
# request a larger socket than the normal kernel ceiling on a hosted VM.
UNPRIV=['setpriv','--bounding-set=-all','--inh-caps=-all','--ambient-caps=-all','--no-new-privs']


@contextlib.contextmanager
def lab(cpu,n,*args):
    with base_lab(cpu,n,*args,external=True) as b:
        # The runner owns the release downloads (mode 0700). Give the
        # unprivileged fixture private executable copies under its own uid.
        import shutil
        b.tools=[shutil.copy(tool,b.work/('binary-'+str(i))) for i,tool in enumerate(b.tools)]
        original=b.procs.start
        def start(label,cmd):
            # Keep cgroup placement privileged, drop caps before exec.
            pos=cmd.index('GOMAXPROCS=1')+1
            return original(label,[*cmd[:pos],*UNPRIV,*cmd[pos:]])
        b.procs.start=start
        launch=b.launch
        def client(cfg,ps=None):
            port,cmd=cfg
            try:
                return launch((port,[*cmd[:2],*UNPRIV,*cmd[2:]]),ps)
            except RuntimeError:
                log=(b.work/('client'+str(port)+'.log')).read_text(errors='replace').lower()
                print('client failure indicators',[s for s in ('permission denied','not permitted',
                      'not found','setpriv','already in use','invalid','timeout','panic') if s in log])
                raise
        b.launch=client
        for i in (0,1):
            b.start(i)
        time.sleep(.65)
        b.verify()
        check(sockets()[b.transport[1]]['rb']==BASE*2,'mismatched production listener')
        yield b
