"""Offline regression pairs for static, pixel, keyboard and media evidence."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
import media_audio_review as media
from a11y_toolkit import a11ydom as dom, contrast
from a11y_toolkit.a11yaudit import audit_html


def signals(html):
    report = audit_html(html, lang='en')
    return {f['signal']: f for f in report['findings']}


class FiveFronts(unittest.TestCase):
    def test_reference(self):
        field = '<input aria-labelledby="caption">'
        button = '<input type="button" value="Search" id="caption">'
        for html in (field + button, button + field):
            self.assertNotIn('field_label', signals(html))
        for target in (button.replace('Search', ' '), button.replace('button', 'hidden'),
                       '<input id="caption" type="password" value="private" title="Login">'):
            self.assertIn('field_label', signals(field + target))
        for html in ('<label>Date</label><input type="date">',
                     '<label>Name<div role="textbox"></div></label>'):
            self.assertEqual(signals(html)['field_label']['count'], 1)

    def test_ownership(self):
        link = '<span role="link">More</span>'
        for role, item in [('list', 'listitem'), ('tablist', 'tab')]:
            owner = '<div role="' + role + '">'
            finding = signals(owner + link * 2 + '</div>')['aria_owned_invalid']
            self.assertEqual(finding['count'], 1)
            self.assertTrue(finding['paths'])
            self.assertIn('unexpected', finding['issue'])
            for html in (owner + f'<div role="{item}">' + link + '</div></div>',
                         owner + link.replace('span ', 'span hidden ') + '</div>',
                         owner + link.replace('span ', 'span id="x" ') + '</div><div aria-owns="x"></div>',
                         '<div aria-busy="true">' + owner + link + '</div></div>'):
                self.assertNotIn('aria_owned_invalid', signals(html))

    def test_pixels(self):
        pixels = bytes([0, 0, 0, 255, 255, 255])
        with patch.object(contrast, 'load_image', return_value=(2, 1, pixels)):
            for alpha, best in ((0, 1), (0.5, 3.95), (1, 21)):
                m = contrast.image_contrast('test.png', f'rgba(0,0,0,{alpha})', sample=1)
                self.assertEqual(m['worst_ratio'], 1)
                self.assertEqual(m['p95_ratio'], best)
                self.assertEqual(m.get('text_alpha', 1), alpha)
        with patch.object(dom, 'decode_png', side_effect=[(4, 4, bytes([255]) * 48),
                                                         (4, 4, bytes(48))]):
            m = dom._samples_background(Mock(), dict(x=0, y=0, width=4, height=4),
                                        contrast.parse_color('#00000080'))
            self.assertEqual(m['method'], 'glyph-diff')
            self.assertEqual(m['worst_ratio'], 4.0)

    def test_exit(self):
        def replay(trace, key='Shift+Tab'):
            page = Mock()
            page.evaluate.side_effect = trace
            return dom._keyboard_exit(page, [1, 2, 3], 0, key, 6)
        self.assertIs(replay([2, 1, 3] * 2), False)
        self.assertIs(replay([2, 3, 1] * 2, 'Tab'), False)
        self.assertIsNone(replay([1, 2, 3] * 2))
        self.assertIsNone(replay([2, 1, 3, 2, 3, 1]))
        self.assertIsNone(replay([True]))
        self.assertIsNone(replay([None, True]))
        self.assertIs(replay([None, False]), True)

    def test_streams(self):
        probe = Mock(stdout='{"streams":[{"index":1},{"index":2}]}')
        def stats(peak):
            prefix = '[Parsed_astats_0 @ 0x1234] '
            return Mock(stderr=prefix + 'Peak level dB: ' + peak + '\n' +
                        prefix + 'Number of samples: 1024\n')
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'silent.mp4'
            path.write_bytes(b'placeholder')
            for peak, state in [('-inf', 'zero_peak'), ('-90.0', 'signal_present')]:
                with patch.object(media, 'run', side_effect=[probe, stats('-inf'), stats(peak)]):
                    self.assertEqual(media.measure(path)['state'], state)
            with patch.object(media, 'run', return_value=Mock(stdout='{"streams":[]}')):
                self.assertEqual(media.measure(path)['state'], 'no_audio_stream')
            with patch.object(media, 'run', side_effect=[probe, Mock(stderr='')]):
                with self.assertRaises(ValueError):
                    media.measure(path)


if __name__ == '__main__':
    unittest.main()
