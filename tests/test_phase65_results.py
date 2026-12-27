"""Small offline tests for paired design, kernel roles, timing and archives."""
import gzip
import json
import unittest

from phase65_results import (OUT, budgets, cpu_series, relay, soak, trend, validate)


class Checks(unittest.TestCase):
    def test_pairs(self):
        self.assertEqual(len(soak.jobs()), 16)
        self.assertEqual(soak.CYCLES * soak.SECONDS * len(soak.LOADS), 1800)
        self.assertEqual(sum(soak.order(i)[0]=='control' for i in range(4)),2)
        for load in relay.OFFERS:
            orders = [[(arm,kb) for test,arm,kb in relay.plan(i) if test==load] for i in range(4)]
            for pos in zip(*orders,strict=True):
                self.assertCountEqual(pos,relay.CASES)

    def test_limits(self):
        rb = dict(forward=[512*1024],listener=[416*1024],reader=[208*1024]*2,
                  relay=[208*1024],client_other=[416*1024])
        budgets(rb,1,512,208)
        for role in ['forward','listener','reader','relay']:
            with self.subTest(role=role),self.assertRaises(ValueError):
                budgets({**rb,role:[1024]},1,512,208)

    def test_slope(self):
        # Ignore warm-up and fit in minutes at actual sample intervals.
        rows = [dict(mid_s=i*120,anon=1000 if i<2 else 6+i*2) for i in range(10)]
        self.assertEqual(trend(rows,'anon'),1)
        rows[5]['anon'] += 300
        self.assertEqual(trend(rows,'anon'),1)

    def test_cpu_series(self):
        samples = [dict(epoch=epoch, t_s=i*2, clients_rss=int(epoch>=0),
                        cgroup_us=i*500_000, hy_ticks=i*40, clients_ticks=300*i if epoch>=0 else 0)
                   for i,epoch in enumerate([-1,0,1,-3])]
        cpu_series(samples, 100)
        for i in (0,1,3):
            self.assertNotIn('clients_cpu', samples[i])
        self.assertEqual(samples[2]['clients_cpu'], 150)
        self.assertEqual(samples[2]['server_cpu'], 25)
        self.assertEqual(samples[2]['hy_cpu'], 20)

    def test_archive_rejection(self):
        for key in ('soak','relay'):
            docs = json.loads(gzip.decompress((OUT/(key+'.json.gz')).read_bytes()))
            audit = json.loads((OUT/(key+'-audit.json')).read_bytes())
            validate(key,docs,audit)
            name = next(iter(docs))
            d = docs[name]
            arm = d['arms'][0] if key=='soak' else d
            row = arm['rows'][0]
            edits = [(d,'sha','wrong'),(row,'offered',0),(row,'n',0),
                     (row['kernel'],'relay',-1),(row,'load','unknown')]
            if key=='soak':
                edits.extend([(arm,'closed',arm['elapsed']), (arm,'samples',arm['samples'][:-40]),
                              (arm,'arm','invalid')])
            else:
                edits.append((row,'relay_kib',0))
            for mapping,field,invalid in edits:
                with self.subTest(key=key,field=field):
                    original = mapping[field]
                    mapping[field] = invalid
                    try:
                        with self.assertRaises(ValueError):
                            validate(key,docs,audit)
                    finally:
                        mapping[field] = original
