"""Offline invariants for the Phase 6.4 receive-budget experiment."""
import copy
import gzip
import json
import unittest

from phase64_matrix import ARMS, LOADS, SIZES, schedule
from phase6_busy_plan import LOADS as BUSY_LOADS, plan
from phase6_results import OUT, validate


class Phase64Tests(unittest.TestCase):
    def test_each_arm_occupies_every_position_once(self):
        for role, arms in ARMS.items():
            fixed = 1 if role == 'forward' else 0
            self.assertEqual({SIZES[a][fixed] for a in arms}, {SIZES['stock'][fixed]})
            self.assertTrue({208, 512, 1024} <= {SIZES[a][1-fixed] for a in arms})
            for mixed, loads in ((False, LOADS), (True, BUSY_LOADS)):
                repeats = [list(plan(f'busy-{role}-{rep}') if mixed else schedule(role,rep))
                           for rep in range(len(arms))]
                for load in loads:
                    slots = [[a for offer,a in r if offer == load] for r in repeats]
                    for row in slots:
                        self.assertCountEqual(row, arms)
                    for column in zip(*slots):
                        self.assertCountEqual(column, arms)

    def test_reject_inconsistent_archives(self):
        for key in ('grid','busy'):
            docs = json.loads(gzip.decompress((OUT/(key+'.json.gz')).read_bytes()))
            audit = json.loads((OUT/(key+'-audit.json')).read_bytes())
            self.assertTrue(validate(key, docs, audit))
            name = next(iter(docs))
            for field in ('sha','order','buffer','identity','counter','load','delivery'):
                with self.subTest(suite=key, field=field):
                    broken = dict(docs)
                    doc = broken[name] = copy.deepcopy(docs[name])
                    row = doc['rows'][0]
                    if field == 'sha':
                        doc['sha'] = '0' * 40
                    elif field == 'order':
                        doc['rows'].reverse()
                    elif field == 'buffer':
                        row['forward_rb'] *= 2
                    elif field == 'identity':
                        row['observer']['forward']['matched'] -= 1
                    elif field == 'counter':
                        row['observer']['listener']['drops'] += 1
                    elif field == 'load':
                        row['offered'] -= 1
                    else:
                        row['counts'][0] += 1
                    with self.assertRaises(ValueError):
                        validate(key, broken, audit)
