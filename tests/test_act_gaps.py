"""Regression cases for F52–F56 and the frozen ACT gap inventory."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from a11y_toolkit.a11yaudit import audit_html
from a11y_toolkit.a11ydom import _state_change_prompts, _TEXT_OBSERVER, audit_dom
from bench import holdout, panel, reserve


class Gaps(unittest.TestCase):
    def test_inventory(self):
        rows = panel.read_panel()
        gaps = panel.gap_inventory(rows)
        self.assertEqual(len(gaps), 37)
        self.assertEqual(len({r['sha256'] for r in gaps}), 36)
        self.assertEqual(sum(r['status'] == 'approved' for r in gaps), 6)
        self.assertEqual(sum(r['review'] == 'oracle' for r in gaps), 8)
        next(r for r in rows if r['example'] == gaps[0]['example'])['sha256'] = 'bad'
        with self.assertRaises(ValueError):
            panel.gap_inventory(rows)

    def test_responsive(self):
        for body, origin in [
            ('<img alt="Map" srcset="map.png 1x, large.png 2x">', 'srcset'),
            ('<picture><source srcset="map.png 2x"><img alt="Map"></picture>', 'picture')
        ]:
            for lang in ('es', 'en'):
                qs = audit_html(body, lang=lang)['questions']
                self.assertEqual({q['rule'] for q in qs}, {'qt1vmo', '0va7u6'})
                self.assertEqual([(q['resource_origin'], q['src']) for q in qs], [(origin, 'map.png')]*2)
        for html in ('<picture><source srcset="x"></picture><img alt="Map">',
                     '<picture><img alt="Map"><source srcset="late"></picture>',
                     '<img srcset=" , " alt="Map">', '<img hidden srcset="x" alt="Map">',
                     '<picture><template><source srcset="x"></template><img alt="Map"></picture>'):
            self.assertEqual(audit_html(html)['questions'], [])
        qs = audit_html('<img src="fallback" srcset="x 2x" alt="Map">')['questions']
        self.assertEqual([q['src'] for q in qs], ['fallback', 'fallback'])

    def test_reserve(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            html, sample, out = root/'a.html', root/'sample.json', root/'reserve'
            html.write_text('<img id="a"><img id="b">', encoding='utf-8')
            inputs = [dict(file=str(html), target=target, criterion=criterion)
                      for target, criterion in [('#a', '1.1.1'), ('#b', '1.1.1'), ('#a', '1.4.5')]]
            sample.write_text(json.dumps(inputs), encoding='utf-8')
            with patch.object(sys, 'argv', ['reserve', str(sample), str(out)]), \
                    patch.object(reserve, 'freeze', wraps=reserve.freeze) as capture:
                reserve.main()
                self.assertEqual(capture.call_count, 1)
            rows = json.loads((out/'manifest.json').read_text(encoding='utf-8'))
            self.assertEqual(len({r['id'] for r in rows}), 3)
            self.assertEqual(len({r['sha256'] for r in rows}), 1)
            for row in rows:
                blob = (out/'packages'/(row['id']+'.json')).read_bytes()
                self.assertEqual(hashlib.sha256(blob).hexdigest(), row['sha256'])
            labels = [dict(id=r['id'], first=v, second=v, decision=v)
                      for r, v in zip(rows, ['failure', 'control', 'control'])]
            self.assertTrue(holdout.score(rows, labels, [dict(r, outcome='silent') for r in rows])['complete'])
            sample.write_text(json.dumps(inputs * 2), encoding='utf-8')
            bad = root/'bad'
            result = subprocess.run([sys.executable, reserve.__file__, sample, bad], capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(bad.exists())

    def page(self):
        page = Mock()
        page.evaluate_handle.return_value.evaluate.return_value = True
        page.evaluate.side_effect = [None, 1, 2, ['1'], None, ['2']]
        return page

    def test_prompt_total_and_limit(self):
        for initial in (0, 19, 24):
            data = {'reviewPromptTotal': initial, 'reviewPrompts': [{}]*min(initial, 20)}
            page = self.page()
            _state_change_prompts(page, data)
            self.assertEqual(data['reviewPromptTotal'], initial+3)
            self.assertEqual(len(data['reviewPrompts']), min(initial+3, 20))
            page.evaluate_handle.return_value.dispose.assert_called_once()
            if initial == 0:
                self.assertEqual(audit_dom(data)['review_prompt_count'], 3)

    def test_failed_probe(self):
        page = self.page()
        page.evaluate.side_effect = [None, 1, ['1'], None, ['2']]
        page.keyboard.press.side_effect = RuntimeError('private detail')
        data = {}
        _state_change_prompts(page, data)
        result = audit_dom(data)
        self.assertEqual(result['review_prompt_count'], 2)
        self.assertEqual(result['state_probe_errors'], [{'kind':'state_list_key', 'reason':'RuntimeError'}])
        self.assertNotIn('private detail', str(result))
        page = self.page()
        page.evaluate_handle.side_effect = ValueError()
        data = {}
        _state_change_prompts(page, data)
        self.assertEqual(data['reviewPromptTotal'], 2)
        self.assertEqual(data['stateProbeErrors'][0]['kind'], 'state_text_change')

    @unittest.skipUnless(shutil.which('node'), 'requires Node')
    def test_same_length(self):
        js = "const document = {body:{innerText:'Precio 100 €'}}; const observe = " + _TEXT_OBSERVER
        js += """
const changed = observe();
if (changed()) throw Error();
document.body.innerText = 'Precio 200 €';
if (!changed()) throw Error();
"""
        subprocess.run(['node'], input=js, text=True, timeout=10, check=True)


if __name__ == '__main__':
    unittest.main()
