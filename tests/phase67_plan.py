"""Phase 6.7 predeclared hosted comparison and deterministic synthetic arrivals."""
import itertools
import json
import random

PROFILES = {'control':(208,0), 'f384':(384,0), 'pace':(384,80)}
ORDERS = tuple(itertools.permutations(PROFILES))
USERS = (1,5,20,45)
WAVES = 24
COOL = 720
FOLLOW = 30
BUDGET = 10000
CASES = ('idle','smooth','hot40','hot140','pulse','variable','mixed')


def jobs():
    return [f'heap-{arm}-{i}' for i in range(4) for arm in PROFILES]+[
        f'rt-all-{i}' for i in range(len(ORDERS))]


def loads(rep):
    return CASES[:1]+CASES[1:][::(-1 if rep%2 else 1)]


def plan(rep,n,case,pilot=False):
    """Segments are (start ms, duration ms, kbps, batch ms). Same trace in every arm."""
    assert case in CASES
    seed=670000+rep*1000+n*10+CASES.index(case)
    rng=random.Random(seed)
    width=min(5,n) if case=='pulse' else min(5,max(1,n-1)) if case=='mixed' else 1
    if case in ('variable','mixed'):
        end=3000 if pilot else 30000
        segments=[]
        t=0
        while t<end:
            duration=min(end-t,rng.randint(350,2200))
            if case=='variable':
                kbps=rng.choice([0,1200,2500,4800,8500,15000,24000,38000,56500])
                batch=rng.choice([0,0,5,10,20,40,80,140])
            else:
                kbps=rng.choice([2000,12000,28000,42000,56500,56500,65000])
                batch=rng.choice([0,5,15,30,40,80,120,140,200])
            segments.append([t,duration,kbps,batch])
            t+=duration
    else:
        end=2000 if pilot else (6000 if case=='idle' else 12000)
        batch={'idle':0,'smooth':0,'hot40':40,'hot140':140,'pulse':140}[case]
        segments=[[0,end,0 if case=='idle' else 56500,batch]]
    return dict(seed=seed,segments=segments,width=width,seconds=end//1000)


def arrivals(segments):
    """Group at the mock sender before the server's forwarding socket."""
    for start,duration,kbps,batch in segments:
        count=round(duration*kbps/8000)
        for i in range(count):
            ms=(i*duration//(count*batch))*batch if batch else i*duration/count
            yield (start+ms)/1000


if __name__=='__main__':
    print(json.dumps(jobs(),separators=(',',':')))
