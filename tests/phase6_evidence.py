"""Verify Phase 6.4 Actions job identities and ZIP digests before archiving metrics."""
import argparse
import hashlib
import io
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

from phase1_report import require
from phase64_matrix import jobs
from phase6_busy_plan import cases

REPO = "kittawat-thongpud/personal-vpn-server"
RUNS = {
    'grid': (52086304417, '54b01de9bf548b0a31b1cdce65f04146851e854b', 'udp', jobs()),
    'busy': (52086707789, 'cf6f78f700a6bf647ba43da93e53bb2ca57113f9', 'contention', cases()),
}
CACHE = Path('.cache/phase64')


def request(path, binary=False):
    for i in range(4):
        try:
            data = subprocess.check_output(['gh', 'api', f'repos/{REPO}/actions/{path}'],
                                           timeout=75, stderr=subprocess.PIPE)
            return data if binary else json.loads(data)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if i == 3:
                raise RuntimeError('Actions read failed for ' + path) from None
            time.sleep(2 ** i)


def verify(key, partial=False):
    run, sha, suite, names = RUNS[key]
    shared = ['server', 'core/singbox', 'spec', 'vpnctl.py', 'tests/integration.py',
              'tests/server_benchmark.py', 'tests/phase1*.py', 'tests/phase2*.py',
              'tests/phase4*.py', 'tests/phase5_udp.py', 'tests/phase64*.py']
    extra = ['tests/phase6_contention.py', 'tests/phase6_busy_plan.py'] if key == 'busy' else []
    subprocess.run(['git', 'diff', '--exit-code', '--quiet', sha, 'HEAD', '--', *shared, *extra,
                    f'.github/workflows/phase6-4-{suite}.yml'], check=True)
    meta = request(f'runs/{run}')
    require(meta['head_sha'] == sha and meta['event'] == 'push' and
            meta['head_branch'] == 'codex/phase6-4-udp-ab' and
            meta['path'] == f'.github/workflows/phase6-4-{suite}.yml', 'workflow identity')
    if not partial:
        require(meta['status'] == 'completed' and meta['conclusion'] == 'success', 'run incomplete')
    candidates = request(f'runs/{run}/jobs?per_page=100')
    steps = candidates['jobs']
    labels = {j['name'] for j in steps}
    require(len(labels) == len(steps) == candidates['total_count'] and
            labels == {'prepare'} | {f'test ({s})' for s in names}, 'job matrix')
    passed = {}
    for j in steps:
        if partial and j['conclusion'] != 'success':
            continue
        require(j['conclusion'] == 'success' and j['head_sha'] == sha and
                any(step['name'] == 'Measure in a disposable network namespace' and
                    step['conclusion'] == 'success' for step in j['steps']), 'measurement step')
        passed[j['name']] = j['id']
    entries = request(f'runs/{run}/artifacts?per_page=100')
    keep = [a for a in entries['artifacts'] if a['name'] in names and
            f"test ({a['name']})" in passed]
    require(len(keep) == len({a['name'] for a in keep}), 'duplicate artifact')
    if not partial:
        require(len(keep) == len(names), 'missing artifact')
    parent = CACHE / str(run)
    parent.mkdir(parents=True, exist_ok=True)

    def check_file(a):
        name = a['name']
        require(not a['expired'] and a['workflow_run']['head_sha'] == sha and
                a['workflow_run']['id'] == run, 'artifact identity')
        target = parent / (str(a['id']) + '.zip')
        data = target.read_bytes() if target.exists() else request(f"artifacts/{a['id']}/zip", True)
        digest = hashlib.sha256(data).hexdigest()
        require(a['digest'] == 'sha256:' + digest, name + ' ZIP hash')
        with ZipFile(io.BytesIO(data)) as z:
            require(z.namelist() == [name + '.json'], 'unexpected ZIP members')
            source = z.read(name + '.json')
        doc = json.loads(source)
        require(doc['sha'] == sha and doc['mode'] == name, 'artifact metadata')
        if not target.exists():
            target.write_bytes(data)
        return name, doc, dict(job=passed[f'test ({name})'], artifact=a['id'], zip_sha256=digest)

    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = sorted(pool.map(check_file, keep))
    docs = {name: d for name, d, _ in rows}
    audit = dict(run=run, sha=sha, prepare=passed['prepare'],
                 files={name: evidence for name, _, evidence in rows})
    print(key, run, sha, len(passed), 'successful jobs,', len(rows), 'verified archives')
    return docs, audit


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('suite', choices=RUNS)
    parser.add_argument('--partial', action='store_true', help='inspect completed jobs during the run')
    args = parser.parse_args()
    docs, audit = verify(args.suite, args.partial)
    if not args.partial:
        (CACHE / (args.suite + '.json')).write_text(json.dumps(docs, allow_nan=False))
        (CACHE / (args.suite + '-audit.json')).write_text(json.dumps(audit, indent=2) + '\n')
