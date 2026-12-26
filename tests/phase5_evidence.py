"""Audit original GitHub Actions evidence before accepting the offline archives.

This check needs read access to Actions while the artifacts are still available.
The separate phase5_report.py command remains reproducible after expiration.
"""
import argparse
import ast
import json
from pathlib import Path
import subprocess
import tempfile

from phase5_report import JOBS, REPO, load, require

SLUG=REPO.split('github.com/')[1]
CLIENT_JOBS={'android','emulator','windows-x64','windows-x86','loopback'}
SCOPES={
    'pilot':['server/staging','.github/workflows/phase5-pilot.yml'],
    'grid':['server/staging','tests/phase5_udp.py','tests/phase4_udp.py','.github/workflows/phase5-udp.yml'],
    'systems':['server','tests/phase5_udp.py','tests/phase5_systems.py','tests/phase4_tcp.py',
               'tests/phase4_recovery.py','tests/test_phase5_observe.py','.github/workflows/phase5-systems.yml'],
    'clients':['core','client','spec','.github/workflows/phase5-clients.yml'],
}


def api(path):
    return json.loads(subprocess.check_output(['gh','api','repos/'+SLUG+'/actions/runs/'+path]))


def udp_source(revision):
    src=subprocess.check_output(['git','show',revision+':server/observe.py'])
    return {f.name:ast.dump(f) for f in ast.parse(src).body if isinstance(f,ast.FunctionDef)
            and f.name in {'read','identity','udp_snapshot','udp_delta'}}


def check(root,key):
    run,sha,names=JOBS[key]
    run=str(run)
    record=api(run)
    require(record['head_sha']==sha and record['head_branch']=='bench/phase5-103' and
            record['event']=='push' and record['status']=='completed' and record['conclusion']=='success',key)
    require(record['path']==SCOPES[key][-1],'workflow')
    subprocess.run(['git','diff','--exit-code','--quiet',sha,'HEAD','--',*SCOPES[key]],check=True)
    if key=='grid':
        require(len(udp_source(sha))==4 and udp_source(sha)==udp_source('HEAD'),'UDP observer changed')
    jobs=api(run+'/jobs?per_page=100')
    expected={'test ('+case+')' for case in names} if names else CLIENT_JOBS
    if key in ('grid','systems'):
        expected.add('prepare')
    require(len(expected)==jobs['total_count']==len(jobs['jobs']) and
            expected=={j['name'] for j in jobs['jobs']},'job matrix')
    require(all(j['head_sha']==sha and j['conclusion']=='success' for j in jobs['jobs']),'non-green job')
    if key=='clients':
        expected_steps={'windows-x64':'P2-11 and P2-15', 'emulator':'P2 Android service',
                        'android':'JVM golden suite', 'loopback':'Real loopback cores',
                        'windows-x86':'Qualify shared single core'}
        for j in jobs['jobs']:
            require(any(step['name'].startswith(expected_steps[j['name']]) and step['conclusion']=='success'
                        for step in j['steps']),'missing client check '+j['name'])
    if names:
        docs=load(root,key)
        with tempfile.TemporaryDirectory() as tmp:
            flags=[v for name in names for v in ('--name',name)]
            subprocess.run(['gh','run','download',run,'--repo',SLUG,'--dir',tmp,*flags],check=True)
            files=list(Path(tmp).rglob('*.json'))
            require(len(files)==len(names) and {p.stem for p in files}==set(names),'artifact count')
            for file in files:
                require(json.loads(file.read_bytes())==docs[file.stem],'archive mismatch '+file.stem)
    print(f'{key} {run} {sha} {len(expected)} successful jobs, {len(names)} matching measurement artifacts')
    return len(expected)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('suites',nargs='*')
    args=parser.parse_args()
    count=sum(check(args.root,key) for key in args.suites or JOBS)
    print('Successful jobs checked',count)
