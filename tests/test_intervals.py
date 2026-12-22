"""Executable contracts for bench/intervals.py — cluster bootstrap."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from bench.intervals import intervals  # noqa: E402


def _panel(spec):
    """spec: list of (cluster, verdict, engine_outcome)."""
    manifest, gold, predictions = [], [], []
    for i, (cluster, verdict, outcome) in enumerate(spec):
        sha = '%064x' % i
        manifest.append({'id': 'c%d' % i, 'sha256': sha, 'target': 'button',
                         'criterion': '4.1.2', 'cluster': cluster})
        gold.append({'id': 'c%d' % i, 'first': verdict, 'second': verdict,
                     'decision': verdict})
        predictions.append({'id': 'c%d' % i, 'sha256': sha, 'target': 'button',
                            'criterion': '4.1.2', 'outcome': outcome})
    return manifest, gold, predictions


class Intervals(unittest.TestCase):
    def test_deterministic_panel_collapses(self):
        # every cluster carries the SAME mix (5 alerted failures + 5 silent
        # controls): resampling cannot move any rate
        spec = []
        for c in range(4):
            for _ in range(5):
                spec.append(('s%d' % c, 'failure', 'alert'))
                spec.append(('s%d' % c, 'control', 'silent'))
        m, g, p = _panel(spec)
        out = intervals(m, g, p, seed=7)
        self.assertEqual(out['clusters'], 4)
        for k in ('alert_recall', 'control_alert_rate', 'alert_precision'):
            self.assertEqual(out[k]['point'], out[k]['ci95'][0])
            self.assertEqual(out[k]['ci95'][0], out[k]['ci95'][1])
        self.assertEqual(out['alert_recall']['point'], 1.0)
        self.assertEqual(out['alert_precision']['point'], 1.0)
        self.assertEqual(out['control_alert_rate']['point'], 0.0)

    def test_heterogeneous_widens_and_reproduces(self):
        # half the sites alert on nothing: the recall CI must stay wide
        spec = ([('good%d' % i, 'failure', 'alert') for i in range(5)]
                + [('good%d' % i, 'control', 'silent') for i in range(5)]
                + [('blind%d' % i, 'failure', 'silent') for i in range(5)]
                + [('blind%d' % i, 'control', 'silent') for i in range(5)])
        m, g, p = _panel(spec)
        a = intervals(m, g, p, seed=11)
        b = intervals(m, g, p, seed=11)
        self.assertEqual(a['alert_recall']['ci95'], b['alert_recall']['ci95'])
        lo, hi = a['alert_recall']['ci95']
        self.assertLess(lo, a['alert_recall']['point'])
        self.assertGreater(hi, a['alert_recall']['point'])
        self.assertLess(lo, 0.999)
        # heterogeneous panel: the interval is WIDER than the deterministic
        # panel's (same seed), and a different seed may legitimately coincide
        # at the percentiles; the reproducibility contract is same-seed above
        spec2 = [('s%d' % c, 'failure' if i % 2 else 'control',
                  'alert' if i % 2 else 'silent')
                 for c in range(4) for i in range(10)]
        m2, g2, p2 = _panel(spec2)
        det = intervals(m2, g2, p2, seed=11)
        self.assertGreaterEqual(hi - lo, det['alert_recall']['ci95'][1]
                                - det['alert_recall']['ci95'][0])

    def test_missing_cluster_refused(self):
        spec = [('s1', 'failure', 'alert'), ('s2', 'failure', 'silent')]
        m, g, p = _panel(spec)
        for row in m:
            del row['cluster']
            row['sha256_nocluster'] = row['sha256']
        with self.assertRaises(ValueError):
            intervals(m, g, p, seed=1)

    def test_unmeasured_refused(self):
        spec = [('s1', 'failure', 'unmeasured'), ('s2', 'control', 'silent')]
        m, g, p = _panel(spec)
        with self.assertRaises(ValueError):
            intervals(m, g, p, seed=1)

    def test_single_cluster_refused(self):
        spec = [('s1', 'failure', 'alert'), ('s1', 'control', 'silent')]
        m, g, p = _panel(spec)
        with self.assertRaises(ValueError):
            intervals(m, g, p, seed=1)

    def test_seed_mandatory(self):
        spec = [('s1', 'failure', 'alert'), ('s2', 'failure', 'silent')]
        m, g, p = _panel(spec)
        with self.assertRaises(ValueError):
            intervals(m, g, p, seed=None)

    def test_cli_end_to_end(self):
        spec = [('good', 'failure', 'alert'), ('good', 'control', 'silent'),
                ('blind', 'failure', 'silent'), ('blind', 'control', 'silent'),
                ('blind2', 'failure', 'silent'), ('blind2', 'control', 'silent')]
        m, g, p = _panel(spec)
        with tempfile.TemporaryDirectory() as tmp:
            paths = {}
            for name, data in (('m', m), ('g', g), ('p', p)):
                paths[name] = os.path.join(tmp, name + '.json')
                with open(paths[name], 'w', encoding='utf-8') as f:
                    json.dump(data, f)
            r = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE),
                                  'bench', 'intervals.py'), paths['m'], paths['g'],
                                  paths['p'], '--seed', '5'],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr[-300:])
            out = json.loads(r.stdout)
            self.assertEqual(out['clusters'], 3)
            self.assertIn('ci95', out['alert_recall'])


if __name__ == '__main__':
    unittest.main()
