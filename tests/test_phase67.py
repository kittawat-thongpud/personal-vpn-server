"""Read-only validation for the hosted Phase 6.7 design and archive."""
import gzip
import json
import unittest

from phase67_plan import PROFILES, ORDERS, CASES, USERS, arrivals, jobs, loads, plan
from phase67_results import OUT, analyze, check_sizes, trial


class Checks(unittest.TestCase):
    def test_order(self):
        self.assertEqual(len(set(jobs())),18)
        self.assertEqual(len(set(ORDERS)),6)
        for pos in zip(*ORDERS):
            self.assertCountEqual(pos,list(PROFILES)*2)
        for i in range(6):
            self.assertCountEqual(loads(i),CASES)
            self.assertEqual(loads(i)[0],'idle')

    def test_random_replay(self):
        seeds=set()
        for i in range(6):
            for n in USERS:
                for case in ['variable','mixed']:
                    row=plan(i,n,case)
                    self.assertEqual(row,plan(i,n,case))
                    self.assertEqual(sum(b for _,b,_,_ in row['segments']),30000)
                    self.assertLessEqual(row['width'],max(n-1,1))
                    marks=list(arrivals(row['segments']))
                    self.assertTrue(0<=marks[0]<=marks[-1]<30)
                    self.assertEqual(marks,sorted(marks))
                    self.assertEqual(len(marks),sum(round(b*c/8000) for _,b,c,_ in row['segments']))
                    seeds.add(row['seed'])
        self.assertEqual(len(seeds),48)

    def test_roles(self):
        sizes={'listener':[425984],'forward':[393216]*2,'relay':[212992]*2,
               'reader':[212992]*4,'client_other':[425984]}
        check_sizes(sizes,'pace',1,1)
        for k in sizes:
            with self.subTest(role=k),self.assertRaises(ValueError):
                check_sizes({**sizes,k:sizes[k]+[1]},'pace',1,1)

    def test_archive(self):
        docs=json.loads(gzip.decompress((OUT/'measurements.json.gz').read_bytes()))
        audit=json.loads((OUT/'audit.json').read_bytes())
        tables=analyze(docs,audit)
        self.assertEqual(len(tables['sessions']),12)
        self.assertEqual(len(tables['tcp-probes']),24)
        self.assertEqual(sum(r['attempts'] for r in tables['tcp-probes']),
                         sum(r['tcp_n'] for r in tables['offers']))
        for r in tables['tcp-probes']:
            if r['ok']:
                self.assertTrue(0<=r['p50_ms']<=r['p95_ms']<=r['p99_ms'])
        for s in tables['sessions']:
            self.assertEqual(s['within_1mib_end_s']%30,0)
            self.assertTrue(30<=s['within_1mib_end_s']<=720)
            self.assertTrue((s['first_gc_s'] is None)==(s['natural_gcs']==0))
            if s['natural_gcs']:
                self.assertTrue(0<=s['first_gc_s']<720)
        self.assertEqual(sum(r['sent'] for r in tables['frames']
                             if r['suite']=='rt' and r['role']=='bulk'),3*13128287)
        for r in tables['paired']:
            for k in ('on100','on150','on200'):
                self.assertEqual(sum(r[k+'_'+y] for y in ('better','ties','worse')),6)
        a=docs['rt-all-0']['arms'][0]
        h=docs['heap-pace-2']['arms'][0]
        for name,r,k,v in [('rt-all-0',a,'rate',80),
                           ('rt-all-0',a['rows'][1]['trace'],'seed',0),
                           ('rt-all-0',a['rows'][0]['rt']['shared']['deadline'],'by100',301),
                           ('heap-pace-2',h,'gc_request',h['closed']),
                           ('heap-pace-2',h['runtime'][0],'stage',2),
                           ('heap-pace-2',h['runtime'][-1],'waits',0),
                           ('heap-pace-2',h,'rows',h['rows'][:-1])]:
            with self.subTest(field=k):
                original=r[k]
                r[k]=v
                try:
                    with self.assertRaises(ValueError):
                        trial(name,docs[name])
                finally:
                    r[k]=original
