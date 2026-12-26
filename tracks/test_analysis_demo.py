"""Synthetic fixtures only. No recorded races or benchmark results."""
import gzip
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import analysis_demo as demo


class Diagnostics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.summary = self.root/'synthetic.json'
        (self.root/'replays').mkdir()
        (self.root/'analysis-demo.js').write_bytes((demo.ROOT/'analysis-demo.js').read_bytes())
        pts = [[i, 100*math.cos(i/32), 0, 100*math.sin(i/32)] for i in range(201)]
        (self.root/'test.json').write_text(json.dumps(dict(samples=pts)))
        p = patch.object(demo, 'ROOT', self.root)
        p.start()
        self.addCleanup(p.stop)
        self.rows = []

    def fixture(self, rid='new', version=2, seconds=50, weather='dry'):
        # Deliberately give the summary owner's grid, not Test's.
        self.rows.append(dict(id=rid, track='test', grid=1))
        self.summary.write_text(json.dumps(dict(races=self.rows)))
        cars = [dict(completed=2, best_lap=48), dict(completed=2, version=version, best_lap=seconds)]
        h = dict(dt=.5, length=1000, physics='test', rules='test', laps=2, track='test')
        frames, view = [], []
        for turn in range(221):
            row = [dict(s=turn*500/d+offset, v=1000/d, compound='M', age=1, lane=None)
                   for d, offset in [(48, 100), (seconds, 0)]]
            frames.append(dict(turn=turn, cars=row))
            view.append([[c['s'], 0, c['v']] for c in row])
        return dict(names=['Other', 'Test'], header=h, frames=frames, result=dict(stats=dict(cars=cars)),
                    meow=dict(weather=weather, view=dict(every=1, frames=view)))

    def save(self, doc):
        with gzip.open(self.root/'replays'/(self.rows[-1]['id']+'.json.gz'), 'wt') as f:
            json.dump(doc, f)

    def report(self, **kw):
        return demo.extract(self.summary, 'Test', **kw)['races'][0]

    def test_seat_and_sampling(self):
        self.save(self.fixture())
        r = self.report()
        self.assertEqual((r['grid'], r['mine']['number'], r['ref']['name']), (2, 2, 'Other'))
        self.assertEqual(len(r['mine']['speed']), 201)
        self.assertEqual(len(r['sectors']), 20)
        self.assertAlmostEqual(sum(s['gap'] for s in r['sectors']), 2)
        self.assertEqual(r['sectors'][0]['label'], '可确认用时落后')

    def test_cross_version(self):
        for args in [('wet', 1, 45, 'rain'), ('old', 1, 49), ('fast', 1, 47), ('new', 2, 50)]:
            self.save(self.fixture(*args))
        r = self.report(version='2', baseline_version='1')
        self.assertEqual(r['ref']['name'], 'Test v1 · fast')
        self.assertEqual(r['sectors'][1]['gap'], .15)

    def test_confounds(self):
        d = self.fixture()
        c, me = d['frames'][102]['cars']
        c['s'] = me['s'] + 1005
        me.update(compound='H', age=30, lane='IN')
        self.save(d)
        s = self.report()['sectors']
        self.assertEqual(s[0]['label'], '疑似丢时')
        self.assertTrue({'邻车≤40m', '配方不同或换胎', '进站', '胎龄差超过1'} <= set(s[0]['flags']))
        # The reference reaches this same instant in a different sector.
        self.assertIn('邻车≤40m', s[3]['flags'])
        self.assertEqual(s[8]['label'], '可确认用时落后')

    def test_no_telemetry(self):
        d = self.fixture()
        del d['frames']
        self.save(d)
        self.assertIn('遥测不足', self.report()['sectors'][0]['flags'])

    def test_unknown_version(self):
        self.save(self.fixture(version=None))
        with self.assertRaises(ValueError):
            self.report(version='2')
        self.assertEqual(self.report(version='2', assume_version='2')['version'], '2')

    def test_bad_data(self):
        self.fixture('missing')
        d = self.fixture('duplicate')
        d['names'][0] = 'Test'
        self.save(d)
        d = self.fixture('bad')
        d['result']['stats']['cars'][1]['best_lap'] = 5
        self.save(d)
        d = self.fixture('short')
        d['result']['stats']['cars'][1]['completed'] = 1
        self.save(d)
        self.save(self.fixture())
        result = demo.extract(self.summary, 'Test')
        self.assertEqual(len(result['warnings']), 4)
        self.assertEqual(len(result['races']), 1)

    def test_no_baseline(self):
        self.save(self.fixture())
        self.save(self.fixture('old', 1, 49, 'rain'))
        with self.assertRaisesRegex(ValueError, '无可比基准'):
            self.report(version='2', baseline_version='1')

    def test_separate_summaries(self):
        self.save(self.fixture('old', None, 49))
        ref = self.root/'baseline.json'
        self.summary.rename(ref)
        self.rows.clear()
        self.save(self.fixture(version=None))
        opts = dict(version='2', baseline_version='1', assume_version='2', assume_baseline_version='1')
        with self.assertRaises(ValueError):
            self.report(**opts)
        self.assertEqual(self.report(baseline=ref, **opts)['ref']['seconds'], 49)

    def test_conflicting_identity(self):
        d = self.fixture()
        d['header']['versions'] = [1, 3]
        self.save(d)
        with self.assertRaisesRegex(ValueError, '版本信息冲突'):
            self.report()

    def test_raw_and_html(self):
        d = self.fixture()
        del d['meow']['view']
        d['names'][0] = '</script><script>bad()</script>'
        self.save(d)
        out = self.root/'test.html'
        demo.build(self.summary, out, team='Test')
        self.assertNotIn(d['names'][0], out.read_text('utf8'))
        demo.build(self.summary, out.with_suffix('.json'), team='Test')
        self.assertEqual(demo.read(out.with_suffix('.json'))['team'], 'Test')


if __name__ == '__main__':
    unittest.main()
