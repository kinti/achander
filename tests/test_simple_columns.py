"""Static table regression pairs, independent of ACT fixture identifiers."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11yaudit import audit_html

TABLE = '<table><tr><th>A</th><th>B</th></tr><tr><td>1</td></tr></table>'
GRID = ('<div role="grid"><div role="row"><div role="columnheader">A</div>'
        '<div role="columnheader">B</div></div><div role="row">'
        '<div role="gridcell">1</div></div></div>')


def hits(html, lang='en'):
    report = audit_html(html, 'https://example.org/', lang=lang)
    return [f for f in report['findings'] if f['signal'] == 'table_header_unassigned']


class Columns(unittest.TestCase):
    def test_locations_and_translation(self):
        for lang in ('es', 'en'):
            finding, = hits(TABLE + GRID, lang)
            self.assertEqual(finding['count'], 2)
            self.assertEqual(len(finding['paths']), 2)
            self.assertIn('th:nth-of-type(2)', finding['paths'][0])
            self.assertIn('(2)', finding['issue'])
            self.assertNotIn('unassigned', finding['remediation'])

    def test_controls(self):
        for html in (TABLE.replace('</table>', '<tr><td>1</td><td>2</td></tr></table>'),
                     TABLE.replace('<table>', '<table role="presentation">'),
                     TABLE.replace('>B<', '><'), TABLE.replace('<th>', '<th scope="row">'),
                     TABLE.replace('1', '<table></table>'), TABLE.removesuffix('</table>'),
                     GRID.replace('grid"', 'grid" aria-colcount="3"'),
                     GRID.replace('gridcell"', 'gridcell" aria-colindex="2"'),
                     GRID.replace('>1<', '>1</div><div role="gridcell">2<'),
                     *(TABLE.replace('<td>', '<td ' + attr + '>') for attr in
                       ('hidden', 'aria-hidden="true"', 'headers="b"', 'colspan="2"', 'rowspan="2"'))):
            with self.subTest(html=html):
                self.assertEqual(hits(html), [])


if __name__ == '__main__':
    unittest.main()
