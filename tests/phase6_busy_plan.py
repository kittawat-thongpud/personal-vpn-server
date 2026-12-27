"""Uneven-load companion to the balanced Phase 6.4 matrix."""
from phase64_matrix import ARMS

N = 17
SECONDS = 20
LOADS = (('short', 4.85, 250), ('steady28', 28, 0),
         ('batch28', 28, 40), ('surge28', 28, 250))


def cases():
    return [f'busy-{role}-{rep}' for role, arms in ARMS.items() for rep in range(len(arms))]


def plan(name):
    _, role, r = name.split('-')
    arms = ARMS[role]
    order = list(enumerate(LOADS))
    if int(r) % 2:
        order.reverse()
    for index, load in order:
        start = (int(r) + index) % len(arms)
        for arm in arms[start:] + arms[:start]:
            yield load, arm

if __name__ == '__main__':
    import json
    print(json.dumps(cases(), separators=(',', ':')))
