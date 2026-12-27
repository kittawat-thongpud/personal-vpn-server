"""Independent upstream sensitivity to the local UDP relay receive limit."""
import json
from phase65_plan import ACCOUNTS, ARMS

CASES = tuple((server,relay) for server in ARMS for relay in (208,1024))
OFFERS = (('light',4.85,0), ('short',4.85,250),
          ('steady28',28,0), ('batch28',28,40), ('surge28',28,250),
          ('peak',56.5,0), ('batch',56.5,40), ('surge',56.5,140))
SECONDS = 12


def jobs():
    return [f'relay-{n}-{rep}' for rep in range(len(CASES)) for n in ACCOUNTS]


def plan(rep):
    loads = list(enumerate(OFFERS))
    for i, offer in loads[::(-1 if rep % 2 else 1)]:
        shift = (i+rep) % len(CASES)
        for server, relay in CASES[shift:]+CASES[:shift]:
            yield offer, server, relay


if __name__ == '__main__':
    print(json.dumps(jobs(), separators=(',', ':')))
