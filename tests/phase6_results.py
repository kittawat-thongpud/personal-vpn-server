"""Phase 6.4 offline checks and paired, per-load summaries (standard library)."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import re
from collections import defaultdict
from pathlib import Path
from statistics import median

from phase1_report import q, require
from phase4_report import CORE
from phase64_matrix import ARMS, SIZES, schedule
from phase6_busy_plan import N, SECONDS, plan
from phase6_evidence import CACHE, RUNS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs/benchmarks/phase6-4'
IMAGES = ['907ba8c9693edb104b20582681fb7dc15639d5b64a9cbb616a7b539190a86691',
          'c2454f78c5231552f5ddd3c548c24178b41b839c6c81dab0f2df0665f9fd8482']


def mid(series):
    ok = [v for v in series if v is not None]
    return median(ok) if ok else None


def metrics(doc, role, users, rep, mixed):
    n = 1 if mixed else users
    duration = SECONDS if mixed else 6
    for row in doc['rows']:
        label = doc['mode'] + '/' + row['arm'] + '/' + row['load']
        f, l = SIZES[row['arm']]
        require((row['forward_rb'], row['listener_rb'], row['size']) == (1024*f, 1024*l, 1024*f),
                label + ' effective receive budget')
        sent, counts = row['offered'], row['counts']
        got = sum(counts)
        require(row['n'] == len(counts) == n and row['seconds'] == duration and
                len(row['echo']) == duration and sent == round(row['rate'] * duration * 1e6 / 8000)
                and duration * 1000 - max(100, row['batch'] + 80) <= row['sent_span_ms'] <= duration * 1000 + 100,
                label + ' offer')
        require(all(0 <= v <= len(range(i, sent, n)) for i, v in enumerate(counts)) and
                row['wire_ms']['n'] == got and 0 <= row['jitter_ms']['n'] <= got and
                row['duplicates'] >= 0, label + ' sequence totals')
        for s in (row['wire_ms'], row['jitter_ms']):
            if s['n']:
                require(0 <= s['p50'] <= s['p95'] <= s['p99'] <= s['max'], label + ' timing')
        drops = row['all_drops'] if mixed else row['drops']
        require(all(drops[k] >= v >= 0 for k, v in row['drops'].items()) and
                set(row['queues']) == {'lo','ifb0','ifb1'} and
                all(p > 0 and d >= 0 for p, d in row['queues'].values()), label + ' counters')
        observed = row['observer']
        for group, key, num in [('listener', 'vpn', 1), ('forward', 'forward', users)]:
            g = observed[group]
            require(g['open'] == g['matched'] == num and g['drops'] == drops[key] and
                    g['rb_min'] == g['rb_max'] == row[group + '_rb'], label + ' socket attribution')
        require(0 < row['mem_max'] <= 1024 and row['server_cpu'] >= 0, label + ' cgroup')
        if mixed:
            require(len(row['peers']) == N-1 and all(0 < len(p) <= duration-1 and
                    (len(p) == duration-1 or p[-1] is None) and None not in p[:-1]
                    for p in row['peers']), label + ' peer slots')
            post = [row['busy_post_ms']]
            streams = row['peers']
        else:
            post = row['post_ms']
            require(len(post) == users, label + ' post-burst')
            streams = []
        peers = [t for p in streams for t in p if t is not None]
        tcp = [t for t in row['echo'] if t is not None]
        replies = [t for t in post if t is not None]
        require(all(t >= 0 for t in peers + tcp + replies), label + ' RTT')
        yield dict(suite='busy' if mixed else 'grid', path=role, users=users,
                   load=row['load'], mbps=row['rate'], group_ms=row['batch'], arm=row['arm'],
                   f_kib=f, l_kib=l, rep=rep, seconds=duration, sent=sent, got=got,
                   missing=sent-got, miss_pct=100*(sent-got)/sent,
                   goodput_mbps=got*.008/duration, copies=row['duplicates'],
                   worst_delivery_pct=100*min(v/len(range(i,sent,n)) for i,v in enumerate(counts)),
                   f_drops=drops['forward'], busy_f_drops=row['drops']['forward'] if mixed else None,
                   l_drops=drops['vpn'], relay_drops=drops['relay'], reader_drops=drops['readers'],
                   q_drops=sum(d for _, d in row['queues'].values()),
                   delay50=row['wire_ms'].get('p50'), delay95=row['wire_ms'].get('p95'),
                   delay99=row['wire_ms'].get('p99'), pairs=row['jitter_ms']['n'],
                   jitter50=row['jitter_ms'].get('p50'), jitter95=row['jitter_ms'].get('p95'),
                   jitter99=row['jitter_ms'].get('p99'), tcp_ok=len(tcp), tcp_n=duration,
                   tcp95=q(tcp), tcp99=q(tcp,99), post_ok=len(replies), post_n=len(post),
                   post95=q(replies), peer_ok=len(peers), peer_n=len(streams)*(duration-1),
                   peer_timeout=sum(None in s for s in streams),
                   peer_skip=sum(duration-1-len(s) for s in streams),
                   peer95=q(peers), peer99=q(peers,99), cpu=row['server_cpu'],
                   mem_max=row['mem_max'], fd=row['fd'], untracked=observed['untracked'],
                   resets=observed['resets'])


def validate(key, docs, audit):
    run, sha, _, names = RUNS[key]
    require(audit['sha'] == sha and audit['run'] == run and
            set(docs) == set(names) == set(audit['files']), key + ' manifest')
    require(all(re.fullmatch('[0-9a-f]{64}', a['zip_sha256']) for a in audit['files'].values())
            and all(len({a[k] for a in audit['files'].values()}) == len(names)
                    for k in ('job','artifact')), key + ' evidence')
    rows = []
    for name in names:
        d = docs[name]
        require(d['mode'] == name and d['sha'] == sha and d['images'] == IMAGES and
                d['cap_mib'] == 1024 and d['cpu_count'] == 1 and d['base_bytes'] == 212992 and
                d['tcp'] == 'bbr' and d['root'] == 'fq_codel' and d['delay_us'] == 56300 and
                d['engine'] == 'singbox' and d['core'] == CORE, name + ' lab identity')
        scan = json.dumps(dict(d, cpu=d['cpu'].replace(' @ ', ' ')), allow_nan=False)
        require(not re.search(r'private.key|uuid|password|secret|token|bearer|://|@', scan, re.I),
                name + ' unexpected fields')
        if key == 'busy':
            _, role, r = name.split('-')
            users = N
            order = plan(name)
        else:
            role, count, r = name.split('-')
            users = int(count)
            order = schedule(role, int(r))
        require([((m['load'], m['rate'], m['batch']), m['arm']) for m in d['rows']] == list(order),
                name + ' position or load')
        rows.extend(metrics(d, role, users, int(r), key == 'busy'))
    require(len(rows) == (208 if key == 'busy' else 2080), key + ' missing window')
    return rows


DIMS = ('suite','path','users','load','mbps','group_ms')
SUM = ('sent','got','missing','copies','f_drops','l_drops','reader_drops','relay_drops',
       'q_drops','pairs','tcp_ok','tcp_n','post_ok','post_n','peer_ok','peer_n',
       'peer_timeout','peer_skip','untracked','resets')
MED = ('delay50','delay95','delay99','jitter50','jitter95','jitter99','tcp95','tcp99',
       'post95','peer95','peer99','cpu','mem_max')


def aggregate(rows):
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        groups[tuple(row[k] for k in DIMS)][row['arm']].append(row)
    require(len(groups) == 88, 'group coverage')
    totals, pairs = [], []
    for dims, arms in sorted(groups.items()):
        role = dims[1]
        require(set(arms) == set(ARMS[role]), 'arm coverage')
        for arm in ARMS[role]:
            trials = sorted(arms[arm], key=lambda x: x['rep'])
            require([t['rep'] for t in trials] == list(range(len(arms))), 'repeat coverage')
            ident = dict(zip(DIMS,dims), arm=arm, f_kib=SIZES[arm][0], l_kib=SIZES[arm][1])
            a = dict(ident, repeats=len(trials))
            a.update({k:sum(t[k] for t in trials) for k in SUM})
            a.update({k:mid(t[k] for t in trials) for k in MED})
            a.update(miss_pct=100*a['missing']/a['sent'], goodput_mbps=a['got']*.008/sum(t['seconds'] for t in trials),
                     worst_delivery_pct=min(t['worst_delivery_pct'] for t in trials),
                     highest_mib=max(t['mem_max'] for t in trials), max_window_cpu=max(t['cpu'] for t in trials),
                     best_miss_pct=min(t['miss_pct'] for t in trials), worst_miss_pct=max(t['miss_pct'] for t in trials),
                     no_drop_windows=sum(t['missing']==0 for t in trials))
            totals.append(a)
            for ref in ('stock', 'control', 'f512' if role == 'forward' else 'l512'):
                if arm == ref:
                    continue
                paired = list(zip(trials, sorted(arms[ref], key=lambda x:x['rep'])))
                def change(field):
                    return mid(t[field] - baseline[field] for t, baseline in paired
                               if None not in (t[field], baseline[field]))
                pairs.append(dict(ident, reference=ref, repeats=len(paired),
                                  wins=sum(t['got'] > b['got'] for t,b in paired),
                                  losses=sum(t['got'] < b['got'] for t,b in paired),
                                  tied=sum(t['got'] == b['got'] for t,b in paired),
                                  **{'delta_' + field:change(field) for field in
                                     ('miss_pct','f_drops','l_drops','goodput_mbps') + MED}))
    return totals, pairs


def csv_bytes(rows):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({k:round(x,6) if isinstance(x,float) else x for k,x in row.items()})
    return stream.getvalue().encode()


def previous_runs(totals):
    """Keep the 37 historical offers separate, including repeated crossed controls."""
    path = ROOT / 'docs/benchmarks/phase5-103/udp-summary.csv'
    grouped = defaultdict(dict)
    with path.open(encoding='utf8') as src:
        for item in csv.DictReader(src):
            key = (item['path'], int(item['accounts']), item['load'],
                   float(item['mbps']), int(item['group_ms']))
            grouped[key][item['arm']] = item
    require(len(grouped) == 37, 'historical matrix')
    rows = []
    for (path, n, label, rate, grouping), old in sorted(grouped.items()):
        role = 'front' if path == 'front' else 'forward'
        variant = 'listener' if role == 'front' else 'forward'
        match = {r['arm']:r for r in totals if r['suite']=='grid' and r['path']==role
                 and r['users']==n and r['mbps']==rate and r['group_ms']==grouping}
        require(len(match) == len(ARMS[role]), 'prior offer mismatch')
        row = dict(path=path, users=n, old_load=label, load=match['stock']['load'],
                   mbps=rate, group_ms=grouping, variant=variant)
        for metric, prev in [('miss_pct','miss'), ('delay95','delay'), ('jitter95','variation'),
                             ('cpu','cpu'), ('highest_mib','memory')]:
            for k, prefix in [('phase4','p4'), ('stock','p5_stock'), (variant,'p5_variant')]:
                row[prefix+'_'+metric] = float(old[k][prev]) if old[k][prev] else None
            for k in ARMS[role]:
                row['p64_'+k+'_'+metric] = match[k][metric]
        rows.append(row)
    columns = dict.fromkeys(k for r in rows for k in r)
    return [{k:row.get(k) for k in columns} for row in rows]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--archive', action='store_true', help='import verified CI measurements from .cache')
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    out = args.out
    series, payload = [], {}
    for key in RUNS:
        if args.archive:
            docs = json.loads((CACHE / (key + '.json')).read_bytes())
            audit = json.loads((CACHE / (key + '-audit.json')).read_bytes())
        else:
            docs = json.loads(gzip.decompress((out / (key + '.json.gz')).read_bytes()))
            audit = json.loads((out / (key + '-audit.json')).read_bytes())
        block = validate(key, docs, audit)
        series.extend(block)
        print(key, len(docs), 'jobs,', len(block), 'windows,', sum(t['sent'] for t in block), 'offered')
        payload[key+'-audit.json'] = (json.dumps(audit, indent=2)+'\n').encode()
        if args.archive:
            data = json.dumps(docs, sort_keys=True, separators=(',',':'), allow_nan=False).encode()
            payload[key+'.json.gz'] = gzip.compress(data, mtime=0)
        else:
            payload[key+'.json.gz'] = (out/(key+'.json.gz')).read_bytes()
    totals, paired = aggregate(series)
    require(len(totals) == 440 and len(paired) == 1056, 'expected coverage')
    for name, data in [('windows', series), ('summary', totals), ('paired', paired),
                       ('historical', previous_runs(totals))]:
        payload[name+'.csv'] = csv_bytes(data)
    payload['SHA256SUMS'] = ''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n'
                                   for name, data in sorted(payload.items())).encode()
    if args.archive:
        out.mkdir(parents=True, exist_ok=True)
        for name, data in payload.items():
            (out / name).write_bytes(data)
    else:
        for name, data in payload.items():
            stored = (out / name).read_bytes()
            if not name.endswith('.gz'):
                stored = stored.replace(b'\r\n', b'\n')
            require(stored == data, name + ' mismatch')
    print(len(totals), 'groups,', len(paired), 'paired comparisons')


if __name__ == '__main__':
    main()
