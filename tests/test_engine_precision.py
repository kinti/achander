"""Small executable contracts for F01–F39 and F67–F72. Run from any working directory."""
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


def findings(body):
    return {f['signal']: f for f in audit_html(page(body))['findings']}


class EnginePrecision(unittest.TestCase):
    def test_autocomplete_requires_explicit_full_name_hint(self):
        for hint in ('name', 'product_name', 'namespace', 'nombre', 'nombreProducto'):
            markup = f'<label>Product name<input name="{hint}"></label>'
            self.assertEqual(autofix(markup)['fixed_html'], markup)
        for hint in ('fullName', 'full_name', 'nombre-completo'):
            markup = f'<input id="{hint}">'
            fixed = autofix(markup)['fixed_html']
            self.assertIn('autocomplete="name"', fixed)
            self.assertEqual(autofix(fixed)['fixed_html'], fixed)

    def test_visibility_restores_control_not_excluded_subtree(self):
        button = '<button style="visibility:visible"></button>'
        wrapper = '<div style="visibility:hidden"><span>' + button + '</span></div>'
        self.assertIn('ctrl_name', signals(wrapper))
        self.assertEqual(audit_html(page(wrapper))['score'], audit_html(page(button))['score'])
        for attr in ('hidden', 'inert', 'aria-hidden="true"', 'style="display:none"',
                     'style="content-visibility:hidden"'):
            with self.subTest(attr=attr):
                self.assertNotIn('ctrl_name', signals(f'<div {attr}>{wrapper}</div>'))

    def test_f67_keyboard(self):
        for value in ('', 'invalid', '+'):
            result = findings(f'<div onclick="go()" tabindex="{value}">Go</div>')
            self.assertTrue(result['click_nonfocusable']['paths'][-1].endswith('div:nth-of-type(1)'))
        for value in ('-1', '0', '+1', '0x'):
            self.assertNotIn('click_nonfocusable', findings(f'<div onclick="go()" tabindex="{value}">Go</div>'))
        self.assertNotIn('click_nonfocusable', findings('<div onclick="go()" tabindex="bad"><button>Go</button></div>'))
        self.assertEqual(findings('<div role="future button"></div>'), findings('<div role="button"></div>'))
        self.assertNotIn('role_no_tabindex', findings('<div role="status button">OK</div>'))

    def test_f68_live_regions(self):
        click = '<div onclick="go()">Go</div>'
        for attrs in ('aria-live="off"', 'aria-live="typo"', 'role="status" aria-live="OFF"', 'role="button alert"'):
            result = findings(click + f'<div hidden {attrs}></div>')
            self.assertNotIn('live_region_hidden', result)
            self.assertIn('no_status_regions', result)
        for attrs in ('role="future status"', 'role=" LOG "', 'aria-live="POLITE"', 'role="alert" aria-live="bad"'):
            result = findings(click + f'<div hidden {attrs}></div>')
            self.assertEqual(result['live_region_hidden']['count'], 1)
            self.assertNotIn('no_status_regions', result)

    def test_f69_graphic_precedence(self):
        from a11y_toolkit.a11ylocate import locate
        for tag in ('button', 'iframe'):
            element = ('<button><img alt="Old" {}></button>' if tag == 'button'
                       else '<iframe title="Old" {}></iframe>')
            for ref, expected in (('x', 'Save'), ('missing', 'Store')):
                markup = element.format(f'aria-label="Store" aria-labelledby="{ref}"')
                html = page(markup + '<span id="x">Save</span>')
                self.assertTrue(locate(html, expected, role=tag)['found'], tag)
                self.assertFalse(locate(html, 'Old', role=tag)['found'], tag)

    def test_f70_gray_quantization(self):
        from a11y_toolkit.contrast import parse_color
        for n in range(101):
            self.assertEqual(parse_color(f'hsl(0 0% {n}%)'), parse_color(f'rgb({n}% {n}% {n}%)'), n)

    def test_f71_sample_distribution(self):
        from a11y_toolkit.contrast import sample_rgb, parse_color, ratio
        color = parse_color('#555555')
        for n in (1, 2, 20, 101, 256):
            data = bytes((i * 73) % 256 for i in range(3 * n))
            values = sorted(ratio(color, dict(zip('rgb', data[i:i+3]))) for i in range(0, len(data), 3))
            result = sample_rgb(n, 1, data, color, sample=1)
            for key, q in [('worst_ratio', 0), ('median_ratio', .5), ('p95_ratio', .95)]:
                self.assertEqual(result[key], round(values[round(q * (n - 1))], 2))

    def test_f72_grid(self):
        from a11y_toolkit.contrast import sample_rgb, parse_color
        black = parse_color('black')
        data = bytearray([255] * (100 * 101 * 3))
        data[-3:] = bytes(3)
        zone = sample_rgb(100, 101, data, black, sample=1)['worst_zone']
        self.assertEqual((zone['x'], zone['y'], zone['width'], zone['height']), (67, 68, 33, 33))
        data[:3] = bytes(3)
        zone = sample_rgb(100, 101, data, black, sample=40, exclude_text=True)['worst_zone']
        self.assertEqual(zone['pct_passes_aa'], 100)

    def test_paired_names(self):
        from bench.challenge import score, static
        result = score(64, static)
        self.assertEqual(result['exceptions'], [])
        self.assertEqual(len(result['families']), 7)
        for row in result['families'].values():
            self.assertEqual(row, dict(tp=64, tn=64, fp=0, fn=0, unknown=0))
        self.assertEqual(len(score(1, lambda *args: None)['exceptions']), 14)

    def test_role_boundaries(self):
        self.assertEqual(signals('<div role="checkbox"><b>Yes</b></div>'
                                 '<div role="checkbox"><span inert>No</span></div>'
                                 '<div role="textbox"><b>Value</b></div>')['field_label'], 2)
        self.assertNotIn('field_label', signals(
            '<div role="checkbox"><img alt="Yes" src="a.png"></div>'))

    def test_f28_trailing_slash(self):
        for tag in ('<input required value=/docs/>', '<input type=email value=/docs/>',
                    '<input type=email value=/docs/ />'):
            result = autofix('<form>' + tag + '</form>')
            self.assertIn('value=/docs/ ', result['fixed_html'])
            self.assertIn('data-a11yfx-err=', result['fixed_html'])
        self.assertIn('type="email" autocomplete=', autofix('<input type="email"/>')['fixed_html'])

    def test_f29_native_button_names(self):
        from a11y_toolkit.a11ylocate import locate
        for markup in ('<label for=x>Pay</label><button id=x></button>',
                       '<label>Pay<button></button></label>', '<input type=button value=Pay>',
                       '<label for=x>Pay</label><input id=x type=button>',
                       '<button id=x></button><label for=x>Pay</label>'):
            self.assertNotIn('ctrl_name', signals(markup))
            self.assertTrue(locate(markup, 'Pay', role='button')['found'], markup)
        for markup in ('<button alt=Pay></button>', '<a href="/" alt=Pay></a>',
                       '<label hidden for=x>Pay</label><button id=x></button>',
                       '<label for=x><span hidden>Pay</span></label><button id=x></button>'):
            self.assertIn('ctrl_name', signals(markup))
            self.assertFalse(locate(markup, 'Pay')['found'])

    def test_decorative_image_content(self):
        from a11y_toolkit.a11ylocate import locate
        for role in ('none', 'presentation'):
            icon = f'<img src="p.png" role="{role}" alt="Pay">'
            for body in ('<button>{}</button>', '<a href="/">{}</a>',
                         '<label for=x>{}</label><button id=x></button>',
                         '<button aria-labelledby=x></button><span id=x>{}</span>'):
                with self.subTest(role=role, body=body):
                    self.assertIn('ctrl_name', signals(body.format(icon)))
            self.assertFalse(locate('<button>' + icon + '</button>', 'Pay', role='button')['found'])
            for attr in ('aria-label="Pay"', 'tabindex="0"', 'tabindex="-1"'):
                html = '<button>' + icon.replace('<img ', f'<img {attr} ') + '</button>'
                self.assertNotIn('ctrl_name', signals(html))
            result = locate('<button>Save' + icon + '</button>', 'Save', role='button')
            self.assertEqual(result['matches'][0]['name'], 'Save')

    def test_graphic_order_across_control_roles(self):
        from a11y_toolkit.a11ylocate import locate
        for tag, attrs, role in (('button', '', 'button'), ('a', 'href="/"', 'link'),
                                 ('div', 'role=button', 'button'), ('span', 'role=link', 'link')):
            body = 'Pay<img alt="by"><svg><title>card</title></svg>now'
            html = f'<{tag} {attrs}>{body}</{tag}>'
            result = locate(html, 'Pay by card now', role=role)
            self.assertTrue(result['found'], html)
            self.assertEqual(result['matches'][0]['name'], 'Pay by card now')

    def test_svg_resource_is_not_button_content(self):
        from a11y_toolkit.a11ylocate import locate
        for fragment in ('<desc>Pay</desc>', '<metadata>Pay</metadata>',
                         '<defs><title>Pay</title></defs>',
                         '<symbol><title>Pay</title></symbol>',
                         '<clipPath><text>Pay</text></clipPath>',
                         '<mask><text>Pay</text></mask>',
                         '<linearGradient><title>Pay</title></linearGradient>'):
            with self.subTest(fragment=fragment):
                svg = f'<svg id="icon">{fragment}</svg>'
                html = f'<button>{svg}</button>'
                self.assertIn('ctrl_name', signals(html))
                self.assertFalse(locate(html, 'Pay', role='button')['found'])
                self.assertIn('ctrl_name', signals('<button aria-labelledby="icon"></button>' + svg))
                self.assertNotIn('ctrl_name', signals('<button>Save' + svg + '</button>'))

    def test_svg_names_and_order(self):
        from a11y_toolkit.a11ylocate import locate
        for fragment, expected in (
                ('<svg><title>Pay</title></svg>', 'Pay'),
                ('<svg aria-label="Pay"><title>Wrong</title></svg>', 'Pay'),
                ('<svg aria-labelledby="m"><title>Wrong</title><desc id="m">Pay</desc></svg>', 'Pay'),
                ('<svg aria-labelledby="missing"><title>Pay</title></svg>', 'Pay'),
                ('<svg><title>Pay</title></svg>now', 'Pay now'),
                ('Pay<svg><title>by</title></svg>card', 'Pay by card'),
                ('Pay<img alt="by">card', 'Pay by card'),
                ('<svg aria-hidden="true"><title>Wrong</title></svg>Pay', 'Pay'),
                ('<svg><text>Pay</text></svg>', 'Pay')):
            with self.subTest(fragment=fragment):
                html = '<button>' + fragment + '</button>'
                self.assertNotIn('ctrl_name', signals(html))
                result = locate(html, expected, role='button')
                self.assertTrue(result['found'], result)
                self.assertEqual(result['matches'][0]['name'], expected)

    def test_hidden_native_labels_do_not_name(self):
        # Native Chromium (two builds, accessibility tree read through CDP,
        # 2026-12-31): an associated label that is hidden yields an empty
        # name, with no fallback to the control's own content. Only the
        # clipped "screen-reader-only" technique keeps naming the control.
        from a11y_toolkit.a11ylocate import locate
        button = '<button id=x></button>'
        for label in ('<label hidden for=x>Pay</label>',
                      '<label for=x style="display:none"><b>Pay</b></label>',
                      '<label for=x style="visibility:hidden">Pay</label>',
                      '<label aria-hidden=true for=x>Pay</label>',
                      '<div hidden><label for=x>Pay</label></div>',
                      '<label hidden for=x><img alt=Pay></label>',
                      '<label hidden for=x><span hidden>Pay</span></label>',
                      '<label hidden for=y>Pay</label>',
                      '<label hidden for=x> </label>',
                      '<label for=x><img hidden alt=Pay></label>',
                      '<label for=x><span hidden>Pay</span></label>',
                      '<template><label hidden for=x>Pay</label></template>'):
            for markup in (label + button, button + label):
                with self.subTest(markup=markup):
                    self.assertIn('ctrl_name', signals(markup))
                    self.assertFalse(locate(markup, 'Pay', role='button')['found'])
        for style in ('position:absolute;width:1px;height:1px;overflow:hidden;'
                      'clip:rect(0 0 0 0)',
                      'width:1px;height:1px;overflow:hidden;clip-path:inset(50%)'):
            markup = f'<label for=x style="{style}">Pay</label>' + button
            with self.subTest(style=style):
                self.assertNotIn('ctrl_name', signals(markup))
                self.assertTrue(locate(markup, 'Pay', role='button')['found'])

    def test_f29_label_order(self):
        from a11y_toolkit.a11ylocate import locate
        markup = ('<label for=x>Pay</label><label>by<button id=x><b>Skip</b></button></label>'
                  '<label for=x>card</label>')
        self.assertEqual(locate(markup, 'Pay by card')['confidence'], 'high')
        self.assertFalse(locate(markup, 'Skip')['found'])
        raw = '<label for=x>Name</label><input id=x><input id=x>'
        self.assertEqual(locate(raw, 'Name')['count'], 1)

    def test_f30_shared_reference_names(self):
        from a11y_toolkit.a11ylocate import locate
        for target in ('<span id=x role=img aria-label=Pay></span>',
                       '<button id=x aria-label=Pay></button>'):
            markup = '<button aria-labelledby=x></button>' + target
            self.assertNotIn('ctrl_name', signals(markup))
            self.assertEqual(locate(markup, 'Pay')['count'], 2)
        markup = '<div role=checkbox>Terms</div><div role=checkbox></div>'
        self.assertEqual(locate(markup, 'Terms')['count'], 1)
        self.assertEqual(signals(markup)['field_label'], 1)
        self.assertFalse(locate('<div role=textbox>Terms</div>', 'Terms')['found'])

    def test_f31_complete_locator(self):
        from a11y_toolkit.a11ylocate import locate, MAX_HTML
        prefix = 'x' * 120
        markup = ''.join(f'<button>{prefix}{suffix}</button>' for suffix in ('A', 'B'))
        result = locate(markup, prefix + 'B')
        self.assertEqual(result['selector'], 'button:nth-of-type(2)')
        self.assertEqual(result['confidence'], 'high')
        self.assertEqual(len(result['matches'][0]['name']), 120)
        self.assertTrue(locate(markup, prefix)['ambiguous'])
        button = '<button>Pay</button>'
        result = locate(button + ' ' * MAX_HTML + button, 'Pay', lang='es')
        self.assertIn('error', result)
        self.assertIsNone(result['selector'])
        result = locate(button * 100, 'Pay')
        self.assertEqual((result['count'], len(result['matches'])), (100, 10))

    def test_f32_transparency(self):
        from a11y_toolkit.contrast import pair, parse_color, suggest
        for color in ('transparent', '#0000', 'rgb(0 0 0 / 0%)'):
            self.assertEqual(pair(color, 'white', False)['ratio'], 1)
        self.assertEqual(parse_color('#abcd'), parse_color('#aabbccdd'))
        self.assertEqual(suggest(parse_color('white'), parse_color('#0000')),
                         pair('white', '#0000')['aa_suggestion'])
        self.assertEqual(pair('rgb(50% 50% 50%)', 'white')['text'], '#808080')
        result = pair('rgb(118.9 118.9 118.9)', 'white')
        self.assertEqual(result['text'], '#777777')
        self.assertFalse(result['verdicts'][0]['passes'])

    def test_f33_invalid_color_is_not_a_measurement(self):
        from a11y_toolkit.contrast import pair, parse_color
        for color in ('rgb(0 0 0 / )', 'rgba(0 0 0 / NaN)', 'rgb(1 2 3 4 5)',
                      'rgb(1,,2,3)', 'rgb(1 2 3 1)', 'rgb(0,0,0 / 1)',
                      'hsl(0 0% 50% / 10%%)', 'hsl(inf 0% 0%)', 'rgb(1e500 0 0)', None):
            self.assertIsNone(parse_color(color), color)
            self.assertIn('error', pair(color, 'white'))

    def test_f34_image_lookup(self):
        from a11y_toolkit.contrast import sample_rgb, parse_color, ratio
        color = parse_color('#555555')
        for channel in range(256):
            data = bytes([channel] * 3)
            expected = ratio(color, dict(zip('rgb', data)))
            self.assertEqual(sample_rgb(1, 1, data, color)['worst_ratio'], round(expected, 2))

    def test_f23_no_unreported_form_mutation(self):
        for body in ('<input>', '<input disabled required>', '<input type=hidden required>',
                     '<input readonly required>', '<input data-required=false>',
                     '<input aria-required=true>', '<select><option>required</option></select>',
                     '<textarea>required</textarea>', '<input placeholder="min=3">'):
            raw = '<form>' + body + '</form>'
            result = autofix(raw)
            self.assertEqual(result['fixed_html'], raw)
            self.assertFalse(result['applied'])
        raw = '<template><form><input type=email required></form></template>'
        self.assertEqual(autofix(raw)['fixed_html'], raw)

    def test_f24_preserve_descriptions(self):
        for attrs in ('aria-describedby=hint', "ARIA-DESCRIBEDBY = 'hint'", 'aria-describedby="hint"'):
            raw = '<form><input required data-aria-describedby="keep" ' + attrs + '></form>'
            fixed = autofix(raw)['fixed_html']
            field = fixed.split('>', 1)[1].split('>', 1)[0].lower()
            self.assertEqual(field.count(' aria-describedby='), 1)
            self.assertIn('data-aria-describedby="keep"', field)
            self.assertIn('aria-describedby="hint a11yfx-e-1-1"', field)
            self.assertEqual(autofix(fixed)['fixed_html'], fixed)

    def test_f25_form_owner_and_external_field(self):
        field = '<input form=target required>'
        target = '<form id=target></form>'
        for raw in (field + target, target + field, '<form>' + field + '</form>' + target):
            fixed = autofix(raw)['fixed_html']
            self.assertIn('<form id=target data-a11yfx>', fixed)
            self.assertNotIn('<form data-a11yfx>', fixed)
            self.assertIn('data-a11yfx-err=', fixed)
        for raw in (field + target * 2, field + '<form id=target novalidate></form>',
                    '<form>' + field + '</form>'):
            self.assertEqual(autofix(raw)['fixed_html'], raw)
        self.assertIn('data-a11yfx-err=', autofix('<form><input type=email></form>')['fixed_html'])

    def test_f26_exact_patch_replay(self):
        from a11y_toolkit.a11ypatches import build, apply_patches
        html = '<title></title><img src=x>'
        record = build(html, title='First')['patch_set']
        self.assertEqual(apply_patches(html, record)['verification_scope'], 'fixed_html')
        for change in (dict(params=dict(record['params'], title='Other')), dict(params=['bad']),
                       dict(params=None), dict(count=True), dict(count=9), dict(not_applied=[]),
                       dict(fixed_sha256='0' * 64), dict(format='a11y-patches/1')):
            result = apply_patches(html, dict(record, **change))
            self.assertEqual(result['status'], 'mismatch', change)
            self.assertNotIn('fixed_html', result)
        legacy = dict(record, format='a11y-patches/1')
        del legacy['fixed_sha256']
        self.assertEqual(apply_patches(html, legacy)['verification_scope'], 'fixes')

    def test_f27_patch_cli(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            src, dst, record = [Path(tmp) / name for name in ('in.html', 'out.html', 'set.json')]
            root = Path(__file__).resolve().parents[1]
            command = [sys.executable, '-m', 'a11y_toolkit.a11y', 'patches', '--file', str(src),
                       '--fixed', str(dst), '--lang', 'es']
            src.write_bytes(b'<html lang="es">\r\n</html>')
            subprocess.run(command + ['-o', str(record)], cwd=root, capture_output=True, check=True)
            self.assertEqual(dst.read_bytes(), src.read_bytes())
            dst.write_bytes(b'keep')
            src.write_bytes(b'<html lang="es">\n</html>')
            result = subprocess.run(command + ['--verify', str(record)], cwd=root, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stdout)['status'], 'stale')
            src.write_bytes(b'\xff')
            self.assertEqual(subprocess.run(command, cwd=root, capture_output=True).returncode, 1)
            self.assertEqual(dst.read_bytes(), b'keep')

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
