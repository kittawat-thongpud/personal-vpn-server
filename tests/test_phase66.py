"""Offline checks only. No host network access."""
import gzip
import json
import unittest

from phase66_plan import ARMS, ORDERS, jobs, schedule, score
from phase66_results import OUT, analyze, compare, trial


class Phase66(unittest.TestCase):
    def test_order(self):
        self.assertEqual(len(set(jobs())),30)
        self.assertEqual(len(set(ORDERS)),6)
        for positions in zip(*ORDERS):
            self.assertCountEqual(positions,list(ARMS)*2)
        for i in range(6):
            self.assertCountEqual(schedule(i),schedule(0))
            self.assertEqual(schedule(i)[0][0],'idle')

    def test_deadlines(self):
        r=score(8,{0:100,1:100.00001,2:150,4:200,5:200.00001,7:25})
        self.assertEqual([r[k] for k in ['sent','got','by100','by150','by200']],[8,6,2,4,5])
        self.assertEqual(r['jit_n'],3)
        self.assertIsNone(score(10,{})['p99'])
        self.assertEqual(score(6,{0:2,2:3,4:5},2)['jit_n'],2)

    def test_archive(self):
        docs=json.loads(gzip.decompress((OUT/'measurements.json.gz').read_bytes()))
        audit=json.loads((OUT/'audit.json').read_bytes())
        result=analyze(docs,audit)
        self.assertEqual(sum(r['sent'] for r in result['pooled']),
                         sum(r['sent'] for r in result['windows']))
        for r in result['pooled-pairs']:
            self.assertEqual(r['on100_better']+r['on100_worse']+r['on100_ties'],r['pairs'])
            if r['category']=='with_bulk':
                self.assertEqual(r['pairs'],24)
        self.assertEqual(len(result['per-runner']),6*len(result['summary']))
        for r in result['paired']:
            for k in ('on100','on150','on200'):
                self.assertEqual(sum(r[k+'_'+f] for f in ('better','tied','worse')),6)
        with self.assertRaises(ValueError):
            compare(result['per-runner'][1:])
        a=docs['rt-5-0']['arms'][0]
        ch=docs['churn-45-1']['arms'][0]
        p=a['rows'][0]['shared']['deadline']
        for job,obj,k,v in [('rt-5-0',p,'by100',p['sent']+1),
                             ('rt-5-0',a['rb'],'listener',[212992]),
                             ('rt-5-0',a['rb'],'relay',[524288]*5),
                             ('rt-5-0',a,'arm','f512'),
                             ('churn-45-1',ch,'closed',ch['elapsed']),
                             ('churn-45-1',ch['rows'][0],'stages',[])]:
            with self.subTest(key=k):
                previous=obj[k]
                obj[k]=v
                try:
                    with self.assertRaises(ValueError):
                        trial(job,docs[job])
                finally:
                    obj[k]=previous
