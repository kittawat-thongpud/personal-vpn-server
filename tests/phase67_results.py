"""Recompute the Phase 6.7 evidence offline using only the standard library."""
import argparse
import gzip
import json
import re
from itertools import combinations
from statistics import median

from phase1_report import require
from phase6_results import CORE, ROOT, IMAGES, csv_bytes, mid
from phase65_results import FIELDS, MIB, ROLES, group
from phase66_plan import STEPS,HZ
from phase66_results import CLIENT, digest, metric, rates, verify_score, COUNTS, TIMES, RATES
from phase67_evidence import CACHE, RUN, SHA
from phase67_plan import PROFILES, ORDERS, USERS, WAVES, COOL, FOLLOW, jobs, plan, loads

OUT=ROOT/'docs/benchmarks/phase6-7'
STAGING='2a6f512510ca44f2655b2203cb043affbad2534d2d7c4ec9888c1096c0aeaa36'
MEM='alloc inuse idle released heap_sys objects stack sys total_alloc gc forced pause_ns goroutines'.split()
HEAP_FIELDS=MEM+['retained_idle','committed','inuse_slack']
OS_FIELDS=['cgroup','anon','sock','file','rss','fds']
POINTS=[('start',0,2),('rest1',1,4),('rest2',11,14),('rest3',21,24),
        ('closed',1,11),('idle90',60,90),('idle180',150,180),('idle300',270,300),
        ('idle600',570,600),('idle720',690,720),('gc',10,29),('free',10,29)]


def controls(a,name,arm,n):
    f,rate=PROFILES[arm]
    require(a['sha']==SHA and a['mode']==name and a['images']==[IMAGES[0],STAGING] and
            a['engine']=='singbox' and a['client_sha']==CLIENT and a['core']==CORE and
            a['cpu_count']==1 and a['cap_mib']==1024 and a['tcp']=='bbr' and
            a['root']=='fq_codel' and a['base_bytes']==208*1024 and a['delay_us']==56300 and
            a['users']==n and a['arm']==arm and a['rate']==rate and a['mem_columns']==MEM and
            a['columns']==FIELDS,'arm configuration')
    ticks=a['runtime']
    require(len(ticks)>10 and all(x['paced']==bool(rate) for x in ticks) and
            all(b['at']>x['at'] and all(b[k]>=x[k] for k in ['packets','waits','bytes','wait_ns'])
                for x,b in zip(ticks,ticks[1:])),'runtime continuity')
    end=ticks[-1]
    require(end['packets']>0 and (end['waits']>0)==bool(rate) and
            (end['wait_ns']>0)==bool(rate),'pacing active')
    return dict(arm=arm,f_kib=f,mbps=rate,users=n)


def check_sizes(rb,arm,n,extra):
    k=n+extra
    require(rb==dict(listener=[416*1024],forward=[PROFILES[arm][0]*1024]*k,reader=[208*1024]*(k*2),
                     relay=[208*1024]*k,client_other=[416*1024]*n),'effective socket sizes')


def verify_window(row,ident,width,seconds,count,probes,rt,windows,churn=False):
    require(set(row['drops'])==ROLES and min(row['drops'].values())>=0 and
            set(row['queues'])=={'ifb0','ifb1','lo'} and
            all(x>0 and y>=0 for x,y in row['queues'].values()),'kernel counters')
    tcp=row['echo' if churn else 'tcp']
    require(len(tcp)==seconds and len(row['post'])==probes and row['copies']>=0,'probes')
    if count:
        rt.append(metric(ident,'bulk',row['bulk'],count))
    else:
        verify_score(row['bulk'],0)
    if churn:
        for role in ['shared','peer']:
            rt.append(metric(ident,role,row[role],seconds*HZ))
    else:
        roles={'shared','sibling'}|({'other'} if ident['users']>1 else set())
        require(set(row['rt'])==roles and row['bulk_dispatch']['n']==count,'interactive roles')
        for role in sorted(roles):
            rt.append(metric(ident,role,row['rt'][role],seconds*HZ))
    windows.append(dict(ident,seconds=seconds,bulk_accounts=width,offered=count,
                   copies=row['copies'],**row['drops'],qdisc=sum(x[1] for x in row['queues'].values()),
                   bulk_dispatch_p99_ms=row.get('bulk_dispatch',{}).get('p99'),
                   tcp_n=len(tcp),tcp_ok=sum(x is not None for x in tcp),
                   post_n=probes,post_ok=sum(x is not None for x in row['post']),
                   cpu=row['server_cpu'],peak_mib=row['peak_mib']))


def heap_stats(a,ident):
    vals=[]
    for r in a['runtime']:
        x=dict(zip(MEM,r['mem'],strict=True))
        require(x['idle']>=x['released']>=0 and x['heap_sys']==x['idle']+x['inuse']
                and x['inuse']>=x['alloc']>=0,'heap breakdown')
        for k in ('alloc','inuse','idle','released','heap_sys','stack','sys','total_alloc'):
            x[k]/=MIB
        x.update(t=r['at'],stage=r['stage'],retained_idle=x['idle']-x['released'],
                 committed=x['sys']-x['released'],inuse_slack=x['inuse']-x['alloc'])
        vals.append(x)
    close=a['closed']
    require(a['gc_request']>=close+COOL-.01 and a['free_request']>=a['gc_request']+FOLLOW-.01
            and a['elapsed']>=a['free_request']+FOLLOW-.01,'short follow-up')
    require(vals[0]['stage']==0 and vals[-1]['stage']==2 and all(
        x['stage']<=y['stage'] and x['total_alloc']<=y['total_alloc'] and x['gc']<=y['gc']
        for x,y in zip(vals,vals[1:])),'heap continuity')
    for x in vals:
        require(x['forced']==x['stage'] and (not x['stage'] or x['t']>=a['gc_request']-.1) and
                (x['stage']!=2 or x['t']>=a['free_request']-.1),'forced collection isolation')
    samples=[]
    for v in a['samples']:
        r=dict(zip(FIELDS,v,strict=True))
        require(0<r['cgroup_bytes']<=a['peak'] and r['hy_rss_pages']>0 and
                (r['epoch']>-3 or r['clients_rss_pages']==0),'resource sample')
        x={k:r[k+'_bytes']/MIB for k in OS_FIELDS[:4]}
        x.update(t=r['t_s'],epoch=r['epoch'],rss=r['hy_rss_pages']*a['page_bytes']/MIB,fds=r['hy_fds'])
        samples.append(x)
    require(all(y['t']>x['t'] for x,y in zip(samples,samples[1:])) and
            samples[0]['t']<2 and a['elapsed']-samples[-1]['t']<2,'OS sample continuity')
    natural=[x for x in vals if close<=x['t']<close+COOL]
    require(natural and all(x['stage']==0 for x in natural),'natural interval')
    idle=[x for x in samples if close<=x['t']<close+COOL]
    blocks=[[x['cgroup'] for x in idle if close+t<=x['t']<close+t+30]
            for t in range(0,COOL,30)]
    require(all(len(b)>=28 for b in blocks),'idle block coverage')
    medians=list(map(median,blocks))
    stable=next(i for i in range(len(medians))
                if all(abs(y-medians[-1])<=1 for y in medians[i:]))
    first_gc=next((x['t']-close for x in natural if x['gc']>natural[0]['gc']),None)
    sessions=dict(ident,os_samples=len(samples),go_samples=len(vals),closed_s=close,
                  first_gc_s=first_gc,natural_gcs=natural[-1]['gc']-natural[0]['gc'],
                  within_1mib_end_s=(stable+1)*30,
                  os_max_gap=max(y['t']-x['t'] for x,y in zip(samples,samples[1:])),
                  go_max_gap=max(y['t']-x['t'] for x,y in zip(vals,vals[1:])),
                  peak_mib=a['peak']/MIB,**{k:a['events'][k] for k in ['oom','oom_kill','high','max']})
    result=[]
    for point,lo,hi in POINTS:
        if point.startswith('rest'):
            spans=[(row['stages'][-1]['t_s'],row['stages'][-1]['t_s']+5) for row in a['rows'][lo-1:hi]]
        elif point=='start':
            spans=[(a['rows'][0]['stages'][0]['t_s'],a['rows'][0]['stages'][1]['t_s'])]
        else:
            base=a[point+'_request'] if point in ('gc','free') else close
            spans=[(base+lo,base+hi)]
        row=dict(ident,period=point)
        for group_name,source,fields in [('os',samples,OS_FIELDS),('go',vals,HEAP_FIELDS)]:
            points=[x for x in source if any(l<=x['t']<h for l,h in spans)]
            require(len(points)>=max(1,int(sum(h-l for l,h in spans))-2),'sample coverage '+point)
            if group_name=='go':
                expected={'gc':1,'free':2}.get(point,0)
                require(all(x['stage']==expected for x in points),'intervention boundary')
            row[group_name+'_n']=len(points)
            row.update({k:median(x[k] for x in points) for k in fields})
        result.append(row)
    return sessions,result


def trial(name,doc):
    suite,tag,index=name.split('-')
    rep=int(index)
    require(doc['mode']==name and doc['sha']==SHA,'document identity')
    schedule=[(45,tag)] if suite=='heap' else [
        (n,arm) for n in USERS[::(-1 if rep%2 else 1)] for arm in ORDERS[rep]]
    rt,windows,sessions,points,activity=[],[],[],[],[]
    for (n,arm),a in zip(schedule,doc['arms'],strict=True):
        ident=dict(suite=suite,rep=rep,**controls(a,name,arm,n))
        require(a['cpu']==doc['arms'][0]['cpu'],'runner mismatch')
        end=a['runtime'][-1]
        activity.append(dict(ident,**{k:end[k] for k in ('packets','bytes','waits','wait_ns')}))
        if suite=='heap':
            session,heap=heap_stats(a,ident)
            sessions.append(session)
            points.extend(heap)
            require(len(a['rows'])==WAVES,'churn repetitions')
            for i,row in enumerate(a['rows'],1):
                check_sizes(row['rb'],arm,n,0)
                require(row['wave']==i and len(row['join_ms'])==3 and min(row['join_ms'])>0
                        and [v['stage'] for v in row['stages']]==list(STEPS),'stage order')
                for v in row['stages']:
                    rt.append(metric(dict(ident,load=v['stage'],wave=i),'sentinel',v,v['deadline']['sent']))
                pulse=row['pulse']
                require(pulse['group_ms']==140 and pulse['mbps']==56.5 and pulse['seconds']==6
                        and pulse['bulk_accounts']==5,'churn pulse')
                verify_window(pulse,dict(ident,load='pulse',wave=i),5,6,42375,44,rt,windows,True)
        else:
            check_sizes(a['rb'],arm,n,1)
            require(all('mem' not in r and not r['stage'] for r in a['runtime']),'unexpected diagnostic')
            for row,case in zip(a['rows'],loads(rep),strict=True):
                trace=plan(rep,n,case)
                require(row['load']==case and row['trace']==trace,'replay alignment')
                total=sum(round(secs*rate/8000) for _,secs,rate,_ in trace['segments'])
                verify_window(row,dict(ident,load=case,wave=0),trace['width'],trace['seconds'],
                              total,n+1,rt,windows)
            require(all(a['lifetime'][k]>=sum(x['drops'][k] for x in a['rows']) for k in ROLES),
                    'socket accounting')
    return rt,windows,sessions,points,activity


def classes(frames):
    for r in frames:
        if r['suite']=='rt':
            yield dict(r,category=r['load'])
            if r['load']!='idle':
                yield dict(r,category='random' if r['load'] in ('mixed','variable') else 'heavy')
        elif r['role']=='sentinel':
            name=next(x for x in ['join','leave','full','base','rest'] if r['load'].startswith(x))
            yield dict(r,category=name)
        else:
            yield dict(r,category='pulse')


def aggregate(g):
    row={k:sum(x[k] for x in g) for k in COUNTS}
    row.update(rates(row))
    row.update({k:mid(x[k] for x in g) for k in TIMES})
    return row


def tables(frames):
    # Distribution of ratios over independent VM replicates is kept separate
    # from rates pooled over scheduled frames.
    keys=['suite','role','category','accounts','arm']
    cases=list(classes(frames))
    whole=[dict(r,accounts='all') for r in cases]
    split=[dict(r,accounts=str(r['users'])) for r in cases if r['suite']=='rt']
    runners=[]
    for key,g in sorted(group(whole+split,keys+['rep']).items()):
        runners.append(dict(zip(keys+['rep'],key),**aggregate(g)))
    combined=[]
    for key,g in sorted(group(runners,keys).items()):
        require(len(g)==(6 if key[0]=='rt' else 4),'replicates')
        comb=dict(zip(keys,key),**aggregate(g))
        for k in ['on100','p99','missing_pct']:
            nums=[r[k] for r in g if r[k] is not None]
            comb[k+'_min']=min(nums,default=None)
            comb[k+'_max']=max(nums,default=None)
        combined.append(comb)
    paired=[]
    for key,g in sorted(group([r for r in runners if r['suite']=='rt'],keys[:-1]).items()):
        for low,high in combinations(PROFILES,2):
            row=dict(zip(keys[:-1],key),baseline=low,alternative=high)
            entries=[]
            for _,comparison in group(g,['rep']).items():
                arms={v['arm']:v for v in comparison}
                require(set(arms)==set(PROFILES) and arms[low]['sent']==arms[high]['sent'],'paired schedule')
                entries.append((arms[low],arms[high]))
            require(len(entries)==6,'paired runner count')
            for field in RATES+['p95','p99','jitter95','wire99']:
                changes=[b[field]-a[field] for a,b in entries if None not in (a[field],b[field])]
                row[field+'_delta']=mid(changes)
                row[field+'_better']=sum((v>0 if field.startswith('on') else v<0) for v in changes)
                row[field+'_ties']=changes.count(0)
                row[field+'_worse']=len(changes)-row[field+'_better']-row[field+'_ties']
            paired.append(row)
    return combined,paired,runners


def tcp_probes(docs):
    # One check per second. Pool the original timings in each workload only.
    buckets={}
    for name,doc in sorted(docs.items()):
        suite=name.split('-')[0]
        for arm in doc['arms']:
            for row in arm['rows']:
                load,samples=(row['load'],row['tcp']) if suite=='rt' else ('pulse',row['pulse']['echo'])
                buckets.setdefault((suite,load,arm['arm']),[]).extend(samples)
    rows=[]
    for (suite,load,arm),samples in sorted(buckets.items()):
        ok=sorted(v for v in samples if v is not None)
        require(all(v>=0 for v in ok),'probe timing')
        row=dict(suite=suite,load=load,arm=arm,attempts=len(samples),ok=len(ok))
        for q in [50,95,99]:
            row[f'p{q}_ms']=ok[(len(ok)*q-1)//100] if ok else None
        rows.append(row)
    return rows


def analyze(docs,audit):
    require(set(docs)==set(audit['files'])==set(jobs()) and audit['run']==RUN and audit['sha']==SHA,
            'workflow coverage')
    for k in ['job','artifact','zip_sha256','json_sha256']:
        require(len({a[k] for a in audit['files'].values()})==len(docs),'reused evidence')
    frames,offers,sessions,points,activity=[],[],[],[],[]
    for name,d in sorted(docs.items()):
        raw=json.dumps(d,separators=(',',':'),allow_nan=False)
        require(digest((raw+'\n').encode())==audit['files'][name]['json_sha256'],'source hash')
        require(not re.search('private.key|uuid|password|secret|token|bearer|://',raw,re.I),'unexpected data')
        for out,items in zip([frames,offers,sessions,points,activity],trial(name,d),strict=True):
            out.extend(items)
    require((len(offers),len(sessions),len(points),len(activity))==(792,12,144,84),'experiment matrix')
    overview,pairs,runners=tables(frames)
    summary=[]
    for (arm,period),g in group(points,['arm','period']).items():
        require(len(g)==4,'heap replicate coverage')
        row=dict(arm=arm,period=period)
        row.update({k:median(v[k] for v in g) for k in HEAP_FIELDS+OS_FIELDS})
        for k in ['alloc','retained_idle','cgroup','rss']:
            row[k+'_min']=min(x[k] for x in g)
            row[k+'_max']=max(x[k] for x in g)
        summary.append(row)
    print(len(offers),'offers,',sum(r['sent'] for r in frames),'frames,',
          sum(r['go_samples'] for r in sessions),'heap samples,',
          sum(r['os_samples'] for r in sessions),'OS samples')
    return {'frames':frames,'offers':offers,'sessions':sessions,'periods':points,'memory':summary,
            'pacing':activity,'summary':overview,'paired':pairs,'per-runner':runners,
            'tcp-probes':tcp_probes(docs)}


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
    print('Phase 6.7 archive verified')


if __name__=='__main__':
    main()
