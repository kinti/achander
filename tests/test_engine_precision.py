"""Small executable contracts for F01–F11. Run from any working directory."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11ybudget, a11ygate
from a11y_toolkit.a11yaudit import audit_html
from a11y_toolkit.a11yfix import autofix


def page(body):
    return ('<!doctype html><html lang="en"><head><title>Home page</title></head>'
            '<body><main><h1>Home</h1>' + body + '</main></body></html>')


def signals(body):
    return {f['signal']: f['count'] for f in audit_html(page(body))['findings']}


class EnginePrecision(unittest.TestCase):
    def test_f01_literal_data(self):
        sample = '<meta name="viewport" content="user-scalable=no"><input type="email">'
        for tag in ('textarea', 'title', 'script', 'style', 'iframe', 'xmp'):
            original = f'<{tag}>{sample}</{tag}>'
            result = autofix(original)
            self.assertEqual(result['fixed_html'], original)
            self.assertEqual(result['applied'], [])
        self.assertEqual(autofix('<textarea>' + sample)['fixed_html'], '<textarea>' + sample)
        original = '<form><textarea required>' + sample + '</textarea></form>'
        fixed = autofix(original)['fixed_html']
        self.assertIn('>' + sample + '</textarea>\n<p', fixed)
        self.assertEqual(autofix(fixed)['fixed_html'], fixed)

    def test_f01_real_viewport_and_literal(self):
        meta = '<meta name="viewport" content="user-scalable=no">'
        literal = '<textarea>' + meta + '</textarea>'
        self.assertEqual(autofix(literal + meta)['fixed_html'], literal)
        for lang in ('en', 'es'):
            source = '<textarea/>' + meta
            result = autofix(source, lang=lang)
            self.assertEqual(result['fixed_html'], source)
            self.assertTrue(result['error'])

    def test_f01_cli_preserves_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / 'source.html', Path(tmp) / 'result.html'
            data = page('<textarea aria-label="Code">\r\n<input type=email>\r\n</textarea>')
            src.write_bytes(data.encode())
            command = [sys.executable, '-m', 'a11y_toolkit.a11y', 'fix',
                       '--file', str(src), '-o', str(dst)]
            root = Path(__file__).resolve().parents[1]
            subprocess.run(command, cwd=root, check=True, capture_output=True)
            self.assertEqual(dst.read_bytes(), src.read_bytes())
            src.write_bytes(b'\xff')
            self.assertEqual(subprocess.run(command, cwd=root, capture_output=True).returncode, 1)
            self.assertEqual(dst.read_bytes(), data.encode())

    def test_f02_first_control(self):
        self.assertEqual(signals('<label>Name<input><input></label>')['field_label'], 1)
        self.assertNotIn('field_label', signals('<label>Name<input type=hidden><input></label>'))
        self.assertNotIn('field_label', signals('<label for=x>Name<input id=x></label>'))

    def test_f03_hidden_reference(self):
        button = '<button aria-labelledby=x></button>'
        for attr in ('hidden', 'aria-hidden=true', 'style="display:none"'):
            self.assertIn('ctrl_name', signals(button + f'<span id=x><span {attr}>Buy</span></span>'))
            self.assertNotIn('ctrl_name', signals(button + f'<span id=x {attr}>Buy</span>'))

    def test_f04_image_text(self):
        body = '<button aria-labelledby=x></button><span id=x><img src=x alt=Buy></span>'
        self.assertNotIn('ctrl_name', signals(body))
        self.assertIn('ctrl_name', signals(body.replace('<img', '<img hidden')))

    def test_f05_first_id(self):
        label = '<label for=x>Name</label>'
        for element in ('<div id=x></div>', '<input type=hidden id=x>'):
            self.assertIn('label_orphan', signals(label + element))
            self.assertIn('field_label', signals(label + element + '<input id=x>'))
        self.assertNotIn('label_orphan', signals(label + '<output id=x></output>'))

    def test_f06_empty_for(self):
        for attr in ('for', 'for=""'):
            result = signals(f'<label {attr}>Name<input></label>')
            self.assertIn('field_label', result)
            self.assertEqual(result['label_orphan'], 1)

    def test_f07_form_owner(self):
        radio = '<input type=radio name=x aria-label=Choice>'
        self.assertNotIn('fieldset_missing', signals(('<form>' + radio + '</form>') * 2))
        external = radio.replace('input', 'input form=f')
        self.assertIn('fieldset_missing', signals(external + '<form id=f>' + radio + '</form>'))
        self.assertNotIn('fieldset_missing', signals(external + '<form>' + radio + '</form><form id=f></form>'))

    def test_f08_total(self):
        for n in (39, 40, 41, 60):
            self.assertEqual(signals(''.join(f'<label for=x{i}>Name</label>' for i in range(n)))['label_orphan'], n)

    def compare_images(self, before, after, count):
        old, new = page(before), page(after)
        decision = a11ygate.verdict(old, new)['decision']
        self.assertEqual(decision, 'block' if count else 'allow')
        baseline = a11ybudget.init(audit_html(old))
        result = a11ybudget.compare(baseline, audit_html(new))
        self.assertEqual(result['new_blocking_count'], count)
        return result

    def test_f09_growth(self):
        logo = '<img id=logo src=a>'
        self.compare_images(logo, logo + '<img id=map src=b>', 1)
        self.compare_images(logo, '<img alt="Mountain landscape" src=b>' + logo, 0)

    def test_f10_identity(self):
        result = self.compare_images('<img id=logo src=a>', '<img id=map src=b>', 1)
        self.assertEqual(result['resolved'], ['img_no_alt'])
        self.compare_images('<img src=a>', '<img id=map src=a>', 0)

    def test_f11_tokens(self):
        for tag in ('<input type=email data-autocomplete=off>', '<INPUT TYPE="email">'):
            fixed = autofix(tag)['fixed_html']
            self.assertIn(' autocomplete="email"', fixed)
            self.assertEqual(autofix(fixed)['fixed_html'], fixed)
        for tag in ('<input type=email AUTOCOMPLETE=off>', '<input type=hidden name=email>',
                    '<input type=checkbox name=email>', '<input-box type=email>'):
            self.assertEqual(autofix(tag)['fixed_html'], tag)


if __name__ == '__main__':
    unittest.main()
