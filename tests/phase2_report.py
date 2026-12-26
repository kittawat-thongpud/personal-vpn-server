"""Offline validation and matched comparisons of CI-only Phase 2 measurements."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
from itertools import product
import json
from pathlib import Path
import re
from statistics import median

import phase1_report as p
from phase1_report import require, q, fmt, table, stats, med

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'docs/benchmarks/phase1-103'
BASE_SHA = 'f67039ec458131247817eb1d30cdff9ae953ac19'
CORE = 'c005f35300ce76427dc285481ec5695f5b179cd2'
RUNS = {
    'receiver': (51917104528,'52af885bd2cb03177b272d2d1a6725370b0abb1d',4),
    'blind': (51912583043,'60da86ca01281d767c3ef3308b164d7f82d31933',8),
    'interaction': (51912458347,'aee0523b09671a1c56d6d0adb0c283d600fbbf79',4),
    'queues': (51912252945,'9dab18e5c133688f6750f33cf65d7a807288c4d0',12),
    'health': (51915545288,'a2eda6aabc1d2583dd99b351be9f01f45302bafa',8),
    'matrix': (51910981347,'88570bab5223ba768abbd72c8f8498494be8b40b',80),
    'quic': (51910981385,'88570bab5223ba768abbd72c8f8498494be8b40b',4),
    'recovery': (51911266315,'6feb236b8bcccef4bd7e9953fa35a8cff48c2f1a',12),
    'steady': (51911699829,'59616551afba6e7271d60c85c6e97e2d603fc6fa',2),
}
PROTOCOL = ['REALITY','Hysteria 2','Mixed']


def decode(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def baseline(name):
    path = BASE/(name+'.json.gz')
    require(hashlib.sha256(path.read_bytes()).hexdigest() in (BASE/'MEASUREMENTS.md').read_text(encoding='utf8'),
            'Phase 1 hash mismatch')
    data = decode(path)
    require(all(x['sha']==p.IDS[name][1] for x in data.values()), 'Phase 1 revision')
    return data


def load(root,suite):
    id,sha,count=RUNS[suite]
    if (root/(suite+'.json.gz')).exists():
        docs=decode(root/(suite+'.json.gz'))
    else:
        files=sorted((root/str(id)).rglob('*.json'))
        docs={f.stem:json.loads(f.read_bytes()) for f in files}
        require(len(files)==len(docs),'duplicate name')
    require(len(docs)==count,f'{suite}: expected {count} measurements, got {len(docs)}')
    for name,d in docs.items():
        require(d['sha']==sha and d['mode']==name and d['cpu_count']==1 and d['cap_mib']==1024,name)
        require(re.fullmatch('[a-z0-9-]+',name) and d['rows'],name)
        if suite not in ('matrix','quic'):
            require(d['core']==CORE,'transport revision')
        scan={**d,'cpu':re.sub(r' @ [0-9.]+GHz$', '', d['cpu'])}
        require(not re.search(r'private.key|uuid|password|secret|token|bearer|://|@',json.dumps(scan,allow_nan=False),re.I),
                'unexpected data in metrics')
    return docs


def verify_data(r,protocols,seconds):
    n=len(protocols)
    require(r['protocols']==protocols and r['n']==n and r['seconds']==seconds,'traffic model')
    require(all(len(r[k])==n for k in ('auth_ms','auth_status','downloads')),'account count')
    require(all((s=='ok')==(v is not None) for s,v in zip(r['auth_status'],r['auth_ms'])),'startup')
    sizes=[d[0] for d in r['downloads']]
    require(abs(sum(sizes)*8e-6/seconds-r['goodput_mbps'])<.0001,'byte count')
    if sum(sizes):
        require(abs(r['jain']-sum(sizes)**2/(n*sum(x*x for x in sizes)))<.00001,'fairness')
    v=r['video']
    require(v['rtt']['n']==v['received'] and 0<=v['abs_delta']['n']<=v['received']<=v['sent']<=seconds*25,'UDP')
    require(len(r['port_range'])==2 and r['port_range'][1]-r['port_range'][0]==799,'probe isolation')


def key(r):
    return (r['protocols'][0],r['n'],r['rtt'],r['loss'],r['jitter'],r['rate'])


def score(r):
    v=r['video']
    return dict(mbps=r['goodput_mbps'],slowest_mbps=round(min(d[0] for d in r['downloads'])*8e-6/r['seconds'],6),
                jain=r['jain'],tcp_p95=q(r['echo']['samples']),tcp_status=r['echo']['status'],
                udp_delta_p95=v['abs_delta'].get('p95'),udp_sent=v['sent'],udp_received=v['received'],
                cpu=r['server_cpu'],first_echo_p95=q([v for v in r['auth_ms'] if v is not None]),
                echo_ok=sum(m is not None for m in r['auth_ms']),
                download_ok=sum(d[0]>0 for d in r['downloads']))


def measured(group):
    a=stats(group)
    worst=median(min(d[0] for d in r['downloads'])*8e-6/r['seconds'] for r in group)
    return [len(group),fmt(a['speed']),fmt(worst),fmt(a['jain'],3),fmt(a['rtt_p95'],1),
            fmt(a['jitter'],1),fmt(a['frame_miss']),fmt(a['cpu'],2),a['echo_fail'],
            f"{a['connected']}/{a['total']}",f"{a['bulk']}/{a['total']}"]


TITLES='Trials|Total Mbps|Slowest Mbps|Jain|TCP p95 ms|UDP Δ p95 ms|Miss %|CPU %|TCP incomplete|Echo OK|With bytes'


def csv_save(out,name,rows):
    with (out/name).open('w',encoding='utf8',newline='') as fp:
        w=csv.DictWriter(fp,list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def matrix(lines,docs,out):
    old,_=p.validate_matrix(baseline('matrix'))
    prev={key(r):r for r in old}
    paired={}
    for name,d in docs.items():
        _,proto,rtt,loss,half=name.split('-')
        proto=int(proto)
        other='conservative' if proto else 'bbr'
        arms=['default',other][::-1 if int(half) else 1]
        expected=({'default':'standard','conservative':'conservative'} if proto else {'default':'cubic','bbr':'bbr'})
        require(d['arms']==arms and d['observed']==expected and len(d['rows'])==60,name)
        for i,r in enumerate(d['rows']):
            verify_data(r,[proto]*r['n'],10)
            require(r['rtt']==p.RTTS[int(rtt)] and r['loss']==p.LOSS[int(loss)] and
                    r['arm']==arms[i//30] and r['pair']==i%30 and r['port_range'][0]==15000+i*800 and
                    len(r['queues'])==2,name)
            k=key(r)
            if i<30:
                require(k in prev and k not in paired and key(d['rows'][i+30])==k,'missing or unmatched pair')
                a,b=sorted([r,d['rows'][i+30]],key=lambda t:t['arm']!='default')
                paired[k]=(prev[k],a,b,name,arms[0]=='default')
    require(len(paired)==len(prev)==2400,'full grid')
    sheet=[]
    for k,(old,a,b,job,first) in sorted(paired.items()):
        row=dict(protocol=PROTOCOL[k[0]],accounts=k[1],rtt=k[2],loss=k[3],jitter=k[4],rate=k[5],
                 shard=job,a_first=first,b_arm=b['arm'])
        for label,t in [('phase1',old),('a',a),('b',b)]:
            row.update({label+'_'+field:value for field,value in score(t).items()})
        sheet.append(row)
    csv_save(out,'matrix.csv',sheet)
    lines+=['## Server congestion control','',
        'The [paired CSV](matrix.csv) links each historical Phase 1 row to a new A and B on one runner. Each protocol crosses 1/2/5/10/20 users, 30/100/200/300 ms nominal RTT, 0/0.3/1/3/5% loss, 5/20/50 ms jitter and 10/50/100/500 Mbps. Each shard runs 30 shuffled conditions twice. The other half of each RTT/loss stratum reverses treatment order. Treat each 10-second trial as a screen. The two runs do not replay identical random packet drops.',
        '', 'REALITY uses Linux default CUBIC versus TCP BBR on the Xray inbound socket. The test inspects an established server socket after each switch. Hysteria 2 uses the server’s standard versus conservative BBR profile with client bandwidth hints ignored. The Hysteria tests verify the generated configuration and authenticated traffic, without runtime introspection of the QUIC controller. Each test uses standalone clients. Selective comparisons cannot establish performance in an app on a specific network.']
    overview=[]
    differences=[]
    for i,proto in enumerate(PROTOCOL[:2]):
        for label,match in [('All',lambda k:True),('No loss',lambda k:k[3]==0),
              ('High RTT/loss',lambda k:k[2]>=200 and k[3]>=3),('20 users',lambda k:k[1]==20)]:
            group=[v for k,v in paired.items() if k[0]==i and match(k)]
            for j,arm in enumerate(['Phase 1','A','B']):
                overview.append([proto,label,arm]+measured([v[j] for v in group]))
            ab=[(score(a),score(b)) for _,a,b,_,_ in group]
            for field in ['mbps','slowest_mbps','tcp_p95','udp_delta_p95','cpu']:
                delta=[b[field]-a[field] for a,b in ab if a[field] is not None and b[field] is not None]
                differences.append([proto,label,field,len(delta),fmt(q(delta,10)),fmt(med(delta)),fmt(q(delta,90)),
                                    sum(x>0 for x in delta),sum(x<0 for x in delta)])
    table(lines,'Transport|Subset|Arm|'+TITLES,overview)
    lines+=['High RTT/loss means at least 200 ms and at least 3% configured loss. Subsets overlap. The following differences compare matched windows, B minus A, excluding unavailable pairs only for the relevant metric. For TCP these are differences of per-window p95 values. A positive throughput delta is favorable, a positive latency or CPU delta is a cost. The spread describes variation across conditions.']
    table(lines,'Transport|Subset|Metric|Pairs|Δ p10|Δ median|Δ p90|Higher|Lower',differences)
    rows=[]
    for i,proto in enumerate(PROTOCOL[:2]):
        for order in [True,False]:
            pairs=[(a,b) for k,(_,a,b,_,first) in paired.items() if k[0]==i and first==order]
            rows.append([proto,'A then B' if order else 'B then A',len(pairs),
                        fmt(median(b['goodput_mbps']-a['goodput_mbps'] for a,b in pairs))])
    table(lines,'Transport|Block order|Pairs|Median Mbps Δ',rows)
    lines+=['### Initial connection and operating cost','',
            'Startup times include process launch and the first authenticated echo. Each failed echo or empty bulk transfer stays in the outcome counts. The two checks open different streams. Peak memory is the shared high-water mark for a whole shard, so its two arms cannot be separated. CPU p95 uses one sample per window.']
    costs=[]
    for i,proto in enumerate(PROTOCOL[:2]):
        for j,arm in enumerate(['Phase 1','A','B']):
            group=[v[j] for k,v in paired.items() if k[0]==i]
            a=stats(group)
            c=Counter((e is not None,d[0]>0) for r in group for e,d in zip(r['auth_ms'],r['downloads']))
            require(a['total']==sum(c.values())==9120,'account attempts')
            costs.append([proto,arm,c[True,True],c[True,False],c[False,True],c[False,False],
                          fmt(a['auth_p95'],1),fmt(a['idle'],1),fmt(a['rtt_p99'],1),
                          fmt(a['cpu_p95']),fmt(a['peak'])])
    table(lines,'Transport|Arm|Both OK|Echo only|Bytes only|Both missed|Startup p95 ms|Idle median ms|Loaded TCP p99 ms|CPU p95 %|Shard peak MiB',costs)
    lines+=['### Outcomes by configured loss','',
            'Each bucket includes all account counts, nominal RTTs, jitter settings and bandwidth caps. Miss % is the share of missing application frames across both directions of an echo, including late arrivals.']
    tab=[]
    for i,proto in enumerate(PROTOCOL[:2]):
        for loss in p.LOSS:
            for j,arm in enumerate(['Phase 1','A','B']):
                group=[v[j] for k,v in paired.items() if k[0]==i and k[3]==loss]
                require(len(group)==240,'loss stratum')
                tab.append([proto,loss,arm]+measured(group))
    table(lines,'Transport|Loss %|Arm|'+TITLES,tab)


def quic(lines,docs,out):
    arms=['default','conservative','reno','aggressive']
    rows=defaultdict(list)
    for name,d in docs.items():
        rep=int(name[-1])
        require(d['arms']==arms[rep:]+arms[:rep] and len(d['rows'])==16 and
                d['observed']=={k:('standard' if k=='default' else k) for k in arms},name)
        for r in d['rows']:
            verify_data(r,[1]*r['n'],30)
            require(r['rate']==50 and (r['rtt'],r['jitter'],r['loss']) in [(100,20,.3),(300,50,5)],name)
            rows[r['n'],r['rtt'],r['arm']].append(r)
    lines+=['## QUIC profiles at 50 Mbps','',
            'Each of four runners used a different starting arm in a rotation. At 100 ms the link used 20 ms jitter and 0.3% loss. At 300 ms it used 50 ms and 5% loss. Each cell contains four 30-second runs.']
    tab=[]
    for n,r,a in product([2,20],[100,300],arms):
        group=rows[n,r,a]
        require(len(group)==4,'QUIC controls')
        tab.append([n,r,a]+measured(group))
    table(lines,'Users|RTT|Profile|'+TITLES,tab)


def recovery(lines,docs,out):
    previous=baseline('path')
    times=[]
    sheet=[]
    for seconds in [5,15,60,0]:
        for tag in ('0','1','mix'):
            name=f'reset-{tag}-{seconds}'
            group=docs[name]['rows']
            arms=['retain','cold'] if seconds else ['simultaneous','spread']
            counts=[5,20] if seconds else ([2,5,10,20] if tag=='mix' else p.USERS)
            require(Counter((r['rep'],len(r['protocols']),r['arm']) for r in group)==
                    Counter(product(range(4),counts,arms)),name)
            for r in group:
                n=len(r['protocols'])
                expect=[(i+r['rep'])%2 if tag=='mix' else int(tag) for i in range(n)]
                require(r['protocols']==expect and len(r['fresh'])==n and r['blackout_s']==seconds and
                        r['controls_blocked']==(n if seconds else 0) and seconds<=r['actual_s']<seconds+1 and
                        len(r['existing_ms'])==(n if r['arm']=='retain' else 0),name)
                for i,x in enumerate(r['fresh']):
                    sheet.append(dict(suite=tag,outage=seconds,users=n,rep=r['rep'],arm=r['arm'],
                                      user=i,protocol=PROTOCOL[expect[i]],attempts=x['attempts'],fresh_ms=x['ok_ms'],
                                      previous_ms=r['existing_ms'][i] if r['existing_ms'] else None))
            oldname=f'outage-{tag}-{seconds}' if seconds else 'storm-'+tag
            for arm in ['Phase 1']+arms:
                items=previous[oldname]['rows'] if arm=='Phase 1' else [r for r in group if r['arm']==arm]
                for n in ([0] if seconds else counts):
                    chosen=[r for r in items if not n or len(r['protocols'])==n]
                    fresh=[x for r in chosen for x in r.get('fresh',r.get('clients'))]
                    old=[x for r in chosen for x in r.get('existing_ms',[])]
                    ok=[x['ok_ms'] for x in fresh if x['ok_ms'] is not None]
                    times.append([seconds,p.TAGS[tag],n or '5+20',arm,len(fresh),len(ok),
                                  sum(x['attempts']==1 and x['ok_ms'] is not None for x in fresh),
                                  fmt(med(ok)),fmt(q(ok)),fmt(max(ok,default=None)),
                                  f'{sum(x is not None for x in old)}/{len(old)}' if old else '—'])
    csv_save(out,'recovery.csv',sheet)
    lines+=['## Recovery and synchronized reconnects','',
        'Same pinned sing-box core on Linux as in Phase 1. [Per-client times](recovery.csv) include the first verified payload after path restoration. Outage scenarios block both transport directions for 5, 15 or 60 seconds. Every authentication probe during blackout must fail. The stable link has a nominal 100 ms RTT and 100 Mbps. A retains the running core and checks a fresh stream concurrently with the previous stream. B closes the client, restarts and checks a new stream. B necessarily discards old streams. We include process setup time and allow 30 seconds for recovery. These tests do not include platform handover detection or application retry schedules.',
        '', 'The zero-second rows are cold reconnects on a 100 ms link with 5 ms jitter and 0.3% loss. A launches together. B spreads starts across 250 ms. The common clock starts before creating configurations, so the intentional offset is counted. The Phase 1 storm clock started per client after the barrier. Compare A to B directly. Phase 1 outage trials had three repetitions instead of four.']
    table(lines,'Down s|Group|Accounts|Arm|Probes|OK|First try|Median ms|p95 ms|Max ms|Old OK',times)
    pooled=[]
    for arm,n in [('retain',900),('cold',900),('simultaneous',452),('spread',452)]:
        items=[r for r in sheet if r['arm']==arm]
        require(len(items)==n,'pooled clients')
        ok=[r['fresh_ms'] for r in items if r['fresh_ms'] is not None]
        pooled.append([arm,n,len(ok),sum(r['attempts']==1 and r['fresh_ms'] is not None for r in items),
                       fmt(med(ok)),fmt(q(ok)),fmt(max(ok,default=None))])
    table(lines,'Phase 2 arm|Probes|OK|First try|Median ms|p95 ms|Max ms',pooled)


def steady(lines,docs,out):
    lines+=['## Steady sessions and monitoring cost','',
        'Two independent runners each kept ten application clients connected for an hour. Twelve five-minute blocks alternate health checks in ABBA and BAAB order. Both arms keep four additional monitor processes available. B sends four authenticated echoes every ten seconds. Each application sends a 16 KiB payload every five seconds and starts a fresh stream every minute. Only server processes contribute to CPU and memory metrics. The application path uses Linux sing-box. Phase 1 used standalone clients.']
    rows=[]
    for rep in range(2):
        samples=docs[f'stable-{rep}']['rows']
        require(len(samples)==12 and samples[-1]['elapsed']>=3600,'duration')
        for j,r in enumerate(samples):
            active=bool((j%4 in [1,2]) ^ bool(rep))
            require(r['index']==j and r['enabled']==active and r['heartbeat']==120*int(active) and
                    r['payload']['n']+r['missed']==600 and r['fresh']['n']+r['new_missed']==50,'steady coverage')
        for active in (False,True):
            selected=[r for r in samples if r['enabled']==active]
            rows.append([rep,'on' if active else 'off',sum(r['payload']['n'] for r in selected),
                         sum(r['missed'] for r in selected),sum(r['fresh']['n'] for r in selected),
                         sum(r['new_missed'] for r in selected),sum(r['heartbeat'] for r in selected),
                         sum(r['failed'] for r in selected),fmt(median(r['server_cpu'] for r in selected),3),
                         fmt(median(r['mem_mib'] for r in selected)),fmt(med([r['payload']['p95'] for r in selected if r['payload']['n']]))])
        lines.append(f"- Runner {rep} measured {samples[-1]['elapsed']:.1f} s, {samples[-1]['reopens']} additional stream opens and peak memory {samples[-1]['peak_mib']:.2f} MiB.")
    table(lines,'Runner|Health|App echoes|Misses|Fresh|Misses|Checks|Failed|CPU %|MiB|Median block p95 ms',rows)


def health(lines,docs,out):
    faults=['hang','wan','brief','witness','global','crash']
    rows=defaultdict(list)
    for name,d in docs.items():
        _,target,rep=name.split('-')
        require(Counter((r['fault'],r['enabled']) for r in d['rows'])==
                Counter(product(faults,[False,True])),name)
        for r in d['rows']:
            k=int(target)
            require(r['target']==k and len(r['fresh'])==len(r['old'])==10 and
                    0<len(r['checks'])<=7 and all(len(t['ok'])==4 for t in r['checks']),name)
            if r['fault'] in ('global','wan','witness','hang','brief'):
                require(r['restored_ms']>=(900 if r['fault']=='brief' else 12000),name)
            if r['fault']=='witness':
                require(all(not any(t['ok'][k::2]) for t in r['checks']),'broken witness did not fail')
            if r['fault']=='global':
                require(all(not any(t['ok']) for t in r['checks']),'global failure missed')
            if r['fault'] in ('wan','global'):
                require(all(x['attempts']>1 for x in r['fresh']),'outage did not block first probes')
            if not r['enabled']:
                require(all(x['action']!='restart' for x in r['decisions']),'control changed')
            rows[k,r['fault'],r['enabled']].append(r)
    tab=[]
    for k,f,en in product([0,1],faults,[False,True]):
        group=rows[k,f,en]
        require(len(group)==4,'health repeats')
        decisions=[x for r in group for x in r['decisions']]
        acted=[x for x in decisions if x['action']=='restart']
        fresh=[x for r in group for x in r['fresh'][k::2] if x['ok_ms'] is not None]
        old=[x for r in group for x in r['old'][k::2] if x is not None]
        other=[x for r in group for x in r['fresh'][1-k::2] if x['ok_ms'] is not None]
        newcomer=[r['new_process']['ok_ms'] for r in group if r['new_process'] and r['new_process']['ok_ms'] is not None]
        tab.append([PROTOCOL[k],f,'act' if en else 'observe',len(acted),sum(r['changed'][k] for r in group),
                    sum(r['changed'][1-k] for r in group),sum(r['restarts'][k] for r in group),
                    fmt(med([x['done_ms'] for x in acted])),sum(x['ok_ms']<=30000 for x in fresh),len(fresh),fmt(med([x['ok_ms'] for x in fresh])),
                    fmt(q([x['ok_ms'] for x in fresh])),len(old),len(other),len(newcomer) if f in ('hang','crash') else '—',fmt(med(newcomer))])
    lines+=['## Liveness and recovery cost','',
            'The CI containers have the release restart policy and run with no physical network. Ten application clients use the pinned Linux core. Each service has two independent authenticated monitor clients and a third confirming identity. Both A and B run the same checks. B can restart one service after three consecutive paired failures, success of the other service, failed confirmation and an unchanged process identity. A records the decision only. The monitor cannot read the fault label. We checked the old application streams after recovery. Restarting a server invalidates them.',
            '', 'Hang suspends one process for up to 12 s. Brief suspends it for 0.9 s. WAN blocks the ten user paths for 12 s while local health probes remain reachable. Witness blocks only the first two observers for one service. Global blocks all paths including both services for 12 s. Crash kills one process and lets Docker recover it. Each row contains four repeats, five target and five other users per repeat. All times start at injection. Fresh streams on the original process are measured to 30 and 60 seconds. For hang and crash a separate fresh process using the same account starts deliberately at 5.5 seconds and also has until 60 seconds from injection. PID changes include automatic Docker recovery. Monitor completions are timed through the restart command. Docker restart counters can reset on manual restart.']
    table(lines,'Target|Fault|Mode|Monitor restarts|PID changes|Other PID changes|Docker count Δ|Act done ms|OK 30s /20|OK 60s /20|p50 ms|p95 ms|Old /20|Other fresh /20|New /4|New p50 ms',tab)

    lines+=['### Post-fault diagnostic result','',
            'In the [first health run](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51912063072) three of four Hysteria shards stopped at the post-crash health assertion. A confirming monitor that was already running could not complete its immediate check plus 10-second retry. This is a failed outcome. The full repeated run below records the same pass/fail criterion, checks both services concurrently and continues observing failures for up to 60 seconds from the start of the post-check. The stopwatch here starts after application recovery probes and the old-stream checks. It is separate from time since injection. A completed data-collection job does not turn a failed 10-second check into a pass.']
    tab=[]
    for k,f,en in product([0,1],faults,[False,True]):
        data=[r['post_health'][k] for r in rows[k,f,en]]
        failed=[r for r in data if not r['passed_10s']]
        tab.append([PROTOCOL[k],f,'act' if en else 'observe',sum(x['immediate'] for x in data),len(failed),
                    sum(x['ms'] is None for x in data),fmt(med([x['ms'] for x in failed if x['ms'] is not None]))])
    table(lines,'Target|Fault|Mode|Immediate /4|Failed 10s /4|Missing 60s|Median delayed ms',tab)

def historical(lines):
    lines+=['## Frozen Phase 1 references','',
        f'Original [Phase 1 evidence]({p.REPO}/tree/{BASE_SHA}/docs/benchmarks/phase1-103) was read from the committed archives and checked against the original digests and code revisions. Use the new paired A arms to estimate effects on the current runners. These historical values identify changes in the starting point.']
    links=[r for doc in baseline('links').values() for r in doc['rows']]
    tab=[]
    for n,t in product([2,20],['shared','equal_total','per_user']):
        tab.append([n,t]+measured([r for r in links if r['n']==n and r['setting']==t]))
    table(lines,'Users|Path|'+TITLES,tab)
    rounds=baseline('crash')['crash']['rows']
    tab=[]
    for k,f in product([0,1],['kill','pause_12s']):
        g=[r for r in rounds if r['target']==k and r['fault']==f]
        fresh=[x['ok_ms'] for r in g for x in r['fresh'][k::2]]
        ok=[x for x in fresh if x is not None]
        tab.append([PROTOCOL[k],f,len(g),sum(x['restarts'] for x in g),len(ok),len(fresh),fmt(med(ok))])
    table(lines,'Standalone client|Fault|Repeats|Restarts|OK by 30s|Probes|Median ms',tab)
    native=baseline('controls')['hy2-resume']['rows']
    times=[x['ok_ms'] for r in native for e,x in zip(r['engines'],r['old']) if e=='singbox']
    soak=baseline('soak')
    mins=[s for d in soak.values() for s in d['samples']]
    missed=sum(s[t]['misses'] for s in mins for t in ['REALITY','Hysteria2'])
    lines+=['The historical pause was a Docker pause until the 12 s release. The new hang is a suspended server process, which Docker still reports as running. The historical standalone clients differ from the Linux sing-box monitor lab.',
        '',f'Phase 1 also measured a Hysteria 2 process crash with the pinned Linux core. Median fresh stream latency on existing clients was {fmt(med(times))} ms. The long test recorded {missed} missed payloads over {len(mins)} minutes across two independent runners. The new sessions measure incremental probe overhead and do not extend the maximum continuous lifetime tested.','']


def queues(lines,docs,out):
    buckets=defaultdict(list)
    sheet=[]
    for name,d in docs.items():
        suite,s=name.split('-')
        rep=int(s)
        expect={
            'shared':list(product([2,5,10,20],[0,20],['phase1','wire','fifo','fq','fixed','borrow','cake'])),
            'paths':list(product([2,20],[20],['phase1','wire','borrow','cake']))+list(product([2],[20],['phase1','fixed','borrow','cake'])),
            'stress':list(product([2,20],[50],['phase1','wire','fifo','fq','fixed','borrow','cake']))
        }[suite]
        require(Counter((r['n'],r['jitter'],r['policy']) for r in d['rows'])==Counter(expect),name)
        for j,r in enumerate(d['rows']):
            n,layout,policy=r['n'],r['layout'],r['policy']
            verify_data(r,[(i+rep)%2 for i in range(n)],30)
            require(r['rep']==rep and r['port_range'][0]==15000+j*800 and
                    (r['rtt'],r['loss'],r['rate'])==((300,5,10) if suite=='stress' else (100,.3,50)),name)
            require(len(r['queues'])==(2*n if layout=='separate' else 2) and all(int(x[1])>0 for x in r['queues']),name)
            if policy!='phase1':
                count=2*(n if policy in ['fixed','borrow'] else 1)
                require(sum(x['packets']>0 for x in r['scheduler'])==count,'active classes')
            group='stress' if suite=='stress' else layout
            buckets[group,n,r['jitter'],policy].append(r)
            sheet.append(dict(layout=group,users=n,rep=rep,jitter=r['jitter'],policy=policy,
                              rtt=r['rtt'],loss=r['loss'],rate=r['rate'],probe=PROTOCOL[r['protocols'][0]],
                              htb_borrowed=r.get('borrowed'),**score(r)))
    require(len(sheet)==328 and len(buckets)==82 and all(len(v)==4 for v in buckets.values()),'queue coverage')
    csv_save(out,'queues.csv',sheet)
    lines+=['## Access queues and spare capacity','',
        'All [queue trials](queues.csv) use the pinned sing-box core on Linux. Phase 1 is the original shared or independent netem path rerun here. Wire moves the netem stage to an IFB device after the traffic scheduler without adding a bandwidth limit before it. This is the placement control. FIFO, FQ-CoDel, fixed and borrow use HTB at 95% of nominal capacity, followed by the same simulated access link. FIFO versus FQ changes the leaf only. Fixed versus borrow changes only the per-user ceiling. CAKE uses its own shaper at the same 95% and directional host isolation. Compare against both the original and placement controls.',
        '', 'For borrower identification each test account has a dedicated loopback IP. This is an experimental label. Shared public IPs, roaming and multiple devices per account are not reproduced. These results cannot establish production per-credential attribution. The CPU column counts only the two server processes and excludes kernel scheduling overhead outside that cgroup.',
        '', 'Shared uses one 50 Mbps link per direction. Separate puts each account on its own 50 Mbps link. Spare provisions 20 classes with two active accounts. Stress uses 10 Mbps total, 300 ms RTT, 50 ms variation and 5% loss. Other rows use 100 ms RTT and 0.3% loss. The first account alternates between REALITY and Hysteria. Each group consists of four 30-second trials with test order reversed twice.']
    groups=[('shared',n,j) for n in (2,5,10,20) for j in (0,20)]+[
        ('spare',2,20),('separate',2,20),('separate',20,20),('stress',2,50),('stress',20,50)]
    for title in ('shared','spare','separate','stress'):
        tab=[]
        for g,n,j in groups:
            if g!=title:
                continue
            controls={r['rep']:r for r in buckets[g,n,j,'phase1']}
            for arm in ['phase1','wire','fifo','fq','fixed','borrow','cake']:
                cells=buckets.get((g,n,j,arm))
                if not cells:
                    continue
                require({r['rep'] for r in cells}=={0,1,2,3},'queue repetitions')
                pairs=[(q(r['echo']['samples']),q(controls[r['rep']]['echo']['samples'])) for r in cells]
                valid=[(a,b) for a,b in pairs if a is not None and b is not None]
                wins=f'{sum(a<b for a,b in valid)}/{len(valid)}' if arm!='phase1' else '—'
                tab.append([n,j,arm]+measured(cells)+[wins])
        lines+=['### '+title.capitalize(),'',
                'Lower counts the paired trials with lower TCP p95 than their Phase 1 rerun.']
        table(lines,'Active|Jitter|Policy|'+TITLES+'|Lower',tab)


def interaction(lines,docs,out):
    groups=defaultdict(list)
    sheet=[]
    arms=['default','bbr']
    cases=list(product([2,20],[100,300],['tcp','phase1','fq','borrow','cake'],arms))
    for name,d in docs.items():
        rep=int(name[-1])
        require(Counter((r['n'],r['rtt'],r['policy'],r['arm']) for r in d['rows'])==Counter(cases) and
                d['observed']==dict(default='cubic',bbr='bbr'),name)
        for j,r in enumerate(d['rows']):
            n,t,policy,arm=r['n'],r['rtt'],r['policy'],r['arm']
            who=[0]*n if policy=='tcp' else [(i+rep)%2 for i in range(n)]
            verify_data(r,who,30)
            require(r['rep']==rep and r['port_range'][0]==15000+800*j and r['rate']==50 and
                    (r['jitter'],r['loss'])==((20,.3) if t==100 else (50,5)),name)
            if policy not in ('phase1','tcp'):
                require(sum(s['packets']>0 for s in r['scheduler'])==(2*n if policy=='borrow' else 2),name)
            groups[n,t,policy,arm].append(r)
            sheet.append(dict(users=n,rep=rep,rtt_ms=t,arm=arm,policy=policy,probe=PROTOCOL[who[0]],**score(r)))
    csv_save(out,'interaction.csv',sheet)
    lines+=['## Congestion and scheduling together','',
        '[Four matched repetitions](interaction.csv) with the pinned Linux sing-box client per arm. TCP is all REALITY without a scheduler. All other rows alternate REALITY and Hysteria 2 accounts. Phase1 is the original shared queue. FQ, borrow and CAKE are defined above. Only the Xray sender algorithm changes within each pair. Hysteria remains on standard BBR. Each account gets a distinct loopback IP. Each trial lasts 30 seconds. The cap is 50 Mbps, with 20 ms jitter and 0.3% loss at 100 ms RTT, or 50 ms and 5% loss at 300 ms. Per-protocol rates are the median over runs of each protocol’s mean per account.']
    tab=[]
    for n,t,policy,arm in cases:
        group=groups[n,t,policy,arm]
        require(len(group)==4,'interaction coverage')
        def rate(k):
            return fmt(median(sum(d[0] for d,p0 in zip(r['downloads'],r['protocols']) if p0==k)*8e-6/30/
                              r['protocols'].count(k) for r in group if k in r['protocols'])) if k in group[0]['protocols'] else '—'
        tab.append([n,t,policy,'CUBIC' if arm=='default' else 'BBR',rate(0),rate(1)]+measured(group))
    table(lines,'Users|RTT|Path|TCP|REALITY each|Hy2 each|'+TITLES,tab)


def blind(lines,docs,out):
    lines+=['## Negative control for shared monitor failures','',
        'A selective filter blocks the two primary monitors and the independent confirming identity for ONE service. It leaves all ten user paths and the other service untouched. Both arms use the same probes. Each user checks a fresh stream at injection and an existing stream after the blocked period. A restart here is a false positive by construction. The initial stream check is a point sample.']
    tab=[]
    for target,en in product([0,1],[False,True]):
        group=[]
        for rep in range(4):
            d=docs[f'blind-{target}-{rep}']
            require(len(d['rows'])==2 and {r['enabled'] for r in d['rows']}=={False,True},'blind repetitions')
            r=next(r for r in d['rows'] if r['enabled']==en)
            require(r['fault']=='blind' and r['target']==target and r['restored_ms']>=12000 and
                    len(r['fresh'])==len(r['old'])==10 and len(r['checks'])>=3 and
                    all(not any(t['ok'][target::2]) for t in r['checks']),'single-service monitor failure')
            group.append(r)
        acted=[x for r in group for x in r['decisions'] if x['action']=='restart']
        users=[x for r in group for x in r['fresh'][target::2] if x['ok_ms'] is not None and x['ok_ms']<2000]
        old=sum(x is not None for r in group for x in r['old'][target::2])
        tab.append([PROTOCOL[target],'act' if en else 'observe',len(users),len(acted),
                    sum(r['changed'][target] for r in group),old,sum(r['changed'][1-target] for r in group)])
    table(lines,'Service|Mode|Fresh within 2s /20|False restarts /4|PID changes|Old OK /20|Other PID changes',tab)


def receiver(lines,docs,out):
    rows=defaultdict(list)
    for job,d in docs.items():
        rep=int(job[-1])
        require(len(d['rows'])==24 and d['observed']==dict(default='cubic',bbr='bbr'),'receiver profiles')
        keys=[]
        for j,r in enumerate(d['rows']):
            verify_data(r,[0,1]*10,30)
            require((r['rtt'],r['loss'],r['jitter'],r['rate'])==(300,5,50,50) and
                    r['port_range'][0]==15000+800*j and r['rep']==rep,job)
            key=(r['arm'],r['policy'],r['receiver']['limit'])
            rows[key].append(r)
            keys.append(key+(r['repeat'],))
        require(Counter(keys)==Counter(product(['default','bbr'],['phase1','fq','borrow'],[8,90],[0,1])),'receiver pairs')
    lines+=['## Receiver sensitivity at high loss','',
        'In one mixed BBR plus FQ-CoDel window from the previous section, all ten Hysteria downloads closed without bytes. This follow-up separately instruments the test destination. It compares the original eight-second wait for the first payload with a 90-second allowance. After data starts the original handler is unchanged. All trials here have the REALITY account carrying the interaction probe, matching the affected window. Each cell has eight trials on four runners, 20 accounts, 300 ms nominal RTT, 50 ms delay variation, 5% loss and 50 Mbps. A counted idle close concerns a waiting receiver, with no per-connection attribution to a specific missing download. The close counter covers observations through the end of the trial. Original failures remain included above.']
    tab=[]
    for arm,policy,timeout in product(['default','bbr'],['phase1','fq','borrow'],[8,90]):
        group=rows[arm,policy,timeout]
        h=[r['receiver'] for r in group]
        misses=[[sum(x[0]==0 for x in r['downloads'][i::2]) for r in group] for i in (0,1)]
        tab.append([arm,policy,timeout,sum(x['idle_closes'] for x in h),sum(x['closed_before_data'] for x in h),
                    sum(x['errors'] for x in h),fmt(max([t for x in h for t in x['wait_ms']],default=None)),
                    sum(misses[0]),sum(misses[1]),max(misses[1]),fmt(stats(group)['speed'])])
    table(lines,'TCP|Path|Wait s|Idle closes|Peer closed first|Errors|Max first-byte wait ms|REALITY empty /80|Hy2 empty /80|Worst Hy2 empty /10|Mbps',tab)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path,help='run-ID directories or archived measurements')
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    require(args.root.resolve()!=args.out.resolve(),'choose a separate output directory')
    jobs={'matrix':matrix,'quic':quic,'queues':queues,'interaction':interaction,'receiver':receiver,'recovery':recovery,'health':health,'blind':blind,'steady':steady}
    args.out.mkdir(parents=True,exist_ok=True)
    lines=['# Server A/B measurements · Phase 2','',
        'All runs use one logical CPU for the pair of VPN servers. The combined memory ceiling is 1 GiB. The container fault test caps each service at 512 MiB. All payloads stay inside a new Linux network namespace on a GitHub-hosted runner. The live VPS, real identities, DNS, OS packet capture, platform handover and UI state machines are outside these measurements.',
        '', 'In load tests, each user attempts a verified download. One client (alternating protocols in mixed repetitions) also exchanges interactive TCP payloads and a stream of 1,000-byte UDP echoes at 25 per second. Mbps is the median aggregate rate. Slowest is the median of the least-served account in each window, including zeros. Jain is the median per-window fairness index. TCP p95 pools completed round trips, giving more weight to faster trials. Incomplete streams are counted separately. UDP Δ p95 is the median of per-window 95th percentiles of absolute successive RTT changes between adjacent sequence numbers. Unreturned frames after the one-second drain are counted in Miss %. Jitter and loss settings apply per direction. CPU is the median usage of one server core unless stated otherwise.',
        '', 'Echo OK and With bytes refer to account attempts. Each arm can include timeouts or failed communication, even if the CI job completed. Tests preserve these observations.','']
    historical(lines)
    archives=[]
    for name,section in jobs.items():
        docs=load(args.root,name)
        section(lines,docs,args.out)
        archives.append(p.archive(args.out,name,docs))
    lines+=['## Evidence','']
    for suite,(id,sha,count) in RUNS.items():
        lines.append(f'- [{suite} · {count} jobs]({p.REPO}/actions/runs/{id}) · [source {sha[:9]}]({p.REPO}/tree/{sha})')
    lines+=['','### Calibration and exclusions','',
        '- [The original matrix job](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51910981347/job/160495983545) for cc-1-0-3-1 received HTTP 403 while downloading a pinned dependency. It failed before measuring any data. [Only that job](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51910981347/job/160534500487) was executed again on the same commit. The other 79 measurements are from attempt 1.',
        '- [Transport pilot](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51910846536) verified the two TCP algorithms and all four QUIC configurations.',
        '- The first two scheduler pilots encountered [an interface name collision](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51911149782) and [non-JSON class statistics](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51911316837). The [corrected pilot](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51911593545) verified active queue counters and bandwidth borrowing.',
        '- [The monitor pilot](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51911469078) exposed a separate four-second SOCKS setup timeout. The primary monitor constrains the entire check and observes recovery at 30 and 60 seconds. The steady experiment uses the original helper without injected outages. All calibration runs are excluded from the aggregates.',
        '', '### Offline replay','',
        'The script validates revisions, complete factor coverage, bytes, trial pairing, witness failures and outage controls. To regenerate all tables and CSVs from the archived CI data with Python 3.12, run in the repository root.',
        '', '```bash','python tests/phase2_report.py docs/benchmarks/phase2-103 .cache/phase2-replay','```','',
        '### Metrics archives','',
        'Each compressed JSON file is keyed by the original artifact name. Hashes refer to the committed files. Compression libraries can produce different binary streams for identical JSON.','']+archives
    for f in sorted(args.out.glob('*.csv')):
        lines.append(f'- [{f.name}]({f.name}) · SHA-256 `{hashlib.sha256(f.read_bytes()).hexdigest()}`')
    (args.out/'MEASUREMENTS.md').write_text('\n'.join(lines)+'\n',encoding='utf8',newline='\n')


if __name__=='__main__':
    main()
