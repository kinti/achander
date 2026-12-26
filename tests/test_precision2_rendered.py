#!/usr/bin/env python3
"""Confirmación renderizada de la 2ª auditoría de precisión (F03/F04).

El estático ya no decide a ciegas: visibility es restaurable y el segundo
summary no es host interactivo. Este test lo contrasta con el navegador real
cuando Playwright y Chromium están disponibles; en caso contrario se declara
SKIP honesto, sin contar como cobertura renderizada."""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from a11y_toolkit.a11ydom import audit_dom_url  # noqa: E402
from a11y_toolkit.a11yaudit import audit_html  # noqa: E402

from browser_preflight import require_or_skip  # noqa: E402

require_or_skip(__file__)

DOC = '''<!doctype html><html lang="en"><meta charset="utf-8"><title>t</title>
<body><main><h1>k</h1>%s</main></body></html>'''


def run(body):
    with tempfile.TemporaryDirectory(prefix='a11y-p2-rendered-') as d:
        path = Path(d) / 'case.html'
        path.write_text(DOC % body, encoding='utf-8')
        url = path.as_uri()
        return audit_html(DOC % body, url=url, lang='en'), audit_dom_url(url, lang='en')


def finding(report, signal):
    return next((h for h in report['findings'] if h['signal'] == signal), None)


# F03: visibility:hidden + visibility:visible restaura el nombre accesible.
_static, rendered = run(
    '<button id="b"><span style="visibility:hidden">'
    '<span style="visibility:visible">Save</span></span></button>')
assert not rendered.get('error'), rendered.get('error')
assert finding(_static, 'ctrl_name') is None, _static['findings']
assert finding(rendered, 'ctrl_name') is None, rendered['findings']
assert {'target': '#b', 'name': 'Save'} in rendered['computed_names'], rendered['computed_names']

# F04: segundo summary visible, su botón sin nombre acusa; no es anidado
# interactivo (el segundo summary no es host).
_static, rendered = run(
    '<details><summary>More</summary>'
    '<summary id="s2"><button id="b"></button></summary></details>')
assert finding(_static, 'ctrl_name') is not None, _static['findings']
assert finding(_static, 'nested_interactive') is None, _static['findings']
assert finding(rendered, 'ctrl_name') is not None, rendered['findings']
assert finding(rendered, 'nested_interactive') is None, rendered['findings']
assert '#b' in ' '.join(finding(rendered, 'ctrl_name').get('examples', [])), \
    rendered['findings']

print('OK test_precision2_rendered: F03 visibility restaurable y F04 segundo summary '
      'contrastados con el navegador real ✓')

# Compare with browser-computed names, independently of the static score.
for markup, expected_name in (
    ('<span style="display:none;display:invalid">Save</span>', ''),
    ('<span style="display:inline-block;content-visibility:hidden">Save</span>', ''),
    ('<span style="visibility:hidden"><span style="visibility:initial">Save</span></span>', 'Save'),
):
    static, rendered = run(f'<button id="b">{markup}</button>')
    assert not rendered.get('error'), rendered.get('error')
    assert bool(finding(static, 'ctrl_name')) == (not expected_name), markup
    assert bool(finding(rendered, 'ctrl_name')) == (not expected_name), rendered['findings']
    if expected_name:
        assert {'target': '#b', 'name': expected_name} in rendered['computed_names']
