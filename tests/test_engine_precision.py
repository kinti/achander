"""Small executable contracts for F01–F22. Run from any working directory."""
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
    def test_f17_label_content(self):
        for wrapper, field in (('<label>{}<input></label>', ''),
                               ('<label for=x>{}</label>', '<input id=x>')):
            for text in ('<span hidden>Name</span>', '<span aria-hidden=true>Name</span>',
                         '<span style="display:none">Name</span>', '<img hidden alt=Name src=x>'):
                self.assertIn('field_label', signals(wrapper.format(text) + field))
            for text in ('<img alt=Name src=x>', '<span>Name</span>'):
                self.assertNotIn('field_label', signals(wrapper.format(text) + field))

    def test_f18_duplicate_reference(self):
        control = '<button aria-labelledby=x></button>'
        empty = '<span id=x></span>'
        for source in ('<span id=x>Pay</span>', '<img id=x src=x alt=Pay>',
                       '<svg id=x><title>Pay</title></svg>'):
            result = signals(control + empty + source)
            self.assertIn('dup_id_referenced', result)
            self.assertIn('ctrl_name', result)
            self.assertNotIn('ctrl_name', signals(control + source + empty))

    def test_f19_meta_attributes(self):
        for markup in ('<meta data-name="viewport" content="user-scalable=no">',
                       '<meta name="viewport" data-content="user-scalable=no">',
                       '<meta name="viewport" content="not-user-scalable=no">',
                       '<template><meta name="viewport" content="user-scalable=no"></template>'):
            self.assertNotIn('zoom_no', signals(markup))
            self.assertEqual(autofix(markup)['fixed_html'], markup)
        raw = """<meta data-x='content="example"' content="width=device-width, maximum-scale=1" NAME=viewport>"""
        fixed = autofix(raw)['fixed_html']
        self.assertEqual(fixed, raw.replace(', maximum-scale=1', ''))
        self.assertNotIn('zoom_max', signals(fixed))
        self.assertEqual(autofix(fixed)['applied'], [])

    def test_f20_zoom_uncertain(self):
        for value in ('maximum-scale=1..5', 'maximum-scale=.', 'user-scalable=nothing',
                      'maximum-scale=1, user-scalable=unknown'):
            raw = f'<meta name="viewport" content="{value}">'
            self.assertEqual(autofix(raw)['fixed_html'], raw)
            self.assertEqual(autofix(raw)['applied'], [])
        bad = '<meta name="viewport" content="user-scalable=no">'
        good = '<meta name="viewport" content="width=device-width">'
        self.assertEqual(autofix(bad + good)['fixed_html'], bad + good)
        self.assertEqual(autofix(bad + bad)['fixed_html'], bad + bad)
        self.assertEqual(autofix(good + bad)['fixed_html'], good)

    def test_f21_language_scope(self):
        invalid = '<section lang=zzzzzz>'
        valid = '<span lang=en>Text</span>'
        self.assertNotIn('element_lang_invalid', signals(invalid + valid + '</section>Text'))
        self.assertIn('element_lang_invalid', signals(invalid + valid + '<b>Text</b></section>'))
        self.assertNotIn('element_lang_invalid', signals(invalid + '<span lang=en>Text</section>Text'))
        self.assertIn('element_lang_invalid', signals('<div xml:lang=zzzzzz><img alt=Name src=x></div>'))

    def test_f22_viewport_parity(self):
        from a11y_toolkit.a11ydom import audit_dom
        for value, expected in [('maximum-scale=2', set()), ('not-user-scalable=no', set()),
                                ('user-scalable=no, maximum-scale=1', {'zoom_no', 'zoom_max'}),
                                ('user-scalable=0.5', {'zoom_no'}), ('maximum-scale=1..5', {'zoom_max'})]:
            static = audit_html(page(f'<meta name="viewport" content="{value}">'))
            rendered = audit_dom({'viewport': value})
            for report in (static, rendered):
                keys = [f['signal'] for f in report['findings']]
                self.assertEqual({key for key in keys if key.startswith('zoom_')}, expected)

    def test_f12_role_names_are_local(self):
        for attrs in ('', ' id="same"', ' id=""'):
            for names in [('News', ''), ('', 'News'), ('', ''), ('News', 'Offers')]:
                with self.subTest(attrs=attrs, names=names):
                    body = ''.join(f'<div role="checkbox"{attrs}>{name}</div>' for name in names)
                    self.assertEqual(signals(body).get('field_label', 0), names.count(''))
        self.assertEqual(signals('<div role="textbox">Value</div>')['field_label'], 1)

    def test_f13_placeholder_needs_an_actual_alternative(self):
        field = '<input id=x placeholder="Email">'
        for body in ('<label for=x></label>' + field, '<label>' + field + '</label>',
                     '<textarea aria-labelledby=missing placeholder="Email"></textarea>',
                     '<input aria-label=" " placeholder="Email">'):
            self.assertEqual(signals(body).get('placeholder_only'), 1, body)
        for body in ('<label for=x>Email</label>' + field, '<label>Email' + field + '</label>',
                     '<input aria-labelledby=y placeholder="Email"><span id=y>Email</span>',
                     '<input type=checkbox placeholder="Email">', '<input placeholder=" ">'):
            self.assertNotIn('placeholder_only', signals(body), body)
        self.assertIn('field_label', signals('<input type=checkbox placeholder="Email">'))

    def test_f14_nested_group_ownership(self):
        radios = '<input type=radio name=q>' * 2
        outer = '<div role=radiogroup aria-label="Choose">'
        for inner in ('<div role=group></div>', '<div role=group aria-label=" "></div>'):
            self.assertNotIn('fieldset_missing', signals(outer + inner + radios + '</div>'))
        self.assertIn('fieldset_missing', signals(outer + '</div>' + radios))
        self.assertIn('fieldset_missing', signals('<div role=group aria-label=" ">' + radios + '</div>'))
        self.assertIn('fieldset_missing', signals('<br role=group aria-label="X">' + radios))

    def test_f15_link_name_identity(self):
        pair = ('<a href="/a" aria-label="Read more A">Read more</a>'
                '<a href="/b" aria-labelledby="b">Read more</a><span id=b>Read more B</span>')
        self.assertNotIn('same_name_links', signals(pair))
        self.assertEqual(signals(pair)['generic_link'], 2)
        self.assertIn('same_name_links', signals(pair.replace('Read more B', 'Read more A')))
        self.assertIn('same_name_links', signals(pair.replace('aria-labelledby="b"', 'aria-label="Read more A"')))
        long = ''.join(f'<a href="/{i}">{"x" * 60}{i}</a>' for i in range(2))
        self.assertNotIn('same_name_links', signals(long))
        images = '<a href="/a"><img alt="Map"></a><a href="/b">Map</a>'
        self.assertIn('same_name_links', signals(images))
        self.assertNotIn('same_name_links', signals(images.replace('/b', '/a')))

        mixed = '<a href="/1">Plan <img alt="A"></a><a href="/2">Plan <img alt="B"></a>'
        self.assertNotIn('same_name_links', signals(mixed))
        self.assertIn('same_name_links', signals(mixed.replace('alt="B"', 'alt="A"')))
        self.assertNotIn('same_name_links', signals(mixed.replace('Plan <img alt="B">', '<img alt="A"> Plan')))
        hidden = '<a href="/1">Map<img hidden alt="A"></a><a href="/2">Map</a>'
        self.assertIn('same_name_links', signals(hidden))

    def test_f16_link_context(self):
        body = ('<p><a href="/a">More</a></p>' * 7
                + '<ul><li><span><a href="/b?secret=1">More</a></span></li></ul>')
        for lang in ('es', 'en'):
            findings = {f['signal']: f for f in audit_html(page(body), lang=lang)['findings']}
            same = findings['same_name_links']
            self.assertEqual(same['count'], 1)
            self.assertEqual(len(same['paths']), 1)
            left, right = same['link_contexts'][0]
            self.assertEqual(left['path'], same['paths'][0])
            self.assertTrue(left['context_path'].endswith('p:nth-of-type(1)'))
            self.assertTrue(right['context_path'].endswith('li:nth-of-type(1)'))
            self.assertNotIn('secret', str(same))
            generic = findings['generic_link']
            self.assertEqual(generic['count'], 8)
            self.assertEqual(len(generic['link_contexts']), 5)
        plain = '<a href="/1">More</a><a href="/2">More</a>'
        same = next(f for f in audit_html(page(plain))['findings'] if f['signal'] == 'same_name_links')
        self.assertIsNone(same['link_contexts'][0][0]['context_path'])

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
