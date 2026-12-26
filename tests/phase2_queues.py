"""A/B fixtures for fair sharing, spare capacity and active queue management."""
import contextlib
import itertools
import json
import re
import sys

from phase1_lab import PROJECT, check, isolate, json_read, lab, metadata, run, save, shape
from phase1_mixed import Stream, trial
from phase1_links import Account, address, links

SHARED = ['phase1','wire','fifo','fq','fixed','borrow','cake']
SEPARATE = ['phase1','wire','borrow','cake']
SPARE = ['phase1','fixed','borrow','cake']


def classifier(dev, parent, field, i, classid):
    run('tc','filter','add','dev',dev,'parent',parent,'protocol','ip','prio','1',
        'u32','match','ip',field,address(i)+'/32','flowid',classid)


def schedule(parent, major, field, policy, users, cap):
    def queue(at,tag,*values):
        run('tc','qdisc','add','dev','lo','parent',at,'handle',str(tag)+':',*values)
    if policy=='wire':
        queue(parent,major,'pfifo','limit','10000')
        return
    if policy=='cake':
        queue(parent,major,'cake','bandwidth',str(cap)+'kbit','besteffort','raw',
              'dual-srchost' if field=='src' else 'dual-dsthost')
        return
    divided=policy in ('fixed','borrow')
    queue(parent,major,'htb','default','10')
    def rate_class(outer,minor,base,ceiling):
        run('tc','class','add','dev','lo','parent',outer,'classid',minor,
            'htb','rate',str(base)+'kbit','ceil',str(ceiling)+'kbit',
            'burst','16k','cburst','16k','quantum','1514')
    trunk=f'{major}:1'
    rate_class(str(major)+':',trunk,cap,cap)
    for i in range(users if divided else 1):
        name=f'{major}:{10+i}'
        floor=cap//users if divided else cap
        rate_class(trunk,name,floor,floor if policy=='fixed' else cap)
        if divided:
            classifier('lo',str(major)+':',field,i,name)
        leaf=['pfifo','limit','10000'] if policy=='fifo' else ['fq_codel','limit','10000','target','5ms','interval','100ms']
        queue(name,major*10+i,*leaf)


def access(dev,field,n,rtt,jitter,loss,rate,limit):
    # One IFB per direction. A queue here represents the downstream access
    # link AFTER the candidate scheduler. Only client VPN sockets are redirected.
    args=['netem','limit',str(limit),'delay',f'{rtt/2:g}ms']
    if jitter:
        args.append(str(jitter)+'ms')
    args+=['loss',str(loss)+'%','rate',str(rate)+'mbit']
    if n==1:
        run('tc','qdisc','add','dev',dev,'root','handle','10:',*args)
        return
    run('tc','qdisc','add','dev',dev,'root','handle','1:','prio','bands','3','priomap',*(['0']*16))
    for i in range(n):
        group=2+i//10
        minor=2+i%10
        if minor==2:
            run('tc','qdisc','add','dev',dev,'parent',f'1:{group}','handle',f'{group}:',
                'prio','bands','11','priomap',*(['0']*16))
        run('tc','qdisc','add','dev',dev,'parent',f'{group}:{minor:x}','handle',f'{100+i}:',*args)
        classifier(dev,str(group)+':',field,i,f'{group}:{minor:x}')
        classifier(dev,'1:',field,i,f'1:{group}')


class Scheduler:
    def __init__(self,policy,n,layout):
        self.policy=policy
        self.n=n
        self.links=n if layout=='separate' else 1
        self.classes=20 if layout=='spare' else n
        self.directions=[('ifbtx','src'),('ifbrx','dst')]

    @contextlib.contextmanager
    def __call__(self,b,rtt,jitter,loss,rate,limit):
        # All endpoint addresses are test aliases in a disposable loopback namespace.
        # Filter by the client IP only. The local application leg is untouched.
        with contextlib.ExitStack() as cleanup:
            run('tc','qdisc','add','dev','lo','root','handle','1:','prio','bands','3','priomap',*(['0']*16))
            cleanup.callback(run,'tc','qdisc','del','dev','lo','root')
            run('tc','qdisc','add','dev','lo','clsact')
            cleanup.callback(run,'tc','qdisc','del','dev','lo','clsact')
            for band,(dev,field) in enumerate(self.directions,2):
                run('ip','link','add',dev,'type','ifb')
                cleanup.callback(run,'ip','link','del',dev)
                run('ip','link','set',dev,'mtu','1500','txqueuelen','20000','up')
                access(dev,field,self.links,rtt,jitter,loss,rate,limit)
                schedule('1:'+str(band),band*10,field,self.policy,self.classes,950*rate*self.links)
                for i in range(self.n):
                    classifier('lo','1:',field,i,'1:'+str(band))
                    run('tc','filter','add','dev','lo','ingress','protocol','ip','prio','1',
                        'u32','match','ip',field,address(i)+'/32','action','mirred','egress','redirect','dev',dev)
            yield

    def counters(self):
        queues=[]
        for dev,_ in self.directions:
            report=json.loads(run('tc','-s','-j','qdisc','show','dev',dev))
            queues.extend([[dev+r['handle'],r['packets'],r['drops']] for r in report if r['kind']=='netem'])
        allq=json.loads(run('tc','-s','-j','qdisc','show','dev','lo'))
        kind={'wire':'pfifo','cake':'cake','fifo':'pfifo'}.get(self.policy,'fq_codel')
        leaves=[q for q in allq if q['kind']==kind and q['handle']!='0:']
        count=self.classes if self.policy in ('borrow','fixed') else 1
        active=self.n if count>1 else 1
        check(len(leaves)==2*count and sum(q['packets']>0 for q in leaves)==2*active,
              'scheduler not exercised '+str([(q['kind'],q['handle'],q.get('packets')) for q in allq]))
        self.leaves=[{k:q[k] for k in ('kind','handle','packets','drops','bytes')} for q in leaves]
        if self.policy in ('fixed','borrow'):
            classes=run('tc','-s','class','show','dev','lo')
            borrowed=re.findall(r'borrowed:\s*(\d+)',classes)
            check(len(borrowed)>=2*count,'missing HTB class counters')
            self.borrowed=sum(map(int,borrowed))
        return queues,2*self.links


def main(name):
    cpu=isolate()
    suite,rep=name.split('-')
    rep=int(rep)
    doc=dict(**metadata(),mode=name,core=json_read(PROJECT/'spec/contracts.json')['sing_box_revision'],rows=[])
    pilot=suite=='cal'
    layouts={'shared':SHARED,'separate':SEPARATE,'spare':SPARE}
    if pilot:
        cells=[('shared',2,100,20,.3,50),('separate',20,100,20,.3,50),('spare',2,100,20,.3,50)]
    elif suite=='paths':
        cells=[(mode,n,100,20,.3,50) for mode,n in [('separate',2),('separate',20),('spare',2)]]
    elif suite=='stress':
        cells=[('shared',n,300,50,5,10) for n in [2,20]]
    else:
        cells=[('shared',n,100,j,.3,50) for n,j in itertools.product([2,5,10,20],[0,20])]
    with lab(cpu,20,Stream) as b:
        engine=Account(b,'singbox')
        for key,n,rtt,jitter,loss,rate in cells:
            engine.accounts=n
            policies=layouts[key]
            # Reverse the order within both probe ownership groups.
            if rep>=2:
                policies=policies[::-1]
            for policy in policies:
                shaper=(links if key=='separate' else shape) if policy=='phase1' else Scheduler(policy,n,key)
                row=trial(engine,[(j+rep)%2 for j in range(n)],rtt,jitter,loss,rate,5 if pilot else 30,shaper=shaper)
                row.update(layout=key,policy=policy,rep=rep)
                if policy!='phase1':
                    row['scheduler']=shaper.leaves
                    row['borrowed']=getattr(shaper,'borrowed',None)
                doc['rows'].append(row)
                save(name,doc)
                print(key,n,jitter,policy,row['goodput_mbps'],row['echo']['status'],row['borrowed'] if policy!='phase1' else '',flush=True)


if __name__=='__main__':
    main(sys.argv[1])
