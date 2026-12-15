"""Manifest drift must fail even when case ordering is the only change."""
import contextlib
import hashlib
from unittest.mock import patch
import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import act_diff
from scripts.act_diff import compare


def manifest(*cases):
    return json.dumps({'testcases': [dict(ruleId='r', url=url, expected=value)
                                     for url, value in cases]}).encode()


class ManifestDiff(unittest.TestCase):
    def test_exact_bytes(self):
        data = manifest(('a', 'passed'))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(compare(data, data), 0)
            self.assertEqual(compare(data, data + b'\n'), 1)

    def test_case_changes(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(compare(manifest(('a', 'failed'), ('b', 'passed')),
                                     manifest(('b', 'failed'), ('c', 'passed'))), 1)
        self.assertIn('Added 1, removed 1, modified 1', output.getvalue())
        self.assertIn('"passed", "failed"', output.getvalue())

    def test_watch_only_accepts_reviewed_unmapped_pair(self):
        from scripts.act_report import REGLA_SEÑALES as mapped
        prefix = 'https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/5effbb/'
        before = manifest(('a', 'passed'))
        data = json.loads(before)
        for name, result in act_diff.EXTRA.items():
            data['testcases'].append(dict(ruleId='5effbb', url=prefix + name, expected=result))
        after = json.dumps(data).encode()
        hashes = tuple(hashlib.sha256(v).hexdigest() for v in (before, after))
        self.assertEqual([len(h) for h in act_diff.REVIEWED], [64, 64])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(compare(before, after, watch=True), 1)
            with patch.object(act_diff, 'REVIEWED', hashes):
                self.assertEqual(compare(before, after), 1)
                self.assertEqual(compare(before, after, watch=True), 0)
                self.assertEqual(compare(before, after + b' ', watch=True), 1)
                with patch.dict(mapped, {'5effbb': ['future_signal']}):
                    self.assertEqual(compare(before, after, watch=True), 1)
                data['testcases'][1]['expected'] = 'inapplicable'
                self.assertFalse(act_diff.reviewed_additions(
                    act_diff.index(before), act_diff.index(json.dumps(data)), hashes))

    def test_invalid_is_not_success(self):
        for data in (manifest(), manifest(('a', 'passed'), ('a', 'failed')), b'broken'):
            with self.assertRaises(ValueError):
                compare(data, data)


if __name__ == '__main__':
    unittest.main()
