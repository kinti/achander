"""The local static replay must never copy the historical combined verdict."""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bench import static_panel as panel


class StaticPanel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        name = 'content-assets/wcag-act-rules/testcases/example/case.html'
        file = self.root / name
        file.parent.mkdir(parents=True)
        file.write_bytes(b'<html lang="en"><title>Home</title><main><h1>Home</h1></main></html>')
        self.row = dict(example='https://www.w3.org/WAI/' + name,
                        sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
                        criterion='1.1.1', expected='passed', status='approved',
                        act_rule='example', achander='D/img_no_alt')

    def test_isolation(self):
        result = panel.measure(self.row, self.root)
        self.assertNotIn('achander', result)
        self.assertEqual(result['match'], 'neither')
        self.assertEqual(panel.summarize([result])['controls']['neither'], 1)

    def test_invalid_inputs(self):
        with self.assertRaisesRegex(ValueError, 'digest'):
            panel.measure(dict(self.row, sha256='wrong'), self.root)
        for report in ({'error': 'blocked'}, {'mode': 'static', 'coverage_truncated': True},
                       {'mode': 'rendered'}, {'mode': 'static', 'measurement_status': 'unmeasured'}):
            with patch.object(panel, 'audit_html', return_value=report), self.assertRaises(ValueError):
                panel.measure(self.row, self.root)

    def test_one_match_per_example(self):
        findings = [dict(criterion='1.1.1 Example', signal='a', severity='low'),
                    dict(criterion='2.4.2 Other', signal='b', severity='high')]
        report = dict(mode='static', score=86, findings=findings)
        with patch.object(panel, 'audit_html', return_value=report):
            self.assertEqual(panel.measure(self.row, self.root)['match'], 'review_only')
            findings.append(dict(criterion='1.1.1 Example', signal='c', severity='medium'))
            result = panel.measure(self.row, self.root)
            self.assertEqual(result['signals'], ['a', 'c'])
            self.assertEqual(panel.summarize([result])['controls'],
                             dict(total=1, explicit=1, review_only=0, neither=0))


if __name__ == '__main__':
    unittest.main()
