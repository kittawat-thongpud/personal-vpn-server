"""Audit and summarize the hosted Phase 6.6 trial, without networking."""
import argparse
import gzip
import hashlib
import json
import re
from itertools import combinations
from statistics import median

from phase1_report import require
from phase6_results import CORE, ROOT, IMAGES, csv_bytes, mid
from phase65_results import FIELDS, MIB, ROLES, budgets, group
from phase66_evidence import CACHE, RUN, SHA
from phase66_plan import ARMS, COOLDOWN, HZ, ORDERS, SECONDS, STEPS, WAVES, jobs, schedule

OUT=ROOT/'docs/benchmarks/phase6-6'
CLIENT='70504c5c276140beba065ba1e0289debe4afce70c7894fc63a05be81e429c189'
STAGING='dd7dcb20db0ba3cffad275aee6d15d3a4f19c755aa274150faca0cda20196c11'
COUNTS=['sent','got','by100','by150','by200']
TIMES=['p50','p95','p99','jitter95','wire99','dispatch99']
RATES=['on100','on150','on200','missing_pct']


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_score(s,expected):
    require(s['sent']==expected and 0<=s['by100']<=s['by150']<=s['by200']<=s['got']<=expected,
            'deadline coverage')
    require(0<=s['jit_n']<=s['got'] and (s['jitter95'] is None)==(s['jit_n']==0),'jitter')
    if s['got']:
        require(0<=s['p50']<=s['p95']<=s['p99'],'percentile order')
    else:
        require(s['p50'] is s['p95'] is s['p99'] is None,'empty distribution')


def rates(s):
    n=s['sent']
    return {**{'on'+t:100*s['by'+t]/n for t in ('100','150','200')},
            'missing_pct':100*(n-s['got'])/n}


def metric(ident,role,record,expected):
    rt=role!='bulk'
    value=record['deadline'] if rt else record
    verify_score(value,expected)
    if rt:
        verify_score(record['wire'],expected)
        require(record['wire']['got']==value['got'] and record['dispatch']['n']==expected and
                all(value[k]<=record['wire'][k] for k in COUNTS[2:]),'sender timing')
    return dict(ident,role=role,**value,**rates(value),
                wire99=record['wire']['p99'] if rt else value['p99'],
                dispatch99=record['dispatch']['p99'] if rt else None)


def validate_offer(row,case,ident,n,seconds,metrics,offers):
    load,rate,batch,hot=case
    width=5 if load=='pulse' else (1 if hot else n)
    require((row['load'],row['mbps'],row['group_ms'],row['bulk_accounts'],row['seconds'])==
            (load,rate,batch,width,seconds),'offer shape')
    require(len(row['echo'])==seconds and len(row['post'])==n and
            set(row['drops'])==ROLES and min(row['drops'].values())>=0 and
            set(row['queues'])=={'ifb0','ifb1','lo'} and
            all(a>0 and b>=0 for a,b in row['queues'].values()),'kernel accounting')
    detail=dict(ident,load=load)
    sent=round(rate*seconds*125)
    if sent:
        metrics.append(metric(detail,'bulk',row['bulk'],sent))
    else:
        verify_score(row['bulk'],0)
    metrics.append(metric(detail,'shared',row['shared'],seconds*HZ))
    require(('peer' in row)==(n>1),'peer coverage')
    if n>1:
        metrics.append(metric(detail,'peer',row['peer'],seconds*HZ))
    offers.append(dict(detail,mbps=rate,group_ms=batch,bulk_accounts=width,
                       **row['drops'],qdisc=sum(b for _,b in row['queues'].values()),
                       copies=row['copies'],cpu=row['server_cpu'],peak_mib=row['peak_mib'],
                       tcp=sum(t is not None for t in row['echo']),tcp_n=seconds,
                       post=sum(t is not None for t in row['post']),post_n=n))


def resources(doc,ident):
    samples=[dict(zip(FIELDS,x,strict=True)) for x in doc['samples']]
    intervals=[b['t_s']-a['t_s'] for a,b in zip(samples,samples[1:])]
    require(min(intervals)>0 and samples[0]['t_s']<2 and doc['elapsed']-samples[-1]['t_s']<2
            and doc['elapsed']-doc['closed']>=COOLDOWN-.01,'sample duration')
    require(all(0<s['cgroup_bytes']<=doc['peak'] and s['hy_rss_pages']>0 and
                -3<=s['epoch']<WAVES*len(STEPS) for s in samples),'sample range')
    require(all(a['hy_ticks']<=b['hy_ticks'] and a['cgroup_us']<=b['cgroup_us']
                for a,b in zip(samples,samples[1:])),'server continuity')
    events=doc['events']
    stages=[]
    for s in samples:
        for key in ['cgroup','anon','sock','file']:
            s[key]=s[key+'_bytes']/MIB
        for key in ['hy_rss','clients_rss']:
            s[key]=s[key+'_pages']*doc['page_bytes']/MIB
    fields=['cgroup','anon','sock','file','hy_rss','clients_rss','hy_fds']
    for i in range(WAVES*len(STEPS)):
        subset=[s for s in samples if s['epoch']==i]
        require(len(subset)>=1,'missing join or leave')
        r=dict(ident,wave=1+i//len(STEPS),stage=STEPS[i%len(STEPS)],samples=len(subset),
               mid_s=median(s['t_s'] for s in subset))
        for key in fields:
            r[key]=median(s[key] for s in subset)
            r[key+'_max']=max(s[key] for s in subset)
        stages.append(r)
    cool=[s for s in samples if s['epoch']==-3]
    require(len(cool)>=COOLDOWN-2 and all(s['clients_rss']==0 for s in cool),'client shutdown')
    out=dict(ident,samples=len(samples),max_gap_s=max(intervals),elapsed_s=doc['elapsed'],
             peak_mib=doc['peak']/MIB,oom=events['oom'],kills=events['oom_kill'],
             high=events['high'],limit=events['max'])
    for key in fields:
        out[key+'_first']=stages[0][key]
        for stage in ['full','rest']:
            g=[s for s in stages if s['stage']==stage]
            early=median(s[key] for s in g[:2])
            late=median(s[key] for s in g[-2:])
            tag=key+'_'+stage
            out[tag+'_early']=early
            out[tag+'_late']=late
            out[tag+'_change']=late-early
            out[tag+'_max']=max(s[key+'_max'] for s in g)
        out[key+'_cool']=median(s[key] for s in cool[-30:])
    return stages,out


def trial(name,d):
    suite,n,r=name.split('-')
    n,rep=int(n),int(r)
    require(d['mode']==name and d['sha']==SHA,'measurement identity')
    metrics,offers,stages,sessions,joins=[],[],[],[],[]
    for a,arm in zip(d['arms'],ORDERS[rep],strict=True):
        require(a['sha']==SHA and a['mode']==name and a['images']==[IMAGES[0],STAGING] and
                a['engine']=='singbox' and a['client_sha']==CLIENT and a['core']==CORE and
                a['cpu']==d['arms'][0]['cpu'] and a['cpu_count']==1 and a['cap_mib']==1024 and
                a['tcp']=='bbr' and a['root']=='fq_codel' and a['base_bytes']==208*1024 and
                a['delay_us']==56300 and a['columns']==FIELDS and
                a['users']==n and a['arm']==arm,'binary, order or lab controls')
        f=ARMS[arm]
        ident=dict(suite=suite,users=n,rep=rep,f_kib=f)
        if suite=='rt':
            budgets(a['rb'],n,f,208)
            for row,case in zip(a['rows'],schedule(rep),strict=True):
                validate_offer(row,case,dict(ident,wave=0),n,SECONDS,metrics,offers)
            require(all(a['lifetime'][k]>=sum(x['drops'][k] for x in a['rows']) for k in ROLES),
                    'socket lifetime totals')
        else:
            samples,summary=resources(a,ident)
            stages.extend(samples)
            sessions.append(summary)
            require(len(a['rows'])==WAVES,'number of waves')
            for wave,row in enumerate(a['rows'],1):
                budgets(row['rb'],45,f,208)
                require(row['wave']==wave and len(row['join_ms'])==3 and
                        min(row['join_ms'])>0,'join coverage')
                key=dict(ident,wave=wave)
                joins.append(dict(key,**dict(zip(['to5','to20','to45'],row['join_ms']))))
                validate_offer(row['pulse'],('pulse',56.5,140,False),key,44,6,metrics,offers)
                for stage,probe in zip(STEPS,row['stages'],strict=True):
                    require(stage==probe['stage'] and probe['deadline']['sent']>0,'stage coverage')
                    metrics.append(metric(dict(key,load=stage),'sentinel',probe,probe['deadline']['sent']))
    return metrics,offers,stages,sessions,joins


KEYS=['suite','users','load','role']


def fold(rows,keys):
    result=[]
    for key,items in sorted(group(rows,keys).items()):
        r=dict(zip(keys,key))
        r.update({k:sum(x[k] for x in items) for k in COUNTS})
        r.update(rates(r))
        r.update({k:mid(x[k] for x in items) for k in TIMES})
        result.append(r)
    return result


def compare(records):
    result=[]
    for key,g in sorted(group(records,KEYS).items()):
        for lo,hi in combinations(sorted(ARMS.values()),2):
            pairs=[]
            for _,items in sorted(group(g,['rep']).items()):
                index={x['f_kib']:x for x in items}
                require(len(items)==len(index)==3,'paired coverage')
                pairs.append((index[lo],index[hi]))
            require(len(pairs)==6,'independent replicates')
            r=dict(zip(KEYS,key),from_kib=lo,to_kib=hi)
            for k in RATES+TIMES:
                delta=[b[k]-a[k] for a,b in pairs if None not in (a[k],b[k])]
                r[k+'_delta']=mid(delta)
                if k in ('on100','on150','on200','p99'):
                    r[k+'_better']=sum((v<0 if k=='p99' else v>0) for v in delta)
                    r[k+'_tied']=delta.count(0)
                    r[k+'_worse']=len(delta)-r[k+'_better']-r[k+'_tied']
            result.append(r)
    return result


def pooled(metrics):
    """Disjoint schedules within each stream class. Avoid mixing RT and payload."""
    labeled=[]
    for row in metrics:
        r=dict(row)
        if r['suite']=='rt':
            if r['load']=='idle':
                label='idle'
            elif r['role']=='bulk':
                label='payload'
            elif r['role']=='peer' and r['load'].startswith('hot'):
                label='quiet_peer'
            else:
                label='with_bulk'
        elif r['role']=='sentinel':
            label=next(t for t in ('join','leave','base','full','rest') if r['load'].startswith(t))
        else:
            label='pulse_'+r['role']
        labeled.append(dict(r,category=label))
    result=[]
    for keys,items in sorted(group(labeled,['suite','category','f_kib']).items()):
        buckets=group(items,['users','rep'])
        counts={k:sum(r[k] for r in items) for k in COUNTS}
        points=[rates({k:sum(r[k] for r in b) for k in COUNTS}) for b in buckets.values()]
        out=dict(zip(['suite','category','f_kib'],keys),vms=len(points),**counts,**rates(counts))
        for k in RATES:
            out[k+'_min']=min(x[k] for x in points)
            out[k+'_max']=max(x[k] for x in points)
        for k in TIMES:
            out[k+'_window_median']=mid(r[k] for r in items)
        result.append(out)
    per_vm=fold(labeled,['suite','category','users','rep','f_kib'])
    matched=[]
    for (suite,label),block in sorted(group(per_vm,['suite','category']).items()):
        for lo,hi in combinations(sorted(ARMS.values()),2):
            row=dict(suite=suite,category=label,from_kib=lo,to_kib=hi)
            by_vm=group(block,['users','rep'])
            row['pairs']=len(by_vm)
            for k in RATES:
                differences=[]
                for g in by_vm.values():
                    values={r['f_kib']:r[k] for r in g}
                    require(len(values)==len(g)==3,'missing profile')
                    differences.append(values[hi]-values[lo])
                row[k+'_delta']=median(differences)
                row[k+'_better']=sum((x<0 if k=='missing_pct' else x>0) for x in differences)
                row[k+'_ties']=differences.count(0)
                row[k+'_worse']=len(differences)-row[k+'_better']-row[k+'_ties']
            matched.append(row)
    return result,matched


def analyze(docs,audit):
    require(set(docs)==set(audit['files'])==set(jobs()) and
            audit['run']==RUN and audit['sha']==SHA,'whole matrix')
    for key in ('zip_sha256','json_sha256','artifact','job'):
        require(len({v[key] for v in audit['files'].values()})==len(docs),'reused artifact')
    metrics,offers,stages,sessions,joins=[],[],[],[],[]
    for name,d in sorted(docs.items()):
        raw=json.dumps(d,separators=(',',':'),allow_nan=False)
        require(digest((raw+'\n').encode())==audit['files'][name]['json_sha256'],'original JSON')
        require(not re.search('private.key|uuid|password|secret|token|bearer|://',raw,re.I),'unsafe data')
        for out,rows in zip((metrics,offers,stages,sessions,joins),trial(name,d),strict=True):
            out.extend(rows)
    records=fold(metrics,KEYS+['f_kib','rep'])
    overview=fold(records,KEYS+['f_kib'])
    pairs=compare(records)
    require((len(offers),len(stages),len(sessions),len(joins))==(756,972,18,108),'incomplete matrix')
    print(len(offers),'offers,',len(metrics),'frame distributions,',len(stages),'churn stages,',
          sum(s['samples'] for s in sessions),'RAM samples')
    pools,matched=pooled(metrics)
    return {'windows':metrics,'offers':offers,'stages':stages,'memory':sessions,'joins':joins,
            'per-runner':records,'summary':overview,'paired':pairs,'pooled':pools,
            'pooled-pairs':matched}


def main():
    arg=argparse.ArgumentParser()
    arg.add_argument('--archive',action='store_true')
    archive=arg.parse_args().archive
    folder=CACHE if archive else OUT
    audit=json.loads((folder/'audit.json').read_bytes())
    if archive:
        docs=json.loads((CACHE/'measurements.json').read_bytes())
        raw=gzip.compress(json.dumps(docs,separators=(',',':'),allow_nan=False).encode(),mtime=0)
    else:
        raw=(OUT/'measurements.json.gz').read_bytes()
        docs=json.loads(gzip.decompress(raw))
    data={'measurements.json.gz':raw,'audit.json':(json.dumps(audit,indent=2)+'\n').encode()}
    for name,rows in analyze(docs,audit).items():
        data[name+'.csv']=csv_bytes(rows)
    data['SHA256SUMS']=''.join(digest(v)+'  '+k+'\n' for k,v in sorted(data.items())).encode()
    if archive:
        OUT.mkdir(parents=True,exist_ok=True)
    for filename,payload in data.items():
        if archive:
            (OUT/filename).write_bytes(payload)
        else:
            old=(OUT/filename).read_bytes()
            if not filename.endswith('.gz'):
                old=old.replace(b'\r\n',b'\n')
            require(payload==old,filename+' changed')
    print('Phase 6.6 archive verified')


if __name__=='__main__':
    main()
