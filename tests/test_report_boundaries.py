"""Cross-consumer checks with synthetic reports, no browser or network."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11ybudget as budget, a11ygate as gate
from a11y_toolkit.a11yaudit import audit_html, completed_report_pages
from a11y_toolkit.a11ydisprove import disprove
from a11y_toolkit.a11yevidence import build_pack
from a11y_toolkit.a11yledger import record
from a11y_toolkit.a11yoracle import oracle, verify_record
from a11y_toolkit.a11ysarif import from_report
from a11y_toolkit.a11yscope import build_scope

URL = 'https://example.org/'
PAGE = audit_html('<html lang="en"><title>Home</title><main><h1>Home</h1></main></html>', URL)
SNAP = dict(url=URL, elements=[{'key': '#pay'}], focus_order=['#pay'])


class ReportBoundaries(unittest.TestCase):
    def test_incomplete_across_consumers(self):
        baseline = budget.init(audit_html('<img src="a">', URL))
        for gap in (dict(waf_blocked={'markers': ['legacy']}), dict(measurement_status='unmeasured'),
                    dict(measurement_status='untested'), dict(measurement_status='incomplete'),
                    dict(measurement_gaps=['detached']), dict(failed_pages_capped=True),
                    dict(frame_coverage={'found': 3, 'scanned': 1}),
                    dict(coverage=[dict(found=2, examined=1, truncated=False)]),
                    dict(coverage=[None]), dict(coverage='invalid'),
                    dict(frame_coverage={'found': True, 'scanned': 1})):
            page = dict(PAGE, **gap)
            for report in (page, dict(reports=[page]), dict(reports=[PAGE], **gap)):
                with self.subTest(gap=gap, wrapper='reports' in report):
                    self.assertIn('error', budget.init(report))
                    verdict = budget.compare(baseline, report)
                    self.assertIn('error', verdict)
                    self.assertNotIn('resolved', verdict)
                    self.assertIn('error', from_report(report))
                    self.assertEqual(build_scope([report])['counters']['proposed_excluded'], 0)
                    artifact = build_pack([report])['artifacts'][0]
                    self.assertNotEqual(artifact['report_status'], 'complete')
                    self.assertIsNone(artifact['score'])

    def test_incomplete_original_preserves_evidence(self):
        original = dict(PAGE, mode='rendered', frame_coverage={'found': 5, 'scanned': 4},
                        findings=[{'signal': 'img_no_alt', 'count': 2}])
        with patch('a11y_toolkit.a11ydom.audit_dom_url') as fetch:
            result = disprove(URL, original)
            fetch.assert_not_called()
        self.assertFalse(result['disprover']['executed'])
        self.assertIn('did not complete', result['disprover']['reason'])
        self.assertEqual(result['findings'], [{'signal': 'img_no_alt', 'count': 2}])
        self.assertNotIn('disprover', original)

    def test_inconsistent_page_count(self):
        for declared in (True, 0, 2, '1'):
            report = dict(pages=declared, reports=[PAGE])
            self.assertIn('error', budget.init(report))
            self.assertEqual(build_scope([report])['counters']['proposed_excluded'], 0)
        self.assertNotIn('error', budget.init(dict(pages=1, reports=[PAGE])))

    def test_legacy_challenge(self):
        stale = dict(PAGE, waf_blocked={'markers': ['legacy']}, score=100)
        self.assertIn('error', oracle(stale, []))
        with patch('a11y_toolkit.a11ydisprove.audit_url') as fetch:
            self.assertFalse(disprove(URL, stale)['disprover']['executed'])
            fetch.assert_not_called()
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / 'history.json'
            record(URL, PAGE, path=str(path))
            previous = path.read_bytes()
            self.assertIn('error', record(URL, stale, path=str(path)))
            self.assertEqual(path.read_bytes(), previous)

    def test_complete_and_partial_inventory(self):
        valid = dict(PAGE, measurement_status='measured', frame_coverage=dict(found=1, scanned=1),
                     coverage=[dict(found=2, examined=2), dict(truncated=False)])
        self.assertIsNone(completed_report_pages(valid)[1])
        self.assertGreater(build_scope([valid])['counters']['proposed_excluded'], 0)
        for value in (True, '1', -1, None):
            scope = build_scope([dict(PAGE, features=dict(form=1, video=value))])
            self.assertEqual(scope['features_observed']['form'], 1)
            self.assertEqual(scope['counters']['proposed_excluded'], 0)

    def test_review_omissions_are_sealed(self):
        report = audit_html('<form><input autocomplete=email><input autocomplete=email></form>' * 7)
        sealed = oracle(report, [])
        self.assertEqual(sealed['redundant_questions_truncated'], 2)
        self.assertEqual(verify_record(sealed)['status'], 'verified')
        self.assertEqual(verify_record(dict(sealed, redundant_questions_truncated=1))['status'], 'tampered')

    def test_duplicate_signal_order(self):
        high = dict(signal='img_no_alt', count=3, severity='high')
        low = dict(high, count=1, severity='low')
        for pair in ([high, low], [low, high]):
            ambiguous = dict(PAGE, findings=pair)
            self.assertIn('error', budget.init(ambiguous))
            self.assertIn('error', budget.compare(budget.init(PAGE), ambiguous))
            with patch.object(gate, 'audit_html', side_effect=[PAGE, ambiguous]):
                result = gate.verdict('old', 'new')
                self.assertEqual((result['decision'], result['failed']), ('error', 'new'))
        active = dict(PAGE, findings=[high, dict(low, status='rejected')])
        self.assertEqual(budget.compare(budget.init(PAGE), active)['new_blocking_count'], 3)

    def test_policy_types(self):
        findings = budget.init(PAGE)
        structural = budget.init_structural(SNAP)
        for invalid in (dict(max_new=True), dict(max_new=-1), dict(max_new=0.5),
                        dict(review_date='2026-02-31'), dict(review_date=['2026'])):
            self.assertIn('error', budget.compare(dict(findings, **invalid), PAGE))
            self.assertIn('error', budget.compare_structural(dict(structural, **invalid), SNAP))
        for malformed in ({}, dict(findings, pages={}), dict(findings, blocking='high')):
            self.assertIn('error', budget.compare(malformed, PAGE))
        for invalid in (dict(elements=[{}]), dict(focus_order='abc'), dict(coverage_truncated=True)):
            self.assertIn('error', budget.init_structural(dict(SNAP, **invalid)))
            self.assertIn('error', budget.compare_structural(structural, dict(SNAP, **invalid)))


if __name__ == '__main__':
    unittest.main()
