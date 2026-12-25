"""Verify downloaded Phase 1 measurements and write reproducible Markdown and compact JSON."""
import argparse
import collections
import csv
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import statistics

REPO='https://github.com/kittawat-thongpud/personal-vpn-server'
TAGS={'0':'REALITY','1':'Hysteria 2','mix':'Both'}
IDS={
    'links':(51850538931,'e01eba60c6613cbb359dd86b9435b6cc7c53a9e6'),
    'udp':(51850731626,'cef52f2b4cdbf385d851095826a2d36fc7b6deab'),
    'queues':(51848926367,'1394422d7603c5f8bc21cd8f89a11720aa67122a'),
    'path':(51848314624,'4fa17e515590ccc8ace01869072e1906e1013d80'),
    'controls':(51847758748,'47b917e7eea21cd73718545d8c8b1bb145943ae8'),
    'soak':(51846562875,'fe0858de7dda1996ec48908114d6ed7b4912f62f'),
    'matrix':(51850385209,'2d917a1fa570c96e6f96ee1f235f2f0d5f228122'),
    'recovery':(51847119412,'5c5ee6c7eca1c47c5d98f6400fbbaab9db094e4b'),
    'crash':(51847119538,'5c5ee6c7eca1c47c5d98f6400fbbaab9db094e4b'),
}
USERS=[1,2,5,10,20]
RTTS=[30,100,200,300]
RATES=[10,50,100,500]
LOSS=[0,.3,1,3,5]
JITTER=[5,20,50]
TYPES=list(TAGS)
median=statistics.median


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def q(data,p=95):
    if not data:
        return None
    return sorted(data)[math.ceil(len(data)*p/100)-1]


def fmt(x,places=2):
    return '—' if x is None else f'{x:.{places}f}'


def med(x):
    return median(x) if x else None


def table(lines,titles,rows):
    lines.extend(['','| '+' | '.join(titles.split('|'))+' |','|---'+'|---:'*titles.count('|')+'|'])
    lines.extend('| '+' | '.join(map(str,row))+' |' for row in rows)
    lines.append('')


def load(root,key):
    run,sha=IDS[key]
    items={}
    for path in sorted((root/str(run)).rglob('*.json')):
        doc=json.loads(path.read_bytes())
        require(doc['sha']==sha and doc['cpu_count']==1 and doc['cap_mib']==1024, str(path))
        name=path.stem
        require(name not in items and doc.get('mode',name)==name, 'duplicate or misnamed artifact')
        scan={**doc,'cpu':re.sub(r' @ [0-9.]+GHz$', '', doc['cpu'])}
        require(not re.search(r'private.key|uuid|password|secret|token|bearer|://|@',json.dumps(scan),re.I),
                'unexpected data in metrics')
        items[name]=doc
    return items


def archive(out,key,items):
    encoded=json.dumps(items,sort_keys=True,allow_nan=False,separators=(',',':')).encode()
    data=gzip.compress(encoded,compresslevel=9,mtime=0)
    name=key+'.json.gz'
    (out/name).write_bytes(data)
    return f'- [{name}]({name}) · SHA-256 '+chr(96)+hashlib.sha256(data).hexdigest()+chr(96)


def validate_matrix(docs):
    require(len(docs)==52,'missing grid or focus artifacts')
    full,focus=[],[]
    combos=set()
    controls=set()
    for name,doc in docs.items():
        keys=name.split('-')
        channel=keys[1]
        is_grid=keys[0]=='grid'
        require(keys[0] in ('grid','focus') and len(doc['rows'])==doc['expected'],name)
        for row in doc['rows']:
            n=row['n']
            require(all(len(row[f])==n for f in ('protocols','auth_ms','auth_status','downloads')),name)
            require(all((t is not None)==(s=='ok') for t,s in zip(row['auth_ms'],row['auth_status'])), 'startup status')
            if channel=='mix':
                require(row['protocols']==[(i+int(keys[2]))%2 for i in range(n)],name)
            else:
                require(row['protocols']==[int(channel)]*n,name)
            if is_grid:
                require(row['rtt']==RTTS[int(keys[2])] and row['loss']==LOSS[int(keys[3])] and row['seconds']==10,name)
                combos.add((channel,n,row['rtt'],row['loss'],row['jitter'],row['rate']))
            else:
                require((row['rtt'],row['loss'],row['rate'],row['seconds'])==(100,.3,50,30),name)
                controls.add((channel,int(keys[2]),n,row['jitter']))
            check_rate=sum(a[0] for a in row['downloads'])*8/1e6/row['seconds']
            require(abs(row['goodput_mbps']-check_rate)<.0001,name)
            require({r[0] for r in row['queues']}=={'20','30'},name)
            v=row['video']
            require(0<=v['received']<=v['sent']<=row['seconds']*25+1,'frame accounting')
            require(v['rtt']['n']==v['received'],name)
            row={**row,'channel':channel}
            (full if is_grid else focus).append(row)
    require(len(full)==len(combos)==2400 and combos==set(itertools.product(['0','1'],USERS,RTTS,LOSS,JITTER,RATES)),'grid')
    require(len(focus)==len(controls)==112 and controls=={(c,i,n,j) for c,i,n,j in itertools.product(
        TYPES,range(4),USERS,[0,20]) if c!='mix' or n>1},'controls')
    return full,focus


def stats(rows):
    video=[a['video'] for a in rows]
    jitter=[v['abs_delta']['p95'] for v in video if v['abs_delta']['n']]
    sent=sum(v['sent'] for v in video)
    rx=sum(v['received'] for v in video)
    all_n=sum(a['n'] for a in rows)
    starts=[x for a in rows for x in a['auth_ms'] if x is not None]
    bulk=sum(d[0]>0 for a in rows for d in a['downloads'])
    echo=[x for a in rows for x in a['echo']['samples']]
    idle=[x for a in rows for x in a['idle_ms']]
    fair=[a['jain'] for a in rows if a['jain'] is not None]
    return dict(cases=len(rows),total=all_n,connected=len(starts),bulk=bulk,auth_p95=q(starts),
                speed=median(a['goodput_mbps'] for a in rows),jain=med(fair),jain_p10=q(fair,10),
                cpu=median(a['server_cpu'] for a in rows),cpu_p95=q([a['server_cpu'] for a in rows]),
                peak=max(a['peak_mib'] for a in rows),idle=med(idle),rtt_p95=q(echo),rtt_p99=q(echo,99),
                echo_fail=sum(a['echo']['status']!='ok' for a in rows),
                frame_miss=(100*(1-rx/sent) if sent else None),video_missing=len(rows)-len(jitter),
                sent=sent,rx=rx,jitter=med(jitter),jitter_p95=q(jitter))


def matrix_section(lines,docs):
    full,focus=validate_matrix(docs)
    lines+=['## Multi-user and jitter','',
        'All 2,400 combinations were measured. Each of two protocols crossed 5 account counts, 4 nominal RTTs, 5 loss probabilities, 3 jitter settings and 4 bandwidth caps. Each point is a separate 10-second window. Treat these as screening measurements. Use the 112 longer controls to compare protocols at a fixed operating point.',
        '', '### Repeated controls at 100 ms RTT, 50 Mbps per direction and 0.3% configured loss',
        '', 'Each cell uses four 30-second trials. Both means alternating accounts across protocols with the first protocol reversed in half the trials. Every account downloads. The first available local client also carries one TCP interaction and a 25 fps, 1,000-byte UDP echo stream to approximate a call. No video codec or adaptive bitrate is involved.']
    for j in (0,20):
        lines+=['',f'#### Per-direction jitter setting {j} ms']
        table_rows=[]
        for c in TYPES:
            for n in USERS:
                select=[r for r in focus if r['channel']==c and r['n']==n and r['jitter']==j]
                if not select:
                    continue
                a=stats(select)
                table_rows.append([TAGS[c],n,fmt(a['speed']),fmt(a['jain'],3),fmt(a['rtt_p95'],1),
                                   fmt(a['jitter'],1),fmt(a['frame_miss']),fmt(a['cpu'],1),f"{a['bulk']}/{a['total']}"])
        table(lines,'Protocol|Accounts|Total Mbps|Jain|TCP p95 ms|UDP Δ p95 ms|Frames missed %|CPU %|Downloads',table_rows)
    lines+=['### Full cross-product', '',
        'Rates are total verified application payload. Each row groups different path conditions. Comparisons across rows are descriptive. Frame loss includes both directions and a one-second drain period. TCP p95 and p99 pool completed RTTs. Missing or interrupted echo streams are counted separately.']
    overview=[]
    for c in ('0','1'):
        a=stats([r for r in full if r['channel']==c])
        overview.append([TAGS[c],f"{a['connected']}/{a['total']}",f"{a['bulk']}/{a['total']}",
                         a['echo_fail'],a['video_missing'],fmt(a['auth_p95']),fmt(a['rtt_p99']),
                         fmt(a['cpu_p95']),fmt(a['peak'])])
    table(lines,'Protocol|Initial echo OK|Downloads|TCP incomplete|No UDP Δ|Startup p95 ms|TCP p99 ms|CPU p95 %|Peak MiB',overview)
    lines+=['### Connection outcome versus subsequent traffic','',
            'The initial authenticated echo and download are separate TCP streams on the same client. We start a download on every available local listener even if the initial probe failed. This exposes both false reassurance and transient startup failures. A download counts as delivering data if any verified bytes arrived in the 10-second window. The CSV additionally flags interrupted transfers. A client can appear in several trials.']
    outcomes=[]
    for c in ['0','1']:
        group=[r for r in full if r['channel']==c]
        pairs=collections.Counter((t is not None,d[0]>0) for r in group for t,d in zip(r['auth_ms'],r['downloads']))
        slow=sum(r['rtt']>=200 and r['loss']>=3 and d[0]==0 for r in group for d in r['downloads'])
        outcomes.append([TAGS[c],pairs[True,True],pairs[True,False],pairs[False,True],pairs[False,False],slow])
    table(lines,'Protocol|Both OK|Echo only|Bytes only|Neither|No bytes at ≥200 ms and ≥3% loss',outcomes)
    lines+=['### Results by one factor','',
            'Each group pools all remaining factors. TCP interaction samples are collected sequentially. Faster windows contribute more observations. The per-window CSV retains each condition and its sample count.']
    for axis,levels,label in [('n',USERS,'Accounts'),('rtt',RTTS,'RTT ms'),('loss',LOSS,'Configured loss %'),
                               ('jitter',JITTER,'Jitter ms'),('rate',RATES,'Rate Mbps')]:
        rows=[]
        for v in levels:
            for c in ('0','1'):
                a=stats([r for r in full if r['channel']==c and r[axis]==v])
                rows.append([v,TAGS[c],a['cases'],fmt(a['speed']),fmt(a['jain'],3),fmt(a['rtt_p95'],1),
                             fmt(a['jitter'],1),fmt(a['frame_miss']),fmt(a['cpu'],1)])
        table(lines,label+'|Transport|Cases|Mbps|Jain|TCP p95 ms|UDP Δ p95 ms|Frames missed %|CPU %',rows)
    lines+=['Median Jain fairness is computed per window from every requested account, including zero throughput. It is undefined when all transfers fail. A value of 1 means equal byte counts. Fairness alone cannot establish sufficient throughput. Jitter here is the median across trials of the 95th percentile of absolute successive UDP RTT changes, using adjacent sequence IDs only. It is a round-trip indicator. We did not measure one-way delay. The netem delay variation is applied per direction, can reorder packets and can reach the zero-delay floor at small nominal RTTs. Rate limits apply separately in each direction. The common queues are part of the simulated path.','']

def recovery_section(lines,docs):
    pinned=all('core' in d for d in docs.values())
    if pinned:
        require(all(doc['core']=='c005f35300ce76427dc285481ec5695f5b179cd2' for doc in docs.values()),'core revision')
    engine='Peregrine sing-box on Linux' if pinned else 'standalone Xray and Hysteria clients'
    lines+=['## Connection and recovery · '+engine,'',
            'A successful connection must return the exact challenge through the tunnel. The Windows and Android UI, DNS, network detection, system routes and retry timers are outside the measured path.',
            '', '### Simultaneous reconnect','',
            'Four rounds per cell. Clients were authenticated first, terminated, then started from a barrier with the same credentials. The path had 100 ms nominal RTT, 5 ms variation per direction, 0.3% configured loss and 100 Mbps. Times include client process launch and authenticated TCP echo.']
    require(len(docs)==12, 'missing recovery shards')
    rows=[]
    for c in TYPES:
        group=docs['storm-'+c]['rows']
        require(len(group)==(16 if c=='mix' else 20),'storm count')
        for n in USERS:
            if n==1 and c=='mix':
                continue
            items=[x for r in group if len(r['protocols'])==n for x in r['clients']]
            require(len(items)==4*n,'storm trials')
            times=[x['ok_ms'] for x in items if x['ok_ms'] is not None]
            rows.append([TAGS[c],n,len(items),sum(x['first_ms'] is not None for x in items),
                         len(times),fmt(med(times)),fmt(q(times)),fmt(max(times,default=None))])
    table(lines,'Protocol|Accounts|Attempts|First OK|By 30s|Median ms|p95 ms|Max ms',rows)
    lines+=['### Bidirectional outages','',
            'For each duration, run three tests with five clients and three with twenty clients. Both directions drop all transport packets. A challenge on every proxy must fail during the outage. After restore, measure a fresh stream on the original client, plus a probe on the pre-outage TCP stream. Time starts at path restoration. The old stream has 15 s to echo, fresh streams retry for up to 30 s. No client restart is used.']
    rows=[]
    for seconds in [5,15,60]:
        for c in TYPES:
            group=docs[f'outage-{c}-{seconds}']['rows']
            require(sorted(len(r['protocols']) for r in group)==[5]*3+[20]*3,'outage trials')
            for r in group:
                n=len(r['protocols'])
                require(r['blackout_s']==seconds and seconds<=r['actual_s']<seconds+1,'outage duration')
                require(len(r['fresh'])==len(r['existing_ms'])==r['controls_blocked']==n,'negative controls')
            fresh=[v for r in group for v in r['fresh']]
            times=[v['ok_ms'] for v in fresh if v['ok_ms'] is not None]
            old=[x for r in group for x in r['existing_ms'] if x is not None]
            rows.append([seconds,TAGS[c],len(fresh),len(old),len(times),fmt(med(times)),fmt(q(times)),
                         fmt(max(times,default=None)),max(v['attempts'] for v in fresh)])
    table(lines,'Outage s|Protocol|Probes|Old survived|Fresh OK|Fresh p50 ms|Fresh p95 ms|Max ms|Max attempts',rows)


def crash_section(lines,docs):
    lines+=['## Docker recovery · standalone clients','',
            'The containers used the project images and restart policy, pinned together on one CPU with a 512 MiB cap each. They shared an isolated loopback namespace. Five clients per protocol were already authenticated. Kill tests terminated the actual process and allowed Docker to recover. Pause tests simulated an unresponsive process for 12 seconds, then the harness explicitly unpaused it. The pause result includes that intervention. Other-service probes are point samples, not a continuous uptime guarantee.']
    group=docs['crash']['rows']
    require(collections.Counter((r['target'],r['fault']) for r in group)=={
        (i,f):n for i in (0,1) for f,n in [('kill',3),('pause_12s',1)]},'container tests')
    rows=[]
    for r in group:
        k=r['target']
        require(r['protocols']==[0,1]*5 and len(r['existing_ms'])==10 and len(r['fresh'])==10,'crash coverage')
        times=[v['ok_ms'] for v in r['fresh'][k::2] if v['ok_ms'] is not None]
        other=[v['ok_ms'] for v in r['fresh'][1-k::2] if v['ok_ms'] is not None]
        rows.append([TAGS[str(k)],r['fault'],r['restarts'],sum(x is not None for x in r['existing_ms'][k::2]),
                     len(times),fmt(med(times)),fmt(max(times,default=None)),len(other),fmt(max(other,default=None))])
    table(lines,'Target|Fault|Restarts|Old OK /5|Fresh OK /5|p50 ms|Max ms|Other fresh OK /5|Other max ms',rows)


def soak_section(lines,docs):
    lines+=['## Long sessions','',
            'Ten accounts (five per transport) exchange verified 16 KiB echoes every five seconds and open fresh short streams every minute on a 100 ms path. Each segment uses a new hosted runner. GitHub limits a hosted job to [six hours including setup and upload](https://docs.github.com/en/actions/reference/limits). A single uninterrupted six-hour process lifetime was not measured.']
    rows=[]
    require(set(docs)=={'soak-350','soak-15'},'soak segments')
    for minutes in [350,15]:
        doc=docs['soak-'+str(minutes)]
        samples=doc['samples']
        require(doc['complete'] and doc['minutes']==minutes and len(samples)==minutes and
                doc['users']==10 and samples[-1]['elapsed_s']>=minutes*60,'soak duration')
        require([s['minute'] for s in samples]==list(range(1,minutes+1)) and len(doc['initial_ms'])==10,'soak coverage')
        for key in ['REALITY','Hysteria2']:
            data=[m[key] for m in samples]
            require(all(d['echo']['n']+d['misses']==60 and len(d['new_ms'])==5 for d in data),'probes')
            all_new=[x for d in data for x in d['new_ms']]
            rows.append([minutes,key,sum(d['echo']['n'] for d in data),sum(d['misses'] for d in data),
                         data[-1]['extra_opens'],len(all_new),all_new.count(None),
                         fmt(median(s['server_cpu'] for s in samples)),fmt(max(s['peak_mib'] for s in samples))])
        lines.append(f"- {minutes} min measured {samples[-1]['elapsed_s']:.1f} s. Median server memory over the first and last five minutes was {median(s['mem_mib'] for s in samples[:5]):.2f} and {median(s['mem_mib'] for s in samples[-5:]):.2f} MiB. Combined file descriptors at minute one and end were {samples[0]['fd']} and {samples[-1]['fd']}.")
    table(lines,'Minutes|Transport|Echoes OK|Missed|Reopens|Fresh probes|Fresh misses|Pair CPU %|Peak MiB',rows)

def controls_section(lines,docs):
    require(len(docs)==5,'missing transport controls')
    h=docs['hy2-resume']
    require(len(h['rows'])==3, 'restart rounds')
    require(all(doc['core']=='c005f35300ce76427dc285481ec5695f5b179cd2' for doc in docs.values()),'core revision')
    lines+=['## Paired transport controls','',
        '### After a Hysteria server crash','',
        'Kill only the server process and verify Docker performs one restart. Reuse five native Hysteria clients and five Linux sing-box clients. Two seconds after the kill, start fresh clients with the same credentials. Report time from process death to first successful payload on a new stream, including the two-second deliberate delay for fresh clients. The observation limit is 120 s. Each cell spans three rounds.']
    rows=[]
    for engine in ('native','singbox'):
        for condition in ('old','new'):
            times=[v['ok_ms'] for r in h['rows'] for v,e in zip(r[condition],r['engines']) if e==engine]
            require(len(times)==15,'control trials')
            ok=[t for t in times if t is not None]
            exits=sum(exit_code is not None for r in h['rows'] for exit_code,e in zip(r['exits'],r['engines']) if e==engine)
            rows.append([engine,condition,len(times),sum(t<=30000 for t in ok),len(ok),fmt(med(ok)),fmt(max(ok,default=None)),exits if condition=='old' else '—'])
    table(lines,'Client|Process|Attempts|By 30s|By 120s|Median ms|Max ms|Exited',rows)
    lines+=['### Competing protocols on the same 50 Mbps link','',
            'Four matched repetitions per cell with 100 ms RTT, 0.3% configured loss, 30-second windows and alternating probe owner. Both clients in each run use the same engine family. Per-account numbers are medians of each protocol’s mean rate per account across four runs. The bottleneck is shared by design. Independent access links may differ.',
            '', 'The sing-box controls use the pinned revision and repository patch with Android-compatible outbound fields. SOCKS drives the Linux core. These controls omit Wintun, Android VpnService, app policies and client recovery logic.']
    controls=[r for name,doc in docs.items() if name.startswith('paired-') for r in doc['rows']]
    require(len(controls)==48,'paired windows')
    rows=[]
    for n,j,engine in itertools.product([2,10,20],[0,20],['native','singbox']):
        rs=[r for r in controls if r['n']==n and r['jitter']==j and r['flavor']==engine]
        require(sorted(r['rep'] for r in rs)==[0,1,2,3] and
                all(r['seconds']==30 and r['loss']==.3 and r['rate']==50 and r['rtt']==100
                    and r['protocols']==[(i+r['rep'])%2 for i in range(n)] for r in rs),'incorrect paired coverage')
        def share(i):
            return median(sum(d[0] for d,p in zip(r['downloads'],r['protocols']) if p==i)*8e-6/30/(n/2) for r in rs)
        a=stats(rs)
        rows.append([n,j,engine,fmt(share(0)),fmt(share(1)),fmt(a['jain'],3),fmt(a['rtt_p95'],1),
                     fmt(a['jitter'],1),fmt(a['frame_miss']),f"{a['bulk']}/{a['total']}"])
    table(lines,'Users|Jitter ms|Engine|REALITY Mbps|Hy2 Mbps|Jain|TCP p95 ms|UDP Δ p95 ms|Missed %|Downloads',rows)


def write_screen(out,docs):
    full,_=validate_matrix(docs)
    name='matrix.csv'
    path=out/name
    with path.open('w',newline='',encoding='utf8') as fp:
        wr=csv.writer(fp,lineterminator='\n')
        wr.writerow(['protocol','accounts','rtt_ms','jitter_setting_ms','loss_setting_pct','cap_mbps',
                     'startup_ok','startup_p95_ms','downloads_with_bytes','downloads_without_bytes',
                     'interrupted_downloads','total_mbps','slowest_account_mbps','median_account_mbps',
                     'jain','cpu_pct','idle_tcp_median_ms','tcp_rtt_n','tcp_p95_ms','tcp_p99_ms','tcp_status',
                     'udp_sent','udp_received','udp_reordered','udp_missed_pct','udp_delta_p95_ms','udp_status'])
        for r in sorted(full,key=lambda x:tuple(x[k] for k in ('channel','n','rtt','loss','jitter','rate'))):
            s=stats([r])
            v=r['video']
            rates=[round(x[0]*8/1e6/r['seconds'],6) for x in r['downloads']]
            wr.writerow([TAGS[r['channel']],r['n'],r['rtt'],r['jitter'],r['loss'],r['rate'],s['connected'],
                         s['auth_p95'],s['bulk'],r['n']-s['bulk'],sum(d[2]!='ok' and d[0]>0 for d in r['downloads']),
                         s['speed'],min(rates),median(rates),s['jain'],s['cpu'],s['idle'],len(r['echo']['samples']),
                         s['rtt_p95'],s['rtt_p99'],r['echo']['status'],s['sent'],s['rx'],v['reordered'],
                         round(s['frame_miss'],4) if s['sent'] else None,s['jitter'],v['status']])
    return f'- [{name}]({name}) · SHA-256 '+chr(96)+hashlib.sha256(path.read_bytes()).hexdigest()+chr(96)


def udp_section(lines,docs):
    require(set(docs)=={f'udp-{i}' for i in range(4)},'integrity shards')
    items=[]
    for doc in docs.values():
        require(len(doc['rows'])==20,'integrity count')
        for j,r in enumerate(doc['rows']):
            require(r['integrity']=='ok' and r['rtt']==30 and r['loss']==0 and r['seconds']==10 and
                    (r['n'],r['jitter'],r['rate'])==[(20,5,50),(2,20,500)][j%2] and
                    r['protocols']==[1]*r['n'] and r['video']['sent']>0,'integrity scenario')
            require(r['port_range']==[15000+j*800,15799+j*800],'isolated ranges')
            items.append(r)
    a=stats(items)
    lines+=['## Data quality and repeat tests','',
        'The [initial matrix](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51846942942) stopped one shard at an unexpected UDP payload. The original check did not record its sender. In [diagnostic repetitions](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51849573056/job/160298983918), the receiver observed a 26-byte datagram from outside the current SOCKS relay tuple. The test expected a 1,010-byte packet. The behavior is consistent with reusing ephemeral ports on a shared loopback host. Its origin in the original run remains unknown.',
        '', 'The [first isolation test](https://github.com/kittawat-thongpud/personal-vpn-server/actions/runs/51850165289/job/160300858742) gave each window a unique UDP probe port and added a check for the sender. It also caught a different 36-byte datagram from the correct SOCKS relay with a different encapsulated address or port. This does not establish corruption in transit. To control for socket reuse at both ends, the final repeats also [partitioned ephemeral port ranges](https://docs.kernel.org/networking/ip-sysctl.html#ip-local-port-range-2-integers) across windows in a disposable network namespace. All source, header, sequence and payload checks remained active.',
        '', 'The integrity test repeats the adjacent 20-account and 2-account settings 40 times each. The paired transport and queue comparisons used their own earlier runs with complete payload checks and no source check. The independent links experiment also checked the sender and used unique probe ports.',
        '', f"The final integrity repetitions sent {a['sent']:,} frames and received {a['rx']:,} valid distinct replies. Missing frames are counted separately from invalid data.",'']


def links_section(lines,docs):
    require(set(docs)=={f'links-{i}' for i in range(4)},'independent path shards')
    lines+=['## Shared and independent access · Linux sing-box','',
        'Four 30-second repetitions per cell. All accounts use the same server pair and each account has its own [outbound bind address](https://github.com/SagerNet/sing-box/blob/c005f35300ce76427dc285481ec5695f5b179cd2/option/outbound.go). Only the transport ports are shaped on the shared link. Independent links use one upstream and one downstream queue per client IP, with traffic verified on every queue. The queues share a loopback interface, Linux scheduler and runner. Nominal RTT is 100 ms, delay variation 20 ms and configured loss 0.3% per direction. Each client downloads. The interactive probe alternates between transports. Windows and Android sessions are outside this control.',
        '', 'Shared limits the aggregate to 50 Mbps per direction. Equal total divides 50 Mbps into fixed individual caps. Per user gives each account a separate 50 Mbps cap. The last scenario also changes aggregate capacity. Per-account speeds use the median across runs of the protocol’s mean per-account throughput.']
    trials={}
    for name,doc in docs.items():
        require(doc['core']=='c005f35300ce76427dc285481ec5695f5b179cd2' and len(doc['rows'])==6,'link revision')
        for r in doc['rows']:
            n,rep,setting=r['n'],r['rep'],r['setting']
            key=(n,setting,rep)
            rate=50/n if setting=='equal_total' else 50
            queues=2 if setting=='shared' else 2*n
            require(key not in trials and name==f'links-{rep}' and r['protocols']==[(i+rep)%2 for i in range(n)]
                    and len(r['downloads'])==len(r['auth_ms'])==n
                    and len(set(x[0] for x in r['queues']))==queues and all(int(x[1])>0 for x in r['queues'])
                    and (r['loss'],r['rate'],r['rtt'],r['jitter'],r['seconds'])==(.3,rate,100,20,30),'link test conditions')
            trials[key]=r
    rows=[]
    for n,setting in itertools.product([2,20],['shared','equal_total','per_user']):
        rs=[trials[n,setting,i] for i in range(4)]
        a=stats(rs)
        def share(i):
            return median(sum(d[0] for d,p in zip(r['downloads'],r['protocols']) if p==i)*8e-6/30/(n/2) for r in rs)
        rows.append([n,setting.replace('_',' ').capitalize(),fmt(a['speed']),fmt(share(0)),fmt(share(1)),fmt(a['jain'],3),
                     fmt(a['rtt_p95'],1),a['echo_fail'],fmt(a['jitter'],1),fmt(a['frame_miss']),fmt(a['cpu'],1),
                     f"{a['bulk']}/{a['total']}"])
    table(lines,'Users|Path|Mbps|REALITY each|Hy2 each|Jain|TCP p95 ms|Incomplete|UDP Δ p95 ms|Missed %|CPU %|Downloads',rows)


def queue_section(lines,docs):
    lines+=['## Queue sensitivity · Linux sing-box','',
            'Only the simulated WAN queue limit changed. This setting covers propagation and serialization as well as excess backlog. Its value cannot be transferred directly to a VPS interface. Four 30-second paired trials per cell at 100 ms nominal RTT, 0.3% configured loss and 50 Mbps. The first protocol and order of queue treatments were counterbalanced. All accounts download. One client also carries the interactive and UDP streams. The TCP tail pools completed samples. The final column counts pairs where 512 packets lowered the individual trial TCP p95 compared with 10,000.']
    require(set(docs)=={f'queue-{i}' for i in range(4)},'missing queue controls')
    trials={}
    for name,doc in docs.items():
        require(doc['core']=='c005f35300ce76427dc285481ec5695f5b179cd2' and len(doc['rows'])==8,'queue revision')
        for r in doc['rows']:
            n,rep=r['n'],r['rep']
            key=(n,r['jitter'],r['queue_limit'],rep)
            require(key not in trials and name==f'queue-{rep}' and r['protocols']==[(i+rep)%2 for i in range(n)]
                    and len(r['downloads'])==len(r['auth_ms'])==n
                    and (r['loss'],r['rate'],r['rtt'],r['seconds'])==(.3,50,100,30),'queue test conditions')
            trials[key]=r
    rows=[]
    for n,j in itertools.product([2,20],[0,20]):
        baseline=[q(trials[n,j,10000,i]['echo']['samples']) for i in range(4)]
        for cap in [10000,512]:
            rs=[trials[n,j,cap,i] for i in range(4)]
            a=stats(rs)
            pairs=[(q(r['echo']['samples']),b) for r,b in zip(rs,baseline) if r['echo']['samples'] and b is not None]
            wins=f'{sum(x<y for x,y in pairs)}/{len(pairs)}' if cap==512 else '—'
            rows.append([n,j,cap,fmt(a['speed']),fmt(a['jain'],3),fmt(a['idle'],1),fmt(a['rtt_p95'],1),
                         a['echo_fail'],fmt(a['jitter'],1),fmt(a['frame_miss']),fmt(a['cpu'],1),wins])
    table(lines,'Users|Jitter ms|Queue packets|Mbps|Jain|Idle ms|TCP p95 ms|Incomplete|UDP Δ p95 ms|Missed %|CPU %|Lower p95',rows)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path,help='Directories named by Actions run ID, containing downloaded JSON')
    parser.add_argument('output',type=Path)
    parser.add_argument('--preliminary',action='store_true',help='Clearly mark incomplete soak duration')
    args=parser.parse_args()
    out=args.output
    out.mkdir(parents=True,exist_ok=True)
    entries=[]
    lines=['# Server benchmark · Phase 1','',
           'Measured on GitHub-hosted Ubuntu, 26 December 2026. **No deployment or live VPS traffic.**',
           '', 'Both server processes share one logical CPU with a combined 1 GiB memory ceiling. The clients and echo services use the remaining CPUs. Tests use generated, distinct device credentials, production egress rules and pinned Xray v26.10.31 and Hysteria v2.13.0. All measured traffic remains within loopback in a fresh network namespace. Scheduled server memory excludes the host and clients. The observed CPU models and run SHA are included in the archived data.',
           '', 'The runs use the server sources from [Peregrine](https://github.com/kittawat-thongpud/personal-vpn-server/tree/f0d791594bbeec638e3a48acc7cf62f4daea7551). Each workflow checked out its own benchmark revision. A completed job means observations are available, including timeouts. It is not a performance acceptance test.', '']
    for key,section in [('path',recovery_section),('recovery',recovery_section),('crash',crash_section),('controls',controls_section),
                        ('queues',queue_section),('links',links_section),('matrix',matrix_section),
                        ('udp',udp_section),('soak',soak_section)]:
        if args.preliminary and key=='soak':
            lines.insert(2,'**Preliminary · long-session measurements still pending.**\n')
            continue
        docs=load(args.directory,key)
        if key in ('path','recovery'):
            require(all(('core' in d)==(key=='path') for d in docs.values()),'recovery engine')
        section(lines,docs)
        entries.append(archive(out,key,docs))
        if key=='matrix':
            entries.append(write_screen(out,docs))
    lines+=['## Evidence','',
            'The matrix is the complete 52-job rerun with separate UDP probe ports and strict relay checks. No performance samples were filled from the superseded run. The final 80 focused integrity windows additionally separated all ephemeral ports.','']
    for key,(run,sha) in IDS.items():
        lines.append(f'- [{key} run {run}]({REPO}/actions/runs/{run}) · [revision {sha[:9]}]({REPO}/tree/{sha})')
    lines+=['','Aggregated measurements preserve artifact fields and are keyed by artifact name. Round-trip samples and queue counters are included in the network archives. Each UDP window stores summary statistics and frame counts. No credentials or raw packet payloads are recorded.', '']+entries
    (out/'MEASUREMENTS.md').write_text('\n'.join(lines)+'\n',encoding='utf8',newline='\n')


if __name__=='__main__':
    main()
