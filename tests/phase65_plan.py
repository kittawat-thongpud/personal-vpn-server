"""Fixed schedules shared by the hosted soak and the offline audit."""
import json

ACCOUNTS = (1, 5, 20, 45)
ARMS = {'control': 208, 'f512': 512}
REPEATS = 4
CYCLES = 10
SECONDS = 20
COOLDOWN = 120
# Each cycle starts and ends with lighter traffic. Same order for the two arms.
LOADS = (
    ('low', 2.47, 0), ('light', 4.85, 0), ('short', 4.85, 250),
    ('steady28', 28, 0), ('bridge', 22.8, 250), ('peak', 56.5, 0),
    ('batch', 56.5, 40), ('surge', 56.5, 140), ('recovery', 2.47, 0),
)


def order(rep):
    return list(ARMS)[::(-1 if rep % 2 else 1)]


def jobs():
    return [f'soak-{n}-{rep}' for rep in range(REPEATS) for n in ACCOUNTS]


if __name__ == '__main__':
    print(json.dumps(jobs(), separators=(',', ':')))
