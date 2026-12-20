"""Static keyboard evidence, with paired controls. No browser required."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11yaudit import _Auditor, audit_html


def findings(html):
    return {f['signal']: f for f in audit_html(html)['findings']}


class KeyboardStatic(unittest.TestCase):
    def test_svg_count_and_paths(self):
        svg = '<svg role="button"><title>Save</title></svg>'
        parser = _Auditor()
        parser.feed(svg)
        self.assertFalse(parser._ctrl)
        self.assertEqual(findings(svg + '<button></button>')['ctrl_name']['paths'],
                         ['button:nth-of-type(1)'])
        for n in (1, 2):
            issue = findings(svg * n)['role_no_tabindex']
            self.assertEqual(issue['count'], n)
            self.assertEqual(len(set(issue['paths'])), n)

    def test_custom_roles(self):
        for tag in ('svg', 'span', 'div'):
            for role in ('button', 'link'):
                for value in ('', ' ', 'x', '+', '0', '-1', ' +2tail', '0' * 5000):
                    with self.subTest(tag=tag, role=role, value=value[:10]):
                        html = f'<{tag} role="{role}" tabindex="{value}" aria-label="Go"></{tag}>'
                        self.assertEqual('role_no_tabindex' in findings(html),
                                         value in ('', ' ', 'x', '+'))

    def test_hidden_and_inert(self):
        click = '<span onclick="go()">Go</span>'
        for attr in ('hidden', 'inert', 'style="display:none"', 'style="visibility:hidden"'):
            for html in (f'<div {attr}>{click}</div>', click.replace('span ', f'span {attr} '),
                         f'<img {attr} onclick="go()" alt="Go">'):
                self.assertNotIn('click_nonfocusable', findings(html), html)
        stylesheet = '<style>.off{display:none}</style>'
        self.assertNotIn('click_nonfocusable', findings(stylesheet + f'<div class="off">{click}</div>'))
        self.assertIn('click_nonfocusable', findings(stylesheet + f'<div class="on">{click}</div>'))
        for attr in ('', 'aria-hidden="true"', 'style="display:none;display:block"'):
            self.assertIn('click_nonfocusable', findings(f'<div {attr}>{click}</div>'))

    def test_native_and_editable(self):
        for attrs in ('contenteditable', 'contenteditable="TRUE"', 'contenteditable="plaintext-only"'):
            self.assertNotIn('click_nonfocusable', findings(f'<div {attrs} onclick="go()">Go</div>'))
            self.assertNotIn('role_no_tabindex', findings(f'<div {attrs} role="button">Go</div>'))
        self.assertIn('click_nonfocusable', findings('<div contenteditable="false" onclick="go()">Go</div>'))
        self.assertNotIn('role_no_tabindex', findings('<iframe role="link" title="Go"></iframe>'))
        self.assertNotIn('click_nonfocusable', findings('<div onclick="go()"><a href="">Go</a></div>'))
        self.assertIn('click_nonfocusable', findings('<div onclick="go()"><a>Go</a></div>'))


if __name__ == '__main__':
    unittest.main()
