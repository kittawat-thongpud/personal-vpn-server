"""Offline phase 4 validation and reproducible aggregation of CI measurements."""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import itertools
import json
from pathlib import Path
import re

from phase1_report import archive,fmt,med,q,require,table,REPO

BASE=212992
SIZES=[BASE,1<<20,2<<20,4<<20,8<<20]
NAMES=['208 KiB','1 MiB','2 MiB','4 MiB','8 MiB']
PROTO=['REALITY','Hysteria 2']
LOADS=dict(light=(4.85,0),short=(4.85,250),peak=(56.5,0),batch=(56.5,40),surge=(56.5,140))
CORE='c005f35300ce76427dc285481ec5695f5b179cd2'
RUNS={
    'calibration':(51926900898,'d5347558759da0080aa687d4a52ec352b448a3f3',['lab-check']),
    'udp':(51927340235,'c7f5f8756fd195cb7df45ade05a3039c29c02268',
           [f'{tag}-{n}-{r}' for tag,n,r in itertools.product(('front','forward'),[1,5,20],range(5))]),
    'cross':(51928283579,'b45ff7a54a31ccb66fd6a921c7ca943abbffe338',[f'cross-{i}' for i in range(5)]),
    'tcp':(51927504320,'4869840cd7a307890d07b95c499844d6602cf609',
           [f'tcp-{i}-{r}' for i,r in itertools.product(range(3),range(4))]),
    'health':(51927253389,'962ce29d58b56a2b9e17c42f00ed4a49202237ae',
              [f'health-{i}-{r}' for i,r in itertools.product(range(2),range(4))]),
    'recovery':(51926965532,'be214cca86b1f2db843edd911867c4e1f2f6eaa1',[f'fresh-{i}' for i in range(4)]),
}


def load(root,key):
    run,sha,names=RUNS[key]
    packed=root/(key+'.json.gz')
    if packed.exists():
        docs=json.loads(gzip.decompress(packed.read_bytes()))
    else:
        files=sorted((root/str(run)).rglob('*.json'))
        docs={f.stem:json.loads(f.read_bytes()) for f in files}
        require(len(files)==len(docs),'duplicate artifact')
    require(set(docs)==set(names),f'{key}: expected {len(names)}, got {len(docs)}')
    for name,d in docs.items():
        require(d['mode']==name and d['sha']==sha and d['cap_mib']==1024 and d['cpu_count']==1,name)
        require(d['core']==CORE and d['tcp']=='bbr' and d['root']=='fq_codel' and
                d['base_bytes']==BASE and d['delay_us']==56300,name)
        scan=dict(d,cpu=re.sub(r' @ [0-9.]+GHz$', '',d['cpu']))
        require(not re.search(r'private.key|uuid|password|secret|token|bearer|://|@',json.dumps(scan,allow_nan=False),re.I),
                'unexpected data in metrics')
    return docs


def savecsv(out,name,sheet):
    with (out/(name+'.csv')).open('w',encoding='utf8',newline='') as fp:
        w=csv.DictWriter(fp,list(sheet[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(sheet)


def calibration(lines,docs,out):
    rows=docs['lab-check']['rows']
    require([r['size'] for r in rows]==SIZES,'controls')
    tab=[]
    for r in rows:
        v=r['listener']
        require(v['rb']==2*r['size'] and v['tb']==2*BASE and min(r['ms'])>=100,'receive control')
        require(all(q[0]>0 for q in r['queues'].values()),'no traffic')
        tab.append([r['size'],v['rb'],v['tb']]+r['ms'])
    lines+=['## Calibration','',
            'Listener sizes are kernel-reported bytes. The last two columns include opening a new authenticated application stream. The calibration used native clients. The primary tests use the pinned Linux sing-box transport.']
    table(lines,'Receive ceiling|Listener rb|Listener tb|REALITY ms|Hysteria ms',tab)


def udp_row(r,side,n,rep):
    up=side=='front'
    size=r['size']
    count=r['offered']
    got=sum(r['counts'])
    drop=r['drops']
    require(r['n']==len(r['counts'])==n and size in SIZES and r['seconds']==6,'UDP dimensions')
    if side!='cross':
        require((r['rate'],r['batch'])==LOADS[r['load']],'UDP load')
    require(count==round(r['rate']*6*1e6/8000),'UDP frames')
    cap=r['cap'] if side=='cross' else size if up else BASE
    require(r['listener_rb']==2*cap and r['forward_rb']==(BASE if up else size),'actual rb')
    require(all(0<=v<=len(range(i,count,n)) for i,v in enumerate(r['counts'])) and
            got==r['wire_ms']['n'] and 0<=r['jitter_ms']['n']<=got and len(r['echo'])==6,'delivered frames')
    require(min(v[0] for v in r['queues'].values())>0 and min(drop.values())>=0,'counter check')
    ok=[x for x in r['echo'] if x is not None]
    return dict(path=side,accounts=n,repeat=rep,load=r['load'],mbps=r['rate'],group_ms=r['batch'],
                requested=size,listener_rb=r['listener_rb'],forward_rb=r['forward_rb'],offered=count,
                received=got,miss_pct=100*(count-got)/count,
                min_user_pct=100*min(v/len(range(i,count,n)) for i,v in enumerate(r['counts'])),
                p95_ms=r['wire_ms'].get('p95'),variation_p95_ms=r['jitter_ms'].get('p95'),copies=r['duplicates'],
                listener_drop=drop['vpn'],forward_drop=drop['forward'],relay_drop=drop['relay'],
                reader_drop=drop['readers'],queue_drop=sum(v[1] for v in r['queues'].values()),
                echo_ok=len(ok),echo_p95_ms=q(ok),cpu=r['server_cpu'],memory=r['mem_max'])


def udp(lines,docs,out):
    sheet=[]
    for name,d in docs.items():
        side,n,rep=name.split('-')
        n,rep=int(n),int(rep)
        order=SIZES[rep:]+SIZES[:rep]
        loads=list(LOADS)[::(-1 if rep%2 else 1)]
        require(d['engine']=='singbox' and [(r['load'],r['size']) for r in d['rows']]==
                list(itertools.product(loads,order)),name)
        for row in d['rows']:
            sheet.append(udp_row(row,side,n,rep))
    savecsv(out,'udp',sheet)
    lines+=['## Hysteria UDP','',
            'Five job-level repeats for each path and account count. Each job tests every receive budget for every load. The order rotates so each size occupies each position once. Each cell uses a new encrypted transport, new port range, isolated target and fresh delay queues. Each user gets a separate client. All users share the Hysteria listener.',
            '', 'Front sends paced frames through SOCKS to the test destination. A netem slot on the encrypted upstream groups deliveries at the service. The receive ceiling changes at service start and returns to baseline before the client starts. Forward injects grouped responses from the destination into the server’s UDP forwarding sockets. The default and ceiling change only while opening the flows. The encrypted listener is already running at baseline. A default is a system knob on the disposable runner. Other sockets created during that interval can also inherit it. The test establishes which effective sizes matter. Per-socket configuration in production remains untested.',
            '', 'Each user frame is 1,000 bytes. The test validates sender, destination, flow, token and sequence. The receiver allows a one-second drain after the six-second offer. Delay uses a monotonic clock shared by the two ends. Variation is absolute delay change between adjacent frames of the same account. Both exclude missing frames. Counters refer to different layers and cannot be added to infer application loss. The load is aggregate payload in one direction. The historical interface rates informed the test envelope. The arrival group lengths are stress assumptions.',
            '', 'The tables pool the delivery and drop counts over five repeats. Latency, variation, worst-user share, CPU and memory are medians across windows. Memory is the peak cgroup charge sampled every 50 ms in each window, including cache. CPU includes the one-second drain. Win counts compare lower frame loss against the baseline on the same runner. See [all 750 windows](udp.csv).']
    table(lines,'Load|Aggregate Mbps|Grouping ms',[[name,*v] for name,v in LOADS.items()])
    lines+=['Zero grouping means smooth pacing. Worst % is the percentage received by the least successful account in a trial. Echo counts successful authenticated stream checks sharing the UDP transport. The listener, forwarding, client relay and test reader columns give socket drops. The qdisc column gives queue drops.','']
    for side,n in itertools.product(['front','forward'],[1,5,20]):
        tab=[]
        for label in LOADS:
            cells=[r for r in sheet if (r['path'],r['accounts'],r['load'])==(side,n,label)]
            orig={r['repeat']:r for r in cells if r['requested']==BASE}
            for k,size in enumerate(SIZES):
                g=[r for r in cells if r['requested']==size]
                require(sorted(r['repeat'] for r in g)==list(range(5)),'paired UDP')
                def total(field):
                    return sum(r[field] for r in g)
                def mid(field):
                    return fmt(med([r[field] for r in g if r[field] is not None]))
                better=sum(r['received']>orig[r['repeat']]['received'] for r in g)
                worse=sum(r['received']<orig[r['repeat']]['received'] for r in g)
                tab.append([label,NAMES[k],total('offered'),total('received'),
                            fmt(100*(1-total('received')/total('offered')),3),
                            f'{better}/{worse}' if k else '—',mid('min_user_pct'),mid('p95_ms'),mid('variation_p95_ms'),
                            total('listener_drop'),total('forward_drop'),total('relay_drop'),total('reader_drop'),
                            total('queue_drop'),total('echo_ok'),mid('cpu'),mid('memory')])
        lines+=['### '+side.title()+' · '+str(n)+' account(s)']
        table(lines,'Load|Budget|Sent|Got|Miss %|Win/loss|Worst %|p95 ms|Δ p95 ms|Listener|Forward|Relay|Reader|qdisc|Echo /30|CPU %|MiB',tab)

def cross(lines,docs,out):
    arms=[(BASE,BASE),(1<<20,BASE),(1<<20,1<<20),(4<<20,BASE),(4<<20,4<<20)]
    labels=['Baseline','1 MiB ceiling','1 MiB both','4 MiB ceiling','4 MiB both']
    loads=[('smooth' if ms==0 else 'burst',rate,ms)
           for rate in (2.47,3.54,4.85) for ms in (0,250)]+[('batch',56.5,40)]
    sheet=[]
    for name,d in docs.items():
        rep=int(name[-1])
        order=arms[rep:]+arms[:rep]
        require(d['engine']=='singbox' and
                [((r['load'],r['rate'],r['batch']),(r['cap'],r['size'])) for r in d['rows']]==
                list(itertools.product(loads[::(-1 if rep%2 else 1)],order)),name)
        for r in d['rows']:
            sheet.append(dict(arm=labels[arms.index((r['cap'],r['size']))],ceiling=r['cap'],
                              **udp_row(r,'cross',1,rep)))
    savecsv(out,'cross',sheet)
    lines+=['## Ceiling and default control','',
            'Follow-up on one downstream flow. Each job rotates all five arms. All use a newly started Hysteria service. The ceiling arm increases the maximum while the default stays at 208 KiB. The combined arm sets the maximum and default together. The test restores the baseline for the client. Every window checks the actual listener and forwarding socket sizes at both ends of measurement.',
            '', 'The three low rates come from five-second Hysteria transmit averages during three field receive-error intervals. Smoothing and grouping into 250 ms batches are artificial alternatives for the same payload rate. The final row group tests a historical high host rate at 40 ms batching. Drops are kernel packet counts. Sent and received are verified payload counts. p95 and CPU are medians over five trials. [All 175 windows](cross.csv).']
    tab=[]
    for label,rate,ms in loads:
        for arm in labels:
            g=[r for r in sheet if (r['load'],r['mbps'],r['arm'])==(label,rate,arm)]
            require(len(g)==5,'five repeats')
            def total(k):
                return sum(r[k] for r in g)
            def middle(k):
                return fmt(med([r[k] for r in g if r[k] is not None]))
            tab.append([rate,ms,arm,g[0]['listener_rb'],g[0]['forward_rb'],total('offered'),total('received'),
                        fmt(100*(1-total('received')/total('offered')),3),
                        total('listener_drop'),total('forward_drop'),sum(r['forward_drop']>0 for r in g),
                        middle('p95_ms'),middle('variation_p95_ms'),middle('cpu')])
    table(lines,'Mbps|Group ms|Arm|Listener rb|Forward rb|Sent|Got|Miss %|Listener|Forward|Runs with forward drops /5|p95 ms|Δ p95 ms|CPU %',tab)


def recovery(lines,docs,out):
    sheet=[]
    dims=list(itertools.product([2,20],[0,5,15,60],['retain','cold']))
    for name,d in docs.items():
        rep=int(name[-1])
        require(Counter((r['n'],r['down'],r['arm']) for r in d['rows'])==Counter(dims),'recovery coverage')
        for r in d['rows']:
            n=r['n']
            require(r['rep']==rep and r['protocols']==[(i+rep)%2 for i in range(n)] and
                    len(r['results'])==n==r['blocked'] and
                    len(r['prior'])==len(r['retained'])==(n if r['arm']=='retain' else 0),name)
            if r['arm']=='retain':
                require(r['fallback']==any(x['ok_ms'] is None for x in r['retained']), 'fallback trigger')
                if not r['fallback']:
                    require(r['results']==r['retained'],'fresh success data')
            else:
                require(not r['fallback'] and r['trial_ms'] is None,'cold control')
            if r['down']:
                require(0<=r['blackout_ms']-r['down']*1000<1000,'controlled outage time')
            for i,k in enumerate(r['protocols']):
                sheet.append(dict(rep=rep,n=n,seconds=r['down'],user=i,protocol=PROTO[k],arm=r['arm'],
                       old_ms=r['prior'][i] if r['prior'] else None,trial_ms=r['trial_ms'],
                       retained_ms=r['retained'][i]['ok_ms'] if r['retained'] else None,
                       fallback=r['fallback'],ok_ms=r['results'][i]['ok_ms']))
    savecsv(out,'recovery',sheet)
    lines+=['## Recovery and failed process control','',
            'Mixed sessions with 2 or 20 clients. Outages discard traffic both ways. The clock starts at restoration. The failed-process control stops the test clients while leaving both servers running. In that case the clock starts after the negative check. Retain opens a new stream on the same process and falls back to cold restart if the group fails its three-second trial. Cold discards all existing streams immediately. Detection and app retry schedules are outside this comparison. See [every account](recovery.csv).']
    tab=[]
    for seconds in [None,5,15,60,0]:
        for arm in ['retain','cold']:
            for proto in [None]+PROTO:
                g=[r for r in sheet if (r['seconds']==seconds if seconds is not None else r['seconds']>0)
                    and r['arm']==arm and (not proto or proto==r['protocol'])]
                ok=[r['ok_ms'] for r in g if r['ok_ms'] is not None]
                tab.append(['All outages' if seconds is None else seconds or 'Dead process',arm,proto or 'Both',len(g),
                            len(ok),sum(r['fallback'] for r in g),sum(r['old_ms'] is not None for r in g) if arm=='retain' else '—',
                            fmt(med(ok)),fmt(q(ok)),fmt(max(ok,default=None))])
    table(lines,'Down s|Arm|Transport|Accounts|Final OK|On fallback|Previous stream OK|Median ms|p95 ms|Max ms',tab)


def health(lines,docs,out):
    faults=['ok','silent','blind','no_app','one_user','all_users','link','stopped']
    sheet=[]
    for name,d in docs.items():
        _,k,rep=name.split('-')
        require(Counter(r['fault'] for r in d['rows'])==Counter(faults),name)
        for r in d['rows']:
            h=r['history']
            require(r['k']==int(k) and len(h)==4 and all(len(s['apps'])==2 and
                    len(s['monitors'])==3 for s in h),name)
            require(all(all((v is None)==(r['fault'] in ('silent','no_app')) for v in t['apps']) for t in h),'silent user')
            recent=h[-3:]
            alive=any(any(s['monitors']) for s in recent)
            alarm='alarm' if all(s['peer'] for s in recent) else 'unknown'
            users=[v for s in recent for v in s['apps'] if v is not None]
            if not users:
                verdict='no_recent_payload' if alive else 'unknown'
            elif all(users):
                verdict='ok' if alive else 'observer_fault'
            else:
                verdict='partial' if any(users) else 'unavailable'
            require(r['old']==('ok' if alive else alarm) and r['new']==verdict,'health replay')
            sheet.append(dict(protocol=PROTO[int(k)],rep=int(rep),fault=r['fault'],monitor_only=r['old'],
                          combined=r['new'],held_out=sum(t['held_out'] for t in h),peer=sum(t['peer'] for t in h),
                          monitors=sum(sum(t['monitors']) for t in h),users=sum(v is True for t in h for v in t['apps'])))
    savecsv(out,'health',sheet)
    lines+=['## Monitor decisions','',
            'A and B evaluate the same four ticks with the last three used for decisions. A sees three monitor identities and the other service. B also sees recent verified traffic from two user accounts, simulated by the test fixture. An additional account stays hidden from both methods. No policy can trigger a real restart. These experimental rules run independently of the shipping app. [Decision records](health.csv).',
            '', 'Blind cuts all three monitor paths, no_app adds unavailable user evidence, silent has silent apps with working monitors. One_user cuts a single application. All_users also blocks the held-out client. Link cuts both services. Stopped suspends just the target process. Counts in each decision column are outcomes out of eight trials.']
    tab=[]
    for fault in faults:
        g=[r for r in sheet if r['fault']==fault]
        def describe(k):
            return ', '.join(f'{key} ({n})' for key,n in sorted(Counter(r[k] for r in g).items()))
        tab.append([fault,describe('monitor_only'),describe('combined')]+[sum(r[k] for r in g) for k in ('held_out','peer','monitors')])
    table(lines,'Scenario|A|B|Held-out OK /32|Peer OK /32|Observer OK /96',tab)


def tcp(lines,docs,out):
    sheet=[]
    for name,d in docs.items():
        _,idx,rep=name.split('-')
        expected=list(itertools.product([0,.55,1.1,3],[True,False]))
        require(Counter((r['loss'],r['stale']) for r in d['rows'])==Counter(expected),name)
        for r in d['rows']:
            require(r['rate']==[1.05,12.76,56.5][int(idx)] and r['duration']==12 and
                    len(r['samples'])==4 and len(r['completed'])==len(r['sent'])==4 and r['counters']['out']>0,name)
            snaps=r['samples']
            require(all(0<=a<=b for a,b in zip(r['completed'],r['sent'])) and
                    len(r['wire'])==3 and all(a>0 and b>=0 for a,b in r['wire']),'TCP exchange')
            require([s['at'] for s in snaps]==[6,8,10,11.8] and
                    all(v['all']['n']==v['idle']['n']+v['active']['n']<=20 for v in snaps),'TCP groups')
            def avg(group,key):
                return med([s[group][key] for s in snaps if key in s[group]])
            sheet.append(dict(rep=rep,rate=r['rate'],loss=r['loss'],stale=r['stale'],retained=r['retained'],
                      payload_sent=sum(r['sent']),got=sum(r['completed']),mbps=8e-6*sum(r['completed'])/12,
                      **{k:r['counters'][k] for k in ('retrans','out','sent','again')},
                      cpu=r['server_cpu'],echo_n=len(r['echo']),echo_ok=r['echo_ok'],
                      echo50=med(r['echo']),echo95=q(r['echo']),active_n=avg('active','n'),
                      all50=avg('all','p50'),active50=avg('active','p50'),idle50=avg('idle','p50'),
                      all95=avg('all','p95'),active95=avg('active','p95')))
    savecsv(out,'tcp',sheet)
    lines+=['## TCP retransmission and recent activity','',
            'Twenty authenticated REALITY connections. Four continuously exchange verified data, one carries timed interactive echoes, and fifteen stay open. Idle sessions first used 112.6 ms or 356 ms RTT. All connections then use the 112.6 ms path. A includes every established session. B includes only sockets with send or receive activity in five seconds. These estimates share the exact same socket observations. A separate echo measures application response time. Each estimator gives a smoothed TCP RTT.',
            '', 'Loss is an experimental probability per direction after setup. The simulated 1.1% loss is a sensitivity point and cannot be equated to the observed ratio of retransmissions to segments. Out and retrans refer to server-side sockets that survived the measurement. A session count covers four repeats. RTT columns show medians over time, then trials. Echo p95 shows the median per-trial p95. [Window data](tcp.csv).']
    tab=[]
    for rate,loss,stale in itertools.product([1.05,12.76,56.5],[0,.55,1.1,3],[False,True]):
        g=[r for r in sheet if (r['rate'],r['loss'],r['stale'])==(rate,loss,stale)]
        require(len(g)==4,'TCP pairing')
        def middle(k):
            return fmt(med([v[k] for v in g if v[k] is not None]),2)
        tab.append([rate,loss,356 if stale else 112.6,sum(r['retained'] for r in g),
                    fmt(100*sum(r['retrans'] for r in g)/sum(r['out'] for r in g)),
                    *[middle(k) for k in ['mbps','active_n','all50','active50','echo50','all95','active95','echo95']],
                    sum(r['echo_ok'] for r in g)])
    table(lines,'Offered Mbps|Loss %|Old RTT|Held /80|Retrans %|Good Mbps|Recent n|All p50|Recent p50|Echo p50|All p95|Recent p95|Echo p95|Echo runs /4',tab)

    lines+=['### Error against application echo','',
            'Absolute difference between the time-median TCP p50 and the independent median interactive echo for the same trial, in milliseconds. The estimates are computed on paired trials.']
    tab=[]
    for stale in [False,True]:
        group=[r for r in sheet if r['stale']==stale and all(r[k] is not None for k in ('all50','active50','echo50'))]
        errors=[[abs(r[k]-r['echo50']) for r in group] for k in ('all50','active50')]
        tab.append([356 if stale else 112.6,len(group),fmt(med(errors[0])),fmt(med(errors[1])),
                    sum(a>b for a,b in zip(*errors))])
    table(lines,'Old RTT|Trials|All median error|Recent median error|Recent closer',tab)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path,help='run-ID directories or archived measurements')
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    require(args.root.resolve()!=args.out.resolve(),'choose a separate output directory')
    jobs=dict(calibration=calibration,udp=udp,cross=cross,tcp=tcp,health=health,recovery=recovery)
    args.out.mkdir(parents=True,exist_ok=True)
    lines=['# Server A/B measurements · Phase 4','',
           '[Findings and scope](README.md) · [Earlier A/B](../phase2-103/README.md)','',
           'The test servers share one logical CPU and a 1 GiB cgroup on disposable GitHub-hosted Linux VMs. Traffic runs in a network namespace with only loopback and delay interfaces. The nominal encrypted path delay is 56.3 ms each way. The baseline uses BBR, FQ-CoDel and 212,992-byte UDP receive and send limits. Each run records the source revision and runner CPU. The cgroup includes server processes and excludes test clients. Kernel work can also occur outside the cgroup.',
           '', 'The statistics below include adverse outcomes. Successful CI jobs indicate successful collection. Quantiles use nearest rank. Medians use the midpoint for even counts. A dash means unavailable. See the CSVs for individual repetitions.','']
    archives=[]
    for key,job in jobs.items():
        docs=load(args.root,key)
        job(lines,docs,args.out)
        archives.append(archive(args.out,key,docs))
        print(key,len(docs),'jobs',sum(len(d['rows']) for d in docs.values()),'rows')
    lines+=['## CI evidence','']
    for suite,(run,sha,names) in RUNS.items():
        lines.append(f'- [{suite} · {len(names)} jobs]({REPO}/actions/runs/{run}) · [source {sha[:9]}]({REPO}/tree/{sha})')
    lines+=['','### Pilot exclusions','',
        f'- [Privileged run]({REPO}/actions/runs/51926625743) allowed QUIC to exceed the target ceiling. Its successful status did not validate the field baseline. [Dropping capabilities]({REPO}/actions/runs/51926785498) then exposed an executable access problem. The accepted calibration uses private executable copies and verifies kernel budgets.',
        f'- [First UDP pilot]({REPO}/actions/runs/51927091805) refused to allocate ports after adding the delay interfaces. [Second pilot]({REPO}/actions/runs/51927151526) isolated port ranges earlier and exposed client relay drops. The main experiment uses the pinned Linux sing-box transport and retains relay and reader counters. Both pilots are outside the measurements.',
        '', '### Offline replay','',
        'From the repository root, regenerate the tables, CSV files and archives with Python 3.12 or newer. The replay checks revisions, matrix dimensions, measured buffer sizes, load counts, outage controls and pairing.',
        '', '```bash','python tests/phase4_report.py docs/benchmarks/phase4-103 .cache/phase4-replay','```','',
        '### Metrics archives','',
        'Each compressed JSON object is keyed by the original artifact name. Hashes identify the files produced by this replay. Compression libraries can produce different byte streams for identical JSON.','']+archives
    for f in sorted(args.out.glob('*.csv')):
        lines.append(f'- [{f.name}]({f.name}) · SHA-256 `{hashlib.sha256(f.read_bytes()).hexdigest()}`')
    (args.out/'MEASUREMENTS.md').write_text('\n'.join(lines)+'\n',encoding='utf8',newline='\n')


if __name__=='__main__':
    main()
