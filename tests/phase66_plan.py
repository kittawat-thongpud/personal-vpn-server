"""Fixed inputs and scoring for the Phase 6.6 hosted lab."""
from itertools import permutations
import math

ARMS = {'control':208, 'f384':384, 'f512':512}
ORDERS = tuple(permutations(ARMS))
N = (1,5,20,45)
DEADLINES = (100,150,200)
HZ = 50
SECONDS = 12
WAVES = 6
COOLDOWN = 90
# Label, aggregate payload Mbps, arrival group ms, single busy account.
LOADS = (
    ('idle',0,0,False), ('short',4.85,250,False),
    ('steady28',28,0,False), ('bridge',22.8,250,False),
    ('peak',56.5,0,False), ('batch',56.5,40,False), ('surge',56.5,140,False),
    ('hot28',28,40,True), ('hot56',56.5,40,True),
)
STEPS = ('base','join5','join20','join45','full','leave20','leave5','leave1','rest')


def jobs():
    return [f'churn-45-{i}' for i in range(6)] + [f'rt-{n}-{i}' for i in range(6) for n in N]


def schedule(rep):
    # Same schedule for each arm of a paired comparison.
    return (LOADS[0],) + LOADS[1:][::(-1 if rep%2 else 1)]


def score(sent, delays, stride=1):
    """Keys are original frame indices. Missing and late frames miss the deadline."""
    assert all(0<=i<sent and 0<=t and math.isfinite(t) for i,t in delays.items())
    values = sorted(delays.values())
    jit = sorted(abs(t-delays[i-stride]) for i,t in delays.items() if i-stride in delays)
    def p(samples, q):
        return round(samples[math.ceil(len(samples)*q/100)-1],3) if samples else None
    return dict(sent=sent, got=len(values), p50=p(values,50), p95=p(values,95), p99=p(values,99),
                jitter95=p(jit,95), jit_n=len(jit),
                **{'by'+str(ms):sum(t<=ms for t in values) for ms in DEADLINES})


if __name__=='__main__':
    import json
    print(json.dumps(jobs(),separators=(',',':')))
