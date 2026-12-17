"""Reproducible checks for the historical panel, strict fixture and holdout scorers."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bench import holdout, panel
from scripts import axe_fixtures as axe
from a11y_toolkit.a11yaudit import audit_html
from a11y_toolkit.a11ydom import _JS, audit_dom


class Validation(unittest.TestCase):
    def test_history(self):
        rows = panel.read_panel()
        report = panel.summarize(rows)
        self.assertEqual((report['failures'], report['controls'], report['distinct_html']), (105, 104, 203))
        self.assertEqual(len(report['missed_by_all']), 37)
        ours = report['profiles']['achander']
        self.assertEqual([ours[k] for k in ('explicit', 'controls', 'review_only')], [62, 4, 13])
        self.assertEqual([len(ours[k]) for k in ('exclusive', 'added_over_axe', 'missed_vs_axe')], [3, 13, 2])
        approved = panel.summarize([r for r in rows if r['status'] == 'approved'])
        self.assertEqual(approved['profiles']['achander']['explicit'], 42)
        self.assertEqual(approved['profiles']['accesslint']['explicit'], 43)

    def test_exact(self):
        self.assertEqual(axe._selector('#box > input (small)'), '#box > input')
        self.assertEqual(axe._selector(r'#a\:b'), r'#a\:b')
        self.assertFalse(axe._selectors({'findings': [
            {'signal': 'x', 'paths': ['#a'], 'status': 'rejected'}]})[0])
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name) / 'lib/rules'
            folder.mkdir(parents=True)
            (folder / 'target.json').write_text('{"id":"target","tags":["wcag22aa","wcag258"]}')
            rows = [dict(rule='target', resolved=True, expected='violation',
                         found=[('signal', '2.5.8 Size', relation)])
                    for relation in ('ancestor', 'descendant', 'self')]
            summary = axe._summary(rows, Path(name))['target']
            self.assertEqual((summary['failures'], summary['failures_any'], summary['failures_same']), (3, 1, 1))
            self.assertTrue(summary['aa'])

    @unittest.skipUnless(shutil.which('node'), 'requires Node')
    def test_identity(self):
        script = """
const parent = {}, child = {};
const document = {querySelectorAll:s => ({'#p':[parent], '#c':[child], '.both':[parent,child]})[s] || []};
const resolve = """ + axe._RESOLVE + """;
console.log(JSON.stringify(resolve([[['#p'],['#c'],['.both'],['#p','#c'],['#missing']],
  [['#c','signal','2.5.8'],['.both','bad','2.5.8']]])));
"""
        data = json.loads(subprocess.check_output(['node', '-e', script], timeout=10))
        self.assertEqual(data['targets'], [[], [['signal', '2.5.8', 'self']], None, None, None])
        self.assertEqual(data['unmatched'], 1)

    def test_holdout(self):
        cases = [dict(id=str(i), sha256='a'*64, target='#x'+str(i), criterion='1.2.2') for i in range(4)]
        labels = [dict(id=str(i), first=v, second=v, decision=v)
                  for i, v in enumerate(['failure', 'failure', 'control', 'control'])]
        labels[1]['second'] = 'control'
        results = [dict(case, outcome=v) for case, v in zip(cases, ['alert', 'review', 'alert', 'silent'])]
        report = holdout.score(cases, labels, results)
        self.assertEqual(report['kappa'], 0.5)
        self.assertEqual(report['disagreements'], ['1'])
        for key in ('alert_precision', 'alert_recall', 'control_alert_rate'):
            self.assertEqual(report[key], 0.5)
        for invalid in [results[:-1], results + results[:1], [dict(results[0], target='#other')] + results[1:]]:
            with self.assertRaises(ValueError):
                holdout.score(cases, labels, invalid)
        results[1]['outcome'] = 'unmeasured'
        report = holdout.score(cases, labels, results)
        self.assertFalse(report['complete'])
        self.assertIsNone(report['alert_precision'])

    @unittest.skipUnless(shutil.which('node'), 'requires Node')
    def test_rendered_track_logic(self):
        start = _JS.index('const hasTextTrack =')
        helper = _JS[start:_JS.index("for (const el of deepQ('video'))", start)]
        script = helper + """
const assert = require('node:assert/strict');
const player = attrs => ({children:[{localName:'track',getAttribute:k => attrs[k] ?? null}]});
assert.equal(hasTextTrack(player({kind:'captions'})),false);
assert.equal(hasTextTrack(player({src:'   '})),false);
assert.equal(hasTextTrack(player({src:'es.vtt',kind:''})),false);
assert.equal(hasTextTrack(player({src:'gl.vtt'})),true);
assert.equal(hasTextTrack(player({src:'en.vtt',kind:'CAPTIONS'})),true);
"""
        subprocess.run(['node'], input=script, text=True, timeout=10, check=True)

    def test_rendered_evidence(self):
        report = audit_dom({'videos': 9, 'videoSubs': 1, 'videoReview': ['#v']})
        hit = next(f for f in report['findings'] if f['signal'] == 'video_captions')
        self.assertEqual(hit['count'], 8)
        self.assertEqual(hit['examples'], ['#v'])
        self.assertTrue(hit['requires_media_review'])

    def test_holdout_cli(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            cases = [dict(id=str(i), sha256=str(i)*64, target='#x', criterion='1.2.2') for i in range(2)]
            labels = [dict(id=str(i), first=v, second=v, decision=v)
                      for i, v in enumerate(['failure', 'control'])]
            results = [dict(case, outcome=v) for case, v in zip(cases, ['alert', 'silent'])]
            files = [folder / f'{i}.json' for i in range(3)]
            for path, data in zip(files, (cases, labels, results)):
                path.write_text(json.dumps(data), encoding='utf-8')
            cmd = [sys.executable, str(ROOT / 'bench/holdout.py'), *files, '--profile', 'test',
                   '--manifest-sha256', holdout.digest(files[0].read_bytes())]
            self.assertTrue(json.loads(subprocess.check_output(cmd))['complete'])
            files[0].write_text('[]', encoding='utf-8')
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)

    def test_media_review(self):
        for lang in ('es', 'en'):
            report = audit_html('<video autoplay><track kind="descriptions"></video>', lang=lang)
            signals = {f['signal']: f for f in report['findings']}
            self.assertIn('audio_desc_missing', signals)
            for key in ('video_captions', 'video_autoplay'):
                self.assertTrue(signals[key]['requires_media_review'])


if __name__ == '__main__':
    unittest.main()
