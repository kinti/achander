"""Offline cross-module regressions for the December audit."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from a11y_toolkit.a11yaudit import audit_html
from a11y_toolkit.a11ybudget import compare, init
from a11y_toolkit.a11ydiff import diff
from a11y_toolkit.a11yengines import matrix
from a11y_toolkit.a11yevidence import apply_scope, build_pack
from a11y_toolkit.a11ygate import old_version, verdict
from a11y_toolkit.a11yscope import build_scope
from a11y_toolkit.a11yvpat import generate_vpat
from a11y_toolkit.a11yopenacr import generate_openacr


class AuditClosure(unittest.TestCase):
    def test_incomplete(self):
        for unit, cap in [('<button aria-label="Save">Save</button>', 200),
                          ('<div aria-label="Name"></div>', 400)]:
            full = unit * cap
            self.assertEqual(verdict(full, full)['decision'], 'allow')
            for side, args in [('old', (full + unit, full)), ('new', (full, full + unit))]:
                result = verdict(*args)
                self.assertEqual((result['decision'], result['failed']), ('error', side))
        self.assertEqual(verdict(full, full + '<button aria-label="Pay">Cancel order</button>')['decision'], 'block')

    def test_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / 'folder'
            folder.mkdir()
            page = folder / 'a [1].html'
            page.write_text('<img>')
            for args in (['init', '-q'], ['add', '.'], ['commit', '-qm', 'sample']):
                subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.com',
                                '-c', 'commit.gpgsign=false', *args], cwd=root, check=True)
            for name in [str(page), page.name]:
                self.assertEqual(old_version(name, folder), '<img>')
            self.assertEqual(old_version('new.html', folder), '')

    def test_scope(self):
        page = audit_html('<main>Sample</main>')
        for reports in ([page, {'error': 'timeout'}], [{'reports': [page], 'page_errors': ['error']}],
                        [dict(page, coverage_truncated=True)], [page, None], [dict(page, http_status=503)]):
            scope = build_scope(reports)
            self.assertEqual(scope['counters']['proposed_excluded'], 0)
        self.assertGreater(build_scope([page])['counters']['proposed_excluded'], 0)

    def test_scope_conflicts(self):
        r = audit_html('<img src="pic.png">')
        original = build_pack([r])
        for answer, resolved in [('excluded', False), ({'status': 'excluded', 'reason': 'out'}, False),
                                 ({'status': 'excluded', 'reason': 'out', 'reviewer': 'R2'}, True)]:
            scope = build_scope([r], answers={'1.1.1': answer})
            for pack in (build_pack([r], scope=scope), apply_scope(original, scope)):
                row = next(i for i in pack['criteria'] if i['criterion'].startswith('1.1.1 '))
                self.assertEqual(row['original_status'], 'automated-fail')
                self.assertEqual(row['scope_resolved'], resolved)
                self.assertEqual(row['status'], 'not-applicable' if resolved else 'automated-fail')
            for export in (generate_vpat, generate_openacr):
                for args in ({'pack': original}, {'reports': [r]}):
                    result = export(product='Example', scope=scope, **args)
                    if resolved:
                        self.assertEqual(result['levels']['1.1.1'], 'not_applicable')
                    else:
                        self.assertEqual(result['scope_conflicts'], ['1.1.1'])

    def test_delta(self):
        old = ''.join(f'<input id="n{i}">' for i in range(6))
        new = old.replace('id="n5"', 'id="n5" aria-label="Name"') + '<input id="phone">'
        self.assertEqual(verdict(old, new)['decision'], 'block')
        self.assertFalse(compare(init(audit_html(old)), audit_html(new))['ok'])
        page = audit_html('<input>' * 7)
        base = init(page)
        self.assertIn('field_label', compare(base, page)['partial_identity'])
        self.assertIn('error', compare(dict(base, strict_identity=True), page))

    def test_roles(self):
        def snap(role):
            return dict(elements=[dict(key='#pay', name='Pay', role=role)], focus_order=['#pay'])
        self.assertFalse(diff(snap('button'), snap('link'))['ok'])
        result = matrix('fixture', capture=lambda u, e, a: snap('link' if e == 'webkit' else 'button'))
        self.assertFalse(result['ok'])
        self.assertTrue(result['divergences'][0]['role_changes'])

    def test_incomplete_matrix(self):
        for malformed in [{}, {'elements': []}, {'elements': [None], 'focus_order': []}]:
            def capture(url, name, auth, malformed=malformed):
                return malformed if name == 'webkit' else dict(elements=[], focus_order=[])
            result = matrix('fixture', capture=capture)
            self.assertEqual(len(result['pairs']), 1)
            self.assertFalse(result['complete'] or result['ok'])

    def test_reviewers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = [dict(id='case', sha256='a'*64, target='main', criterion='1.1.1')]
            (root/'manifest').write_text(json.dumps(data))
            for name, label in [('left', 'control'), ('right', 'failure'), ('third', 'control')]:
                (root/name).write_text(json.dumps([dict(id='case', label=label, observation='example')]))
            digest = hashlib.sha256((root/'manifest').read_bytes()).hexdigest()
            for third, reviewer, expected in [('left', 'C', 2), ('third', 'a', 2), ('third', 'C', 0)]:
                cmd = [sys.executable, str(ROOT/'bench/adjudicate.py'), 'manifest', 'left', 'right',
                       '--manifest-sha256', digest, '--decisions', third, '--reviewers', 'A', 'B', reviewer,
                       '--out', 'gold']
                result = subprocess.run(cmd, cwd=root, capture_output=True)
                self.assertEqual(result.returncode, expected, result.stderr)


if __name__ == '__main__':
    unittest.main()
