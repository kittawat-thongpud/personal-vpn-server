"""Authenticate the specific Phase 6.5 measurement jobs before offline analysis."""
import argparse
import hashlib
import io
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

from phase1_report import require
from phase6_evidence import request
import phase65_plan as soak
import phase65_relay_plan as relay

RUNS = {
    'soak': (52093386355, '01a1408ab590ab89f7625fccac85f7c731aae3dc', soak.jobs()),
    'relay': (52094850087, '25d1d65ff709210160206eeb5b7fca6f63453773', relay.jobs()),
}
CACHE = Path('.cache/phase65')


def evidence(key, partial=False):
    run, sha, names = RUNS[key]
    workflow = f'.github/workflows/phase6-5-{key}.yml'
    common = ['core/singbox','server','spec','vpnctl.py','tests/integration.py',
              'tests/server_benchmark.py','tests/phase1*.py','tests/phase2*.py',
              'tests/phase4*.py','tests/phase5_udp.py','tests/phase64*.py',
              'tests/phase65_soak.py','tests/phase65_plan.py', workflow]
    if key == 'relay':
        common += ['tests/phase65_relay*.py']
    subprocess.run(['git','diff','--exit-code','--quiet',sha,'HEAD','--',*common],check=True)
    root = f'runs/{run}'
    info = request(root)
    require(info['head_branch']=='codex/phase6-5-soak' and info['head_sha']==sha and
            info['path']==workflow and info['event']=='push','CI identity')
    if not partial:
        require(info['status']=='completed' and info['conclusion']=='success','CI incomplete')
    data = request(root+'/jobs?per_page=100')
    passed = {}
    expect = {'prepare'} | {f'test ({name})' for name in names}
    require({j['name'] for j in data['jobs']}==expect and len(expect)==data['total_count'],'matrix')
    for j in data['jobs']:
        if partial and j['conclusion']!='success':
            continue
        ok = {step['name'] for step in j['steps'] if step['conclusion']=='success'}
        build = 'Archive the exact tested Linux executables' if j['name']=='prepare' else 'Verify same-run build'
        require(j['head_sha']==sha and j['conclusion']=='success' and build in ok and
                'Measure in a disposable network namespace' in ok,'measurement missing')
        passed[j['name']] = j['id']
    out = CACHE / str(run)
    out.mkdir(parents=True,exist_ok=True)
    artifacts = request(root+'/artifacts?per_page=100')
    selected = [a for a in artifacts['artifacts']
                if a['name'] in names and f"test ({a['name']})" in passed]
    require(len(selected)==len(set(a['name'] for a in selected)), 'duplicate evidence')
    if not partial:
        require(len(selected)==len(names), 'missing evidence')

    def download(a):
        name = a['name']
        require(a['workflow_run']['id']==run and a['workflow_run']['head_sha']==sha,'artifact source')
        dest = out / (str(a['id'])+'.zip')
        payload = dest.read_bytes() if dest.exists() else request(f"artifacts/{a['id']}/zip",True)
        digest = hashlib.sha256(payload).hexdigest()
        require(a['digest']=='sha256:'+digest,'artifact checksum')
        with ZipFile(io.BytesIO(payload)) as archive:
            require(archive.namelist()==[name+'.json'],'archive members')
            raw = archive.read(name+'.json')
            d = json.loads(raw)
        require(d['mode']==name and d['sha']==sha, 'measurement identity')
        if not dest.exists():
            dest.write_bytes(payload)
        return name, d, dict(job=passed[f'test ({name})'],artifact=a['id'],zip_sha256=digest,
                             json_sha256=hashlib.sha256(raw).hexdigest())

    with ThreadPoolExecutor(max_workers=4) as pool:
        entries = sorted(pool.map(download,selected))
    docs = {name:d for name,d,_ in entries}
    audit = dict(run=run, sha=sha, prepare=passed['prepare'],
                 files={name:r for name,_,r in entries})
    print(key,run,sha,len(passed),'successful jobs,',len(entries),'verified ZIPs')
    return docs, audit


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('key', choices=RUNS)
    parser.add_argument('--partial',action='store_true')
    args = parser.parse_args()
    docs, audit = evidence(args.key,args.partial)
    if not args.partial:
        (CACHE/(args.key+'.json')).write_text(json.dumps(docs,allow_nan=False))
        (CACHE/(args.key+'-audit.json')).write_text(json.dumps(audit,indent=2)+'\n')
