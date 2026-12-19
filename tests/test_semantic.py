"""F57–F59. Observations must never become automatic semantic verdicts."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11yaudit import audit_html
from a11y_toolkit.a11ysemantic import collect
from bench.semantic_act import replay
from bench.adjudicate import combine


class Semantic(unittest.TestCase):
    def test_title_context(self):
        html = ('<title>Search for CAFÉ</title><p hidden>private</p><script>hidden</script>'
                '<template>secret</template><h1>Café</h1><p>' + 'x'*900 + '</p>')
        normal = audit_html(html)
        report = audit_html(html, review_context=True)
        self.assertNotIn('review_excerpt', normal)
        self.assertEqual(normal, {k: v for k, v in report.items() if k not in ('review_excerpt', 'review_context')})
        row, = collect(report)['evidence']
        self.assertEqual(row['shared_tokens'], ['café'])
        self.assertEqual(row['result'], 'cantTell')
        self.assertEqual(row['excerpt'], 'Café ' + 'x'*595)

    def test_resource_isolation(self):
        report = audit_html('<title>Failed Example</title><img src="https://example.test/a" alt="Answer">')
        with patch('subprocess.run') as run:
            data = collect(report, rules=['0va7u6'])
            run.assert_not_called()
        self.assertNotIn('Failed Example', str(data))
        self.assertNotIn('Answer', str(data))
        self.assertNotIn('example.test', str(data))
        self.assertEqual(data['evidence'][0]['ocr_status'], 'not_supplied')
        with self.assertRaises(ValueError):
            collect(report, {'unknown': 'x'})

    def test_reading_does_not_decide(self):
        report = audit_html('<img src="a" alt="Café">')
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / 'image.png'
            image.write_bytes(b'\x89PNG\r\n\x1a\n')
            assets = {q['question_id']: image for q in report['questions']}
            header = b'level\tconf\ttext\n'
            word = '5\t1\t1\t1\t1\t1\t1\t1\t1\t1\t93.5\tCAFÉ\n'.encode()
            for payload, expected in [(header + word, 'text'), (header, 'empty'), (b'bad', 'unavailable')]:
                with patch('subprocess.run') as run:
                    run.return_value.stdout = payload
                    rows = collect(report, assets, 'glg+spa')['evidence']
                    run.assert_called_once()
                self.assertEqual(len(rows), 2)
                for row in rows:
                    self.assertEqual(row['result'], 'cantTell')
                    self.assertEqual(row['ocr_status'], expected)
                if expected == 'text':
                    self.assertEqual(rows[0]['median_word_confidence'], 93.5)
                    self.assertEqual(rows[0]['shared_tokens'], ['café'])
            with patch('subprocess.run', side_effect=subprocess.TimeoutExpired('ocr', 12)):
                self.assertEqual(collect(report, assets)['evidence'][0]['ocr_status'], 'unavailable')
            image.write_text('<svg/>', encoding='utf-8')
            with self.assertRaises(ValueError):
                collect(report, assets)

    def test_compare(self):
        report = audit_html('<img src="a" alt="Logo">')
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / 'figure.png'
            image.write_bytes(b'\x89PNG\r\n\x1a\n')
            assets = {q['question_id']: image for q in report['questions']}
            header = b'level\tconf\ttext\n'
            word = b'5\t1\t1\t1\t1\t1\t1\t1\t1\t1\t90\tlogo\n'
            for third, expected in [(header + word, 'same_text'), (header, 'different'),
                                    (b'bad', 'incomplete')]:
                with patch('subprocess.run') as run:
                    run.side_effect = [subprocess.CompletedProcess([], 0, stdout=x)
                                       for x in (header + word, header + word, third)]
                    rows = collect(report, assets, compare=True)['evidence']
                    self.assertEqual(run.call_count, 3)
                for row in rows:
                    self.assertEqual(row['ocr_agreement'], expected)
                    self.assertEqual(row['result'], 'cantTell')
                    self.assertEqual(len(row['readings']), 3)

    def test_multilingual_hints(self):
        for lang, title, h1 in [('en', 'Home', 'Search results'), ('es-ES', 'Inicio', 'Resultados'),
                                ('gl', 'Páxina', 'Resultados da busca')]:
            html = (f'<html lang="{lang}"><title>{title}</title><h1>{h1}</h1>'
                    '<a href="/"><img src="x" alt="Logo" itemprop="logo"></a>')
            rows = {r['rule']: r for r in collect(audit_html(html, review_context=True))['evidence']}
            self.assertEqual(rows['c4a8a4']['review_hints'],
                             ['generic_title', 'search_context_only_in_heading'])
            self.assertIn('check_control_purpose', rows['qt1vmo']['review_hints'])
            self.assertIn('author_logo_property', rows['0va7u6']['review_hints'])
            self.assertNotIn('logo_term_in_name', rows['0va7u6']['review_hints'])
            self.assertTrue(all(r['result'] == 'cantTell' for r in rows.values()))

    def test_adjudication(self):
        cases = [dict(id=str(n), target='#a', sha256=str(n)*64, criterion='1.1.1') for n in range(2)]
        a = [dict(id=str(n), label='failure', observation='missing') for n in range(2)]
        b = [a[0], dict(id='1', label='control', observation='decorative')]
        self.assertEqual(combine(cases, a, b, []), (None, ['1']))
        gold, pending = combine(cases, a, b, [dict(b[1], observation='verified decoration')])
        self.assertFalse(pending)
        self.assertEqual(gold[1]['decision'], 'control')
        self.assertNotIn('observation', gold[1])
        for invalid in ([a[0]], [b[1], b[1]], [dict(b[1], observation=' ')]):
            with self.assertRaises(ValueError):
                combine(cases, a, b, invalid)

    @unittest.skipUnless(os.environ.get('A11Y_ACT_REPO'), 'requires the pinned ACT corpus')
    def test_known_replay(self):
        result = replay(Path(os.environ['A11Y_ACT_REPO']))
        self.assertEqual(result['automatic'], {'earl:inapplicable': 13, 'earl:cantTell': 25})
        self.assertEqual(result['replay_matches'], 38)


if __name__ == '__main__':
    unittest.main()
