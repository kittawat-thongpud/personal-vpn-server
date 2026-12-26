"""Offline reproduction of the scoped Phase 5 server and client lab."""
import argparse
import csv
import gzip
import hashlib
import itertools
import json
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys
import tempfile

import phase4_report as p
from phase1_report import REPO, archive, fmt, med, q, require, table
from phase4_report import BASE, PROTO, savecsv

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from server.observe import assess

BASELINE=ROOT/'docs/benchmarks/phase4-103'
ARMS=['stock','rebuilt','forward','listener','both']
MIB=1<<20
JOBS={
    'pilot':(51935219379,'96e58dbf7478130430d90ba7add81e2631fdb89d',['pilot-1-0']),
    'grid':(51936022523,'dc0e61ebea6d81c8a4aaef97f0d33c46fef3fa90',
            [f'{s}-{i}-{r}' for s,i in [('cross',1)]+list(itertools.product(['front','forward'],[1,5,20]))
             for r in range(5)]),
    'systems':(51937230457,'d2450b9f47642dd9bc19606a60c54f330a247d95',
               [f'{s}-{i}-{r}' for s,indices in [('health',range(2)),('tcp',range(3)),('outage',[2,20])]
                for i in indices for r in range(4)]),
    'clients':(51938001795,'ce3bfc138b00437ecafb925532f89d21ec2f0249',[]),
}
CROSS=[('smooth' if ms==0 else 'burst',rate,ms)
       for rate in (2.47,3.54,4.85) for ms in (0,250)]+[('batch',56.5,40)]


def load(root,key):
    run,sha,names=JOBS[key]
    packed=root/(key+'.json.gz')
    if packed.exists():
        docs=json.loads(gzip.decompress(packed.read_bytes()))
    else:
        files=sorted((root/str(run)).rglob('*.json'))
        docs={f.stem:json.loads(f.read_bytes()) for f in files}
        require(len(files)==len(docs),'duplicate artifact')
    require(set(docs)==set(names),f'{key}: expected {len(names)}, got {len(docs)}')
    images=set()
    for name,d in docs.items():
        require(d['mode']==name and d['sha']==sha and d['cap_mib']==1024 and d['cpu_count']==1,name)
        require(d['engine']=='singbox' and d['core']==p.CORE and d['tcp']=='bbr' and
                d['root']=='fq_codel' and d['base_bytes']==BASE and d['delay_us']==56300,name)
        require(len(set(d['images']))==len(d['images'])==2 and
                all(re.fullmatch('[0-9a-f]{64}',v) for v in d['images']),name)
        images.add(tuple(d['images']))
        scan=dict(d,cpu=re.sub(r' @ [0-9.]+GHz$', '',d['cpu']))
        require(not re.search(r'private.key|uuid|password|secret|token|bearer|://|@',json.dumps(scan,allow_nan=False),re.I),
                'unexpected data in metrics')
    require(len(images)==1,'inconsistent binaries within a run')
    return dict(sorted(docs.items()))


def budgets(r):
    listener=2*(MIB if r['arm'] in ('listener','both') else BASE)
    forward=MIB if r['arm'] in ('forward','both') else BASE
    require((r['listener_rb'],r['forward_rb'],r['size'])==(listener,forward,forward),'socket budgets')


def calibration(lines,docs):
    reference=[]
    p.calibration(reference,p.load(BASELINE,'calibration'),None)
    lines+=['## Historical Phase 4 calibration']+reference[1:]
    rows=docs['pilot-1-0']['rows']
    require([r['arm'] for r in rows]==ARMS,'pilot coverage')
    for r in rows:
        budgets(r)
        require(r['seconds']==2 and r['n']==1 and sum(r['counts'])>0 and all(r['echo']),'pilot traffic')
    lines+=['## Calibration','',
            'Kernel readback on each arm. All 925 measured windows repeat the receive checks. The pilot stays outside those totals.']
    table(lines,'Arm|Listener bytes|Forward bytes|Delivered|Offered',
          [[r['arm'],r['listener_rb'],r['forward_rb'],sum(r['counts']),r['offered']] for r in rows])


def size_comparison(lines,sheet,out):
    """Keep the Phase 4 ceiling/default sweep visible alongside the scoped arms."""
    groups=defaultdict(list)
    def add(row,label):
        groups[tuple(row[k] for k in ('path','accounts','load','mbps','group_ms'))+
               (label,row['listener_rb'],row['forward_rb'])].append(row)
    with tempfile.TemporaryDirectory() as tmp:
        # Validate the entire reference matrices, including their rotated order.
        for name,validate in [('udp',p.udp),('cross',p.cross)]:
            refs=p.load(BASELINE,name)
            validate([],refs,Path(tmp))
            for case,doc in refs.items():
                for raw in doc['rows']:
                    add(p.udp_row(raw,case.split('-')[0],raw['n'],int(case[-1])),'phase4')
    for row in sheet:
        add(row,row['arm'])
    require(len(groups)==370,'control sweep')
    result=[]
    for key,g in sorted(groups.items()):
        require(sorted(r['repeat'] for r in g)==list(range(5)),'arm repetitions')
        def middle(field):
            return med([r[field] for r in g if r[field] is not None])
        sent=sum(r['offered'] for r in g)
        received=sum(r['received'] for r in g)
        result.append(dict(zip(('path','accounts','load','mbps','group_ms','arm','listener_rb','forward_rb'),key),
                    offered=sent,received=received,miss_pct=100*(sent-received)/sent,
                    p95_ms=middle('p95_ms'),variation_p95_ms=middle('variation_p95_ms'),
                    echo_p95_ms=middle('echo_p95_ms'),cpu=middle('cpu'),peak_mib=max(r['memory'] for r in g)))
    savecsv(out,'udp-budgets',result)
    lines+=['[All Phase 4 socket sizes alongside the scoped arms](udp-budgets.csv). This index includes every prior 208 KiB to 8 MiB load and crossed ceiling/default control. Rows for Phase 4 come from its archives. Only the five Phase 5 arms were measured again.','']


def udp(lines,docs,out):
    sheet=[]
    for name,d in docs.items():
        role,n,rep=name.split('-')
        n,rep=int(n),int(rep)
        loads=CROSS if role=='cross' else [(s,*v) for s,v in p.LOADS.items()]
        order=ARMS[rep:]+ARMS[:rep]
        require([((r['load'],r['rate'],r['batch']),r['arm']) for r in d['rows']]==
                list(itertools.product(loads[::(-1 if rep%2 else 1)],order)),name)
        for r in d['rows']:
            budgets(r)
            stats=r['observer']
            for label,count,key in [('listener',1,'vpn'),('forward',n,'forward')]:
                x=stats[label]
                require(x['matched']==x['open']==count and x['drops']==r['drops'][key] and
                        x['rb_min']==x['rb_max']==r[label+'_rb'],name+' socket attribution')
            # Independent listener and forward sizes correspond to the old
            # crossed budget check, including the load and frame accounting.
            row=p.udp_row(dict(r,cap=r['listener_rb']//2),'cross',n,rep)
            row.update(path=role,arm=r['arm'],untracked=stats['untracked'],closed=stats['closed'],
                       resets=stats['resets'],pairs=r['jitter_ms']['n'],fd=r['fd'])
            sheet.append(row)
    savecsv(out,'udp',sheet)
    history=[]
    for key in ['udp','cross']:
        for name,d in p.load(BASELINE,key).items():
            side=name.split('-')[0]
            for r in d['rows']:
                if r['size']==BASE and r.get('cap',BASE)==BASE:
                    history.append(dict(arm='phase4',**p.udp_row(r,side,r['n'],int(name[-1]))))
    require(len(sheet)==925 and len(history)==185,'UDP coverage')
    groups=defaultdict(dict)
    for row in sheet+history:
        ident=tuple(row[k] for k in ('path','accounts','load','mbps','group_ms'))
        pair=groups[ident].setdefault(row['arm'],{})
        require(row['repeat'] not in pair,'duplicate trial')
        pair[row['repeat']]=row
    require(len(groups)==37,'load count')
    summary=[]
    lines+=['## Hysteria 2','',
            'Each row pools five 6 s offers. The same runner rotates the order of the five current arms. Historical Phase 4 controls ran separately. The fixed aggregate rate is shared equally by the listed accounts. Front means upstream into the shared encrypted listener. Forward and cross mean downstream into separate forwarding sockets. Cross repeats the field-rate sensitivity test.',
            '', 'Stock is the original binary. Rebuilt uses the staging build with its profile unset. Forward and listener change only their named socket sizes. Both enables both changes. [Window data](udp.csv) · [Grouped metrics](udp-summary.csv).']
    for ident,g in sorted(groups.items()):
        require(set(g)==set(['phase4']+ARMS) and all(set(v)==set(range(5)) for v in g.values()),'pairing')
        for arm in ['phase4']+ARMS:
            rows=list(g[arm].values())
            def total(k):
                return sum(r[k] for r in rows)
            def middle(k):
                return med([r[k] for r in rows if r[k] is not None])
            diff=[g[arm][i]['received']-g['stock'][i]['received'] for i in range(5)]
            summary.append(dict(zip(('path','accounts','load','mbps','group_ms'),ident),
                         arm=arm,offered=total('offered'),missing=total('offered')-total('received'),
                         miss=100*(1-total('received')/total('offered')),delay=middle('p95_ms'),
                         variation=middle('variation_p95_ms'),echo=middle('echo_p95_ms'),echo_n=total('echo_ok'),
                         worst=min(r['min_user_pct'] for r in rows),listener=total('listener_drop'),
                         forward=total('forward_drop'),relay=total('relay_drop'),reader=total('reader_drop'),
                         queue=total('queue_drop'),cpu=middle('cpu'),memory=max(r['memory'] for r in rows),
                         wins=sum(x>0 for x in diff) if arm!='phase4' else None,
                         losses=sum(x<0 for x in diff) if arm!='phase4' else None))
    savecsv(out,'udp-summary',summary)
    size_comparison(lines,sheet,out)
    for field,title in [('miss','Missing frames (%)'),('delay','One-way delay p95 (ms)'),
                        ('variation','Adjacent delay variation p95 (ms)'),('echo','Interactive echo p95 (ms)'),
                        ('worst','Lowest per-user delivery (%)')]:
        lines+=['### '+title,'',
                'Percentiles use the median across five per-window p95s. Delay includes delivered frames only. Variation requires adjacent delivered frames. Worst delivery is the minimum across users and repeats.']
        table(lines,'Path|Users|Mbps|Group ms|P4|Stock|Rebuilt|Forward|Listener|Both',
              [[side,n,rate,batch]+[fmt(x[field],3) for x in summary if
                (x['path'],x['accounts'],x['load'],x['mbps'],x['group_ms'])==(side,n,load,rate,batch)]
               for side,n,load,rate,batch in sorted(groups)])
    lines+=['### Resource and drop accounting','',
            'Window-mean CPU is a percent of one core. Peak memory is the highest sampled server cgroup charge in MiB. Counters include packets other than unique application frames.']
    totals=[]
    for arm in ['phase4']+ARMS:
        g=[r for r in summary if r['arm']==arm]
        source=history if arm=='phase4' else [r for r in sheet if r['arm']==arm]
        totals.append([arm]+[sum(r[k] for r in g) for k in ['listener','forward','relay','reader','queue','echo_n']]+
                      [fmt(max(r['cpu'] for r in source)),fmt(max(r['memory'] for r in g))])
    table(lines,'Arm|Listener|Forward|Relay|Reader|Queue|Echo /1110|Max CPU %|Peak MiB',totals)


def csv_rows(root,key):
    with (root/(key+'.csv')).open(encoding='utf8') as f:
        return list(csv.DictReader(f))


def systems(lines,docs,out):
    tcp={k:d for k,d in docs.items() if k.startswith('tcp-')}
    for d in tcp.values():
        for r in d['rows']:
            o=r['observer']
            require(all(o[k]==r['counters'][k] for k in ['out','retrans']) and
                    o['untracked']==o['resets']==0,'observer parity')
    p.tcp(lines,tcp,out)
    comparisons=[]
    with tempfile.TemporaryDirectory() as tmp:
        p.tcp([],p.load(BASELINE,'tcp'),Path(tmp))
        for root,label in [(Path(tmp),'phase4'),(out,'phase5')]:
            trials=csv_rows(root,'tcp')
            for rate,loss,stale in itertools.product([1.05,12.76,56.5],[0,.55,1.1,3],[False,True]):
                g=[r for r in trials if float(r['rate'])==rate and float(r['loss'])==loss and r['stale']==str(stale)]
                require(len(g)==4,'TCP coverage')
                def middle(k):
                    return med([float(r[k]) for r in g if r[k]])
                comparisons.append(dict(phase=label,rate=rate,loss=loss,stale=stale,
                    retrans=100*sum(int(r['retrans']) for r in g)/sum(int(r['out']) for r in g),
                    mbps=middle('mbps'),all50=middle('all50'),active50=middle('active50'),
                    echo50=middle('echo50'),echo95=middle('echo95'),cpu=middle('cpu')))
    savecsv(out,'tcp-comparison',comparisons)
    lines+=['[All TCP workloads alongside Phase 4](tcp-comparison.csv). The passive observer reads the same snapshots as the control. Changing the estimator has no effect on the network path.','']
    decisions=[]
    with tempfile.TemporaryDirectory() as tmp:
        for arm in ['phase4','stock','forward']:
            if arm=='phase4':
                items=p.load(BASELINE,'health')
            else:
                items={}
                for k,d in docs.items():
                    if k.startswith('health-'):
                        rows=[r for r in d['rows'] if r['server']==arm]
                        for r in rows:
                            ticks=[dict(apps=s['apps'],monitors=s['monitors']) for s in r['history']]
                            require(assess(ticks)==r['advisory']==r['new'],'different advisory')
                        items[k]=dict(d,rows=rows)
            p.health([],items,Path(tmp))
            decisions.extend(dict(server=arm,**r) for r in csv_rows(Path(tmp),'health'))
    require(len(decisions)==192,'health coverage')
    savecsv(out,'health',decisions)
    lines+=['## Service health','',
            'Two protocols × four runs per fault per build. Compare monitor-only with the advisory on the same three most recent ticks of four. Two users provide authenticated results if available. Another user is held out of both decisions. The observer does not initiate probes, change routes or restart services. [Health results](health.csv).']
    health=[]
    for fault in ['ok','silent','blind','no_app','one_user','all_users','link','stopped']:
        for arm in ['phase4','stock','forward']:
            g=[r for r in decisions if r['fault']==fault and r['server']==arm]
            def outcomes(k):
                return ', '.join(f'{s} ({n})' for s,n in sorted(Counter(r[k] for r in g).items()))
            health.append([fault,arm,outcomes('monitor_only'),outcomes('combined'),
                           sum(int(r['held_out']) for r in g),sum(int(r['monitors']) for r in g)])
    table(lines,'Fault|Server|Monitor only|Advisory|Held-out /32|Monitor /96',health)
    recovery(lines,{k:d for k,d in docs.items() if k.startswith('outage-')},out)


def recovery(lines,docs,out):
    rows=[]
    arms=[('stock','retain'),('stock','cold'),('stock','smart'),('forward','smart')]
    for name,d in docs.items():
        _,count,rep=name.split('-')
        n,rep=int(count),int(rep)
        require([((r['server'],r['arm']),r['down']) for r in d['rows']]==
                list(itertools.product(arms[rep:]+arms[:rep],[5,15,60,0])),name)
        for r in d['rows']:
            keep=r['arm']=='retain' or r['arm']=='smart' and r['running']
            require(r['n']==n==r['blocked']==len(r['results']) and r['rep']==rep and
                    r['protocols']==[(i+rep)%2 for i in range(n)] and
                    len(r['prior'])==len(r['retained'])==(n if keep else 0),name)
            if r['down']:
                require(0<=r['blackout_ms']-1000*r['down']<1000,'blackout')
            else:
                require(not r['running'],'dead core negative control')
            require(r['fallback']==any(v['ok_ms'] is None for v in r['retained']),'fallback')
            require(keep==(r['trial_ms'] is not None),'trial timer')
            if keep and not r['fallback']:
                require(r['results']==r['retained'],'fresh results')
            for i,k in enumerate(r['protocols']):
                rows.append(dict(server=r['server'],rep=rep,n=n,seconds=r['down'],user=i,protocol=PROTO[k],
                      arm=r['arm'],running=r['running'],old_ms=r['prior'][i] if keep else None,
                      trial_ms=r['trial_ms'],retained_ms=r['retained'][i]['ok_ms'] if keep else None,
                      fallback=r['fallback'],ok_ms=r['results'][i]['ok_ms']))
    require(len(rows)==1408,'recovery coverage')
    savecsv(out,'recovery',rows)
    history=[]
    with tempfile.TemporaryDirectory() as tmp:
        p.recovery([],p.load(BASELINE,'recovery'),Path(tmp))
        for r in csv_rows(Path(tmp),'recovery'):
            history.append(dict(server='phase4',arm=r['arm'],seconds=int(r['seconds']),
                                protocol=r['protocol'],n=int(r['n']),ok_ms=float(r['ok_ms']) if r['ok_ms'] else None))
    lines+=['## First authenticated response after restoration','',
            'The two process controls repeat Phase 4. Retain opens a new stream and falls back to a restart on group failure after a three-second trial. Cold restarts immediately. Smart checks process handles first and skips the trial if any process exited. The stock/forward comparison holds that decision constant. The benchmark uses Linux processes, a known restoration instant and no app backoff. These numbers exclude device timers, link detection and OS capture. [All observations](recovery.csv) · [Per protocol and group size](recovery-summary.csv).']
    summary=[]
    tab=[]
    for server,arm in [('phase4','retain'),('phase4','cold')]+arms:
        for duration in [5,15,60,0,'all live']:
            g=[r for r in history+rows if r['arm']==arm and r['server']==server and
               (r['seconds']==duration or duration=='all live' and r['seconds']>0)]
            require(len(g)==(264 if duration=='all live' else 88),'recovery pairing')
            vals=[r['ok_ms'] for r in g if r['ok_ms'] is not None]
            label=duration or 'dead'
            tab.append([server,arm,label,f'{len(vals)}/{len(g)}',fmt(med(vals)),fmt(q(vals))])
            for n,proto in itertools.product([2,20],PROTO):
                group=[r for r in g if r['n']==n and r['protocol']==proto]
                times=[r['ok_ms'] for r in group if r['ok_ms'] is not None]
                summary.append(dict(server=server,arm=arm,down=label,users=n,protocol=proto,
                                    trials=len(group),success=len(times),p50=med(times),p95=q(times)))
    table(lines,'Server|Policy|Outage s|Success|Median ms|p95 ms',tab)
    savecsv(out,'recovery-summary',summary)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    require(args.root.resolve()!=args.out.resolve(),'choose another output directory')
    args.out.mkdir(parents=True,exist_ok=True)
    lines=['# Phase 5 · reproducible measurements','',
           '[Decision](README.md) · [Phase 4 measurement controls](../phase4-103/MEASUREMENTS.md)','',
           'Each Ubuntu job confines the two server processes to one logical CPU and 1 GiB combined. The clients and OS are outside that cap. BBR, FQ-CoDel and 56.3 ms per direction reproduce the Phase 4 fixture. All users and endpoints are disposable. The measurements contain no production traffic.']
    table(lines,'Scope|GitHub Actions|Revision',
          [[k,f'[{run}]({REPO}/actions/runs/{run})',f'[{sha}]({REPO}/commit/{sha})'] for k,(run,sha,_) in JOBS.items()])
    lines+=['## Offline replay','',
            'Run from the repository root with Python 3.12 or later. The second argument must be a separate directory. Compare the CSV files and decoded JSON when compression libraries differ.','',
            '    python tests/phase5_report.py docs/benchmarks/phase5-103 .cache/phase5-replay','']
    calibration_images=None
    for key in ['pilot','grid','systems']:
        docs=load(args.root,key)
        images=next(iter(docs.values()))['images']
        if key=='pilot':
            calibration_images=images
            lines.extend(['Measured Hysteria executable SHA-256 values, identical across all three server runs.','',
                          '- Stock '+chr(96)+images[0]+chr(96),'- Rebuilt '+chr(96)+images[1]+chr(96),''])
        require(images==calibration_images,'Hysteria executables differ between runs')
        packed=args.root/(key+'.json.gz')
        if packed.is_file():
            data=packed.read_bytes()
            (args.out/packed.name).write_bytes(data)
            lines.append(f'- [{packed.name}]({packed.name}) · SHA-256 '+chr(96)+hashlib.sha256(data).hexdigest()+chr(96))
        else:
            lines.append(archive(args.out,key,docs))
    for key,fn in [('pilot',calibration),('grid',udp),('systems',systems)]:
        docs=load(args.out,key)
        lines.append('')
        if key=='pilot':
            fn(lines,docs)
        else:
            fn(lines,docs,args.out)
    (args.out/'MEASUREMENTS.md').write_text('\n'.join(lines).strip()+'\n',encoding='utf8',newline='\n')


if __name__=='__main__':
    main()
