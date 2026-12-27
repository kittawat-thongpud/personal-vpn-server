"""Offline Phase 6.5 analysis. One runner pair is one repeat, not 90 repeats."""
import argparse
import csv
import gzip
import hashlib
import json
import re
from collections import defaultdict
from itertools import combinations
from statistics import median

from phase1_report import q, require
from phase6_results import CORE, IMAGES, ROOT, csv_bytes, mid
from phase65_evidence import CACHE, RUNS, relay, soak

OUT = ROOT/'docs/benchmarks/phase6-5'
MIB = 1 << 20
FIELDS = ('t_s epoch cgroup_bytes anon_bytes sock_bytes file_bytes hy_rss_pages '
          'hy_ticks clients_rss_pages clients_ticks cgroup_us hy_fds').split()
ROLES = {'forward','listener','reader','relay','client_other'}
COUNTS = ('sent got missing copies forward listener relay reader client_other queue '
          'tcp_ok tcp_n post_ok post_n late').split()
MEDIANS = ('p50 p95 p99 jitter95 jitter99 tcp95 post95 cpu client_cpu max_client_cpu').split()


def identity(doc, name, sha):
    require(doc['mode']==name and doc['sha']==sha and doc['cap_mib']==1024 and
            doc['cpu_count']==1 and doc['base_bytes']==212992 and doc['tcp']=='bbr' and
            doc['root']=='fq_codel' and doc['delay_us']==56300 and doc['engine']=='singbox'
            and doc['core']==CORE and doc['images']==IMAGES and
            re.fullmatch('[0-9a-f]{64}',doc['client_sha']),name+' binaries or lab')
    require(doc['columns']==FIELDS and doc['page_bytes']>0 and doc['hz']>0,'resource units')
    scan = json.dumps(dict(doc,cpu=doc['cpu'].replace(' @ ',' ')),allow_nan=False)
    require(not re.search(r'private.key|uuid|password|secret|token|bearer|://|@',scan,re.I),
            'unexpected data in evidence')


def budgets(rb,n,f,r):
    require(set(rb)==ROLES and rb['listener']==[416*1024] and
            rb['forward']==[f*1024]*n and rb['reader']==[208*1024]*(2*n) and
            rb['relay']==[r*1024]*n and rb['client_other']==[416*1024]*n,
            'effective budgets or role counts')
    return tuple(sorted(set(rb['client_other'])))


def window(record, n, seconds):
    row = record
    offered, got = row['offered'], sum(row['counts'])
    require(row['seconds']==seconds and row['n']==len(row['counts'])==n and
            offered==round(row['rate']*seconds*125) and
            1000*seconds-row['batch']-150 <= row['sent_span_ms'] <= 1000*seconds+100,
            'traffic offer')
    require(all(0<=x<=len(range(i,offered,n)) for i,x in enumerate(row['counts'])) and
            row['wire_ms']['n']==got and 0<=row['jitter_ms']['n']<=got and
            len(row['echo'])==seconds and row['duplicates']>=0, 'frame counts')
    kernel = row['kernel']
    require(set(kernel)==ROLES and min(kernel.values())>=0 and
            all(kernel[a]==row['drops'][b] for a,b in
                [('reader','readers'),('listener','vpn'),('forward','forward'),('relay','relay')]),
            'independent socket counter cross-check')
    require(set(row['queues'])=={'lo','ifb0','ifb1'} and
            all(x>0 and y>=0 for x,y in row['queues'].values()),'qdisc counters')
    for stats in [row['wire_ms'],row['jitter_ms']]:
        if stats['n']:
            require(0<=stats['p50']<=stats['p95']<=stats['p99']<=stats['max'],'percentiles')
    replies = [t for t in row.get('post_ms',[]) if t is not None]
    echoed = [t for t in row['echo'] if t is not None]
    require(all(t>=0 for t in replies+echoed) and row['server_cpu']>=0,'echo or CPU')
    return dict(load=row['load'],mbps=row['rate'],group_ms=row['batch'],seconds=seconds,
                sent=offered,got=got,missing=offered-got,miss_pct=100*(offered-got)/offered,
                copies=row['duplicates'],**kernel,queue=sum(x[1] for x in row['queues'].values()),
                worst_user_pct=100*min(x/len(range(i,offered,n)) for i,x in enumerate(row['counts'])),
                p50=row['wire_ms'].get('p50'),p95=row['wire_ms'].get('p95'),
                p99=row['wire_ms'].get('p99'),jitter95=row['jitter_ms'].get('p95'),
                jitter99=row['jitter_ms'].get('p99'),tcp_ok=len(echoed),tcp_n=seconds,tcp95=q(echoed),
                post_ok=len(replies),post_n=len(row.get('post_ms',[])),post95=q(replies),
                cpu=row['server_cpu'],client_cpu=row.get('clients_cpu'),max_client_cpu=row.get('max_client_cpu'),
                max_mib=row['mem_max'],late=row.get('late',0))


def trend(cycles, key):
    # Median pairwise slope across cycles 3..10, in MiB per minute.
    return median((b[key]-a[key])*60/(b['mid_s']-a['mid_s'])
                  for a,b in combinations(cycles[2:],2))


def cpu_series(samples, hz):
    """Report percentages of one core only for consecutive active samples."""
    for prev, now in zip(samples, samples[1:]):
        if min(prev['epoch'], now['epoch']) < 0 or not min(prev['clients_rss'], now['clients_rss']):
            continue
        seconds = now['t_s'] - prev['t_s']
        for source, unit, dest in [('cgroup_us', 1_000_000, 'server_cpu'),
                                   ('hy_ticks', hz, 'hy_cpu'),
                                   ('clients_ticks', hz, 'clients_cpu')]:
            delta = now[source] - prev[source]
            require(delta >= 0, 'CPU counter went backwards')
            now[dest] = 100 * delta / (unit * seconds)


def resources(doc, ident):
    samples = [dict(zip(FIELDS,s,strict=True)) for s in doc['samples']]
    times = [s['t_s'] for s in samples]
    intervals = [b-a for a,b in zip(times,times[1:])]
    require(min(intervals)>0 and times[0]<2 and doc['elapsed']-times[-1]<2 and
            doc['elapsed']-doc['closed']>=soak.COOLDOWN-.01,'continuous sampling')
    require(all(0<s['cgroup_bytes']<=doc['peak'] and s['hy_rss_pages']>0 and
                0<=s['hy_fds'] and -3<=s['epoch']<len(doc['rows']) for s in samples),
            'sample range')
    require(all(b['cgroup_us']>=a['cgroup_us'] and b['hy_ticks']>=a['hy_ticks']
                for a,b in zip(samples,samples[1:])), 'process continuity')
    for s in samples:
        for k in ['anon','sock','file','cgroup']:
            s[k] = s[k+'_bytes']/MIB
        for k in ['hy_rss','clients_rss']:
            s[k] = s[k+'_pages']*doc['page_bytes']/MIB
    cpu_series(samples, doc['hz'])
    cool = [s for s in samples if s['epoch']==-3]
    require(len(cool)>=soak.COOLDOWN-2 and all(s['clients_rss']==0 for s in cool),'cooldown')
    cycles = []
    width = len(soak.LOADS)
    for i in range(soak.CYCLES):
        g = [s for s in samples if i*width<=s['epoch']<(i+1)*width]
        require(all(sum(s['epoch']==j for s in g)>=soak.SECONDS-1
                    for j in range(i*width,(i+1)*width)),'sample coverage')
        row = dict(ident,cycle=i+1,samples=len(g),mid_s=median(s['t_s'] for s in g))
        offers = doc['rows'][i*width:(i+1)*width]
        row.update(sent=sum(x['offered'] for x in offers),got=sum(sum(x['counts']) for x in offers),
                   forward=sum(x['kernel']['forward'] for x in offers),
                   recovery_missing=offers[-1]['offered']-sum(offers[-1]['counts']),
                   recovery_p95=offers[-1]['wire_ms'].get('p95'))
        for k in ['cgroup','anon','sock','file','hy_rss','clients_rss','hy_fds']:
            row[k] = median(s[k] for s in g)
            row[k+'_max'] = max(s[k] for s in g)
        for k in ['server_cpu','hy_cpu','clients_cpu']:
            values = [s[k] for s in g if k in s]
            row[k+'_p95'] = q(values)
            row[k+'_max'] = max(values)
        cycles.append(row)
    events = doc['events']
    active = [s for s in samples if s['epoch']>=0 and s['clients_rss']>0]
    summary = dict(ident,samples=len(times),max_gap_s=max(intervals),gaps_over_1_5s=sum(x>1.5 for x in intervals),
                   duration_s=doc['elapsed'],active_s=doc['closed']-doc['rows'][0]['begin'],
                   peak_mib=doc['peak']/MIB,active_peak_mib=max(s['cgroup'] for s in active),
                   max_sampled_sock_mib=max(s['sock'] for s in active),
                   client_rss_peak_mib=max(s['clients_rss'] for s in active),
                   after_close_mib=doc['after_close']/MIB,
                   oom=events['oom'],kills=events['oom_kill'],high=events['high'],max_events=events['max'])
    for k in ['cgroup','anon','hy_rss','clients_rss','hy_fds']:
        early = median(c[k] for c in cycles[2:4])
        late = median(c[k] for c in cycles[-2:])
        summary.update({k+'_early':early,k+'_late':late,k+'_change':late-early,
                        k+'_slope':trend(cycles,k),k+'_cool':median(s[k] for s in cool[-30:])})
    return cycles,summary


def validate(key, docs, audit):
    run, sha, names = RUNS[key]
    require(audit['run']==run and audit['sha']==sha and
            set(docs)==set(names)==set(audit['files']),'CI coverage')
    require(all(len({e[k] for e in audit['files'].values()})==len(names)
                for k in ('job','artifact','zip_sha256','json_sha256')), 'unique evidence')
    windows, cycles, memory = [], [], []
    clients, transports = set(), set()
    for name in names:
        _, count, r = name.split('-')
        n, rep = int(count),int(r)
        d = docs[name]
        require(d['mode']==name and d['sha']==sha,'run SHA')
        ident = dict(suite=key, users=n, rep=rep)
        if key=='relay':
            identity(d,name,sha)
            clients.add(d['client_sha'])
            for row, (load, arm, kb) in zip(d['rows'],relay.plan(rep),strict=True):
                require((row['load'],row['rate'],row['batch'])==load and row['arm']==arm and
                        row['relay_kib']==kb,'relay order')
                f = soak.ARMS[arm]
                transports.add(budgets(row['rb'],n,f,kb))
                require(all(row['post_kernel'][k]>=row['kernel'][k] for k in ROLES)
                        and min(row['snmp'].values())>=0 and row['late']>=0,'relay drain')
                entry = dict(ident, f_kib=f, relay_kib=kb,cycle=1,**window(row,n,relay.SECONDS))
                entry.update(ipv4_rbuf=row['snmp']['RcvbufErrors'],
                             ipv4_sbuf=row['snmp']['SndbufErrors'],
                             client_rss_mib=row['clients_pages']*d['page_bytes']/MIB,
                             drain_drops=sum(row['post_kernel'].values())-sum(row['kernel'].values()),
                             ipv4_gap=row['snmp']['RcvbufErrors']-sum(row['post_kernel'].values()))
                for role in sorted(ROLES):
                    entry['drain_'+role] = row['post_kernel'][role]-row['kernel'][role]
                windows.append(entry)
        else:
            require(len(d['arms'])==2 and d['arms'][0]['cpu']==d['arms'][1]['cpu'],'paired runner')
            for doc,arm in zip(d['arms'],soak.order(rep),strict=True):
                identity(doc,name,sha)
                clients.add(doc['client_sha'])
                require(doc['arm']==arm and doc['users']==n,'arm order')
                f = soak.ARMS[arm]
                transports.add(budgets(doc['rb'],n,f,208))
                id_arm = dict(ident, f_kib=f, relay_kib=208)
                require(len(doc['rows'])==soak.CYCLES*len(soak.LOADS),'session length')
                end = 0
                for idx, row in enumerate(doc['rows']):
                    cycle, pos = divmod(idx,len(soak.LOADS))
                    require(row['cycle']==cycle and len(row['post_ms'])==n and
                            (row['load'],row['rate'],row['batch'])==soak.LOADS[pos],'soak schedule')
                    require(end<row['begin'] and row['end']-row['begin']>=soak.SECONDS+1,'epoch span')
                    end = row['end']
                    windows.append(dict(id_arm,cycle=cycle+1,**window(row,n,soak.SECONDS)))
                require(all(doc['lifetime'][k]>=sum(x['kernel'][k] for x in doc['rows'])
                            for k in ROLES),'lifetime counters')
                series, summary = resources(doc,id_arm)
                cycles.extend(series)
                memory.append(summary)
    require(len(clients)==len(transports)==1,'client build or receive limits changed')
    return windows,cycles,memory,clients.pop(),transports.pop()


def group(rows, cols):
    result = defaultdict(list)
    for row in rows:
        result[tuple(row[k] for k in cols)].append(row)
    return result


def fold(rows, keys, repeats=False):
    records = []
    for key, items in sorted(group(rows,keys).items()):
        if repeats:
            require(sorted(r['rep'] for r in items)==list(range(soak.REPEATS)),'paired replication')
        out = dict(zip(keys,key))
        out.update({k:sum(r[k] for r in items) for k in COUNTS})
        out.update({k:mid(r[k] for r in items) for k in MEDIANS})
        out.update(miss_pct=100*out['missing']/out['sent'],max_mib=max(r['max_mib'] for r in items),
                   worst_user_pct=min(r['worst_user_pct'] for r in items))
        if repeats:
            out.update(best_pct=min(r['miss_pct'] for r in items),worst_pct=max(r['miss_pct'] for r in items))
        records.append(out)
    return records


BASE = ['suite','users','load','mbps','group_ms']
SIZES = ['f_kib','relay_kib']


def paired(records):
    """Match changes within jobs, holding the other buffer fixed."""
    results = []
    for keys, trials in sorted(group(records,BASE).items()):
        for knob in (SIZES if keys[0]=='relay' else ['f_kib']):
            other = next(k for k in SIZES if k!=knob)
            for (fixed,), block in sorted(group(trials,[other]).items()):
                low,high = sorted(set(x[knob] for x in block))
                pairs = []
                for (rep,), pair in sorted(group(block,['rep']).items()):
                    a,b = sorted(pair,key=lambda row:row[knob])
                    require((a[knob],b[knob])==(low,high) and a['sent']==b['sent'],'paired sizes')
                    pairs.append((a,b))
                require(len(pairs)==soak.REPEATS,'replications')
                row = dict(zip(BASE,keys),changed=knob,from_kib=low,to_kib=high,fixed_kib=fixed,
                           wins=sum(b['got']>a['got'] for a,b in pairs),
                           ties=sum(b['got']==a['got'] for a,b in pairs),
                           losses=sum(b['got']<a['got'] for a,b in pairs))
                for k in ('miss_pct','forward','listener','relay','reader','client_other','late',*MEDIANS):
                    row['delta_'+k] = mid(b[k]-a[k] for a,b in pairs if None not in (a[k],b[k]))
                results.append(row)
    return results


def prior(summary):
    previous = ROOT/'docs/benchmarks/phase6-4/summary.csv'
    with previous.open(encoding='utf8') as f:
        grid = [r for r in csv.DictReader(f) if r['suite']=='grid' and r['arm'] in ('control','f512')]
    output = []
    for r in summary:
        if r['relay_kib']!=208:
            continue
        for old in grid:
            if (old['path']==('front' if r['suite']=='relay' else 'forward') and
                    int(old['users'])==r['users'] and int(old['f_kib'])==r['f_kib'] and
                    old['load']==r['load'] and float(old['mbps'])==r['mbps'] and
                    int(old['group_ms'])==r['group_ms']):
                record = {k:r[k] for k in BASE+SIZES}
                for a,b in [('miss_pct','miss_pct'),('delay95','p95'),('delay99','p99'),
                            ('jitter95','jitter95'),('cpu','cpu')]:
                    record['p64_'+b] = old[a]
                    record['p65_'+b] = r[b]
                output.append(record)
    return output


def analyze(collection):
    windows,cycles,memory,images,client_limits = [],[],[],set(),set()
    for key,(docs,audit) in collection.items():
        rec,series,usage,client,limits = validate(key,docs,audit)
        print(key, len(rec),'offers',sum(w['sent'] for w in rec),'frames',limits,'client transport')
        windows.extend(rec)
        cycles.extend(series)
        memory.extend(usage)
        images.add(client)
        client_limits.add(limits)
    require(len(images)==len(client_limits)==1,'different client build or QUIC receive budget')
    keys = BASE+SIZES
    records = fold(windows,keys+['rep'])
    summary = fold(records,keys,True)
    paired_rows = paired(records)
    history = prior(summary)
    require((len(windows),len(cycles),len(memory),len(records),len(summary),len(paired_rows),len(history))
            == (3392,320,32,800,200,164,76),'coverage')
    print('Client',images.pop(),'samples',sum(x['samples'] for x in memory))
    return {'soak-windows':[r for r in windows if r['suite']=='soak'],
            'relay-windows':[r for r in windows if r['suite']=='relay'],
            'cycles':cycles,'memory':memory,'summary':summary,'paired':paired_rows,
            'per-runner':records,'historical':history}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--archive',action='store_true')
    args = parser.parse_args()
    payload, collection = {}, {}
    for key in RUNS:
        source = CACHE if args.archive else OUT
        audit = json.loads((source/(key+'-audit.json')).read_bytes())
        if args.archive:
            docs = json.loads((source/(key+'.json')).read_bytes())
            # Preserve member key order to check the original CI JSON SHA-256 offline.
            raw = json.dumps(docs,separators=(',',':'),allow_nan=False).encode()
            payload[key+'.json.gz'] = gzip.compress(raw,mtime=0)
        else:
            payload[key+'.json.gz'] = (source/(key+'.json.gz')).read_bytes()
            docs = json.loads(gzip.decompress(payload[key+'.json.gz']))
        for name,d in docs.items():
            digest = hashlib.sha256((json.dumps(d,separators=(',',':'),allow_nan=False)+'\n').encode())
            require(digest.hexdigest()==audit['files'][name]['json_sha256'],name+' raw JSON digest')
        collection[key] = docs,audit
        payload[key+'-audit.json'] = (json.dumps(audit,indent=2)+'\n').encode()
    for name,rows in analyze(collection).items():
        payload[name+'.csv'] = csv_bytes(rows)
    payload['SHA256SUMS'] = ''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n'
                                   for name,data in sorted(payload.items())).encode()
    if args.archive:
        OUT.mkdir(parents=True,exist_ok=True)
        for name,data in payload.items():
            (OUT/name).write_bytes(data)
    else:
        for name,data in payload.items():
            stored = (OUT/name).read_bytes()
            if not name.endswith('.gz'):
                stored = stored.replace(b'\r\n',b'\n')
            require(data==stored,name+' mismatch')
    print('All Phase 6.5 checks passed')


if __name__=='__main__':
    main()
