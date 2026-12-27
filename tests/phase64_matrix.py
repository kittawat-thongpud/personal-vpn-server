"""One variable per direction, effective SO_RCVBUF sizes in KiB."""
ACCOUNTS = (1, 5, 20, 45)
# Arms use profile names from the staging build. Stock is the upstream binary.
SIZES = {  # (forwarding, QUIC listener)
    'stock': (208, 416), 'control': (208, 416),
    'f512': (512, 416), 'forward': (1024, 416),
    'l208': (208, 208), 'l512': (208, 512),
    'l1024': (208, 1024), 'listener': (208, 2048),
}
ARMS = {
    'forward': ('stock', 'control', 'f512', 'forward'),
    'front': ('stock', 'control', 'l208', 'l512', 'l1024', 'listener'),
}
# Each smooth/burst pair has the same aggregate payload, not a per-user rate.
LOADS = (
    ('low', 2.47, 0), ('low250', 2.47, 250),
    ('mid', 3.54, 0), ('mid250', 3.54, 250),
    ('light', 4.85, 0), ('short', 4.85, 250),
    ('bridge', 22.8, 250),
    ('peak', 56.5, 0), ('batch', 56.5, 40), ('surge', 56.5, 140),
)


def jobs():
    return [f'{role}-{n}-{r}' for r in range(6) for n in ACCOUNTS
            for role, arms in ARMS.items() if r < len(arms)]


def schedule(role, rep):
    arms = ARMS[role]
    loads = list(enumerate(LOADS))
    if rep % 2:
        loads.reverse()
    for index, load in loads:
        shift = (index + rep) % len(arms)
        for arm in arms[shift:] + arms[:shift]:
            yield load, arm


if __name__ == '__main__':
    import json
    print(json.dumps(jobs(), separators=(',', ':')))
