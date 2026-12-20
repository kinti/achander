"""Require real glyph measurements and browser provenance in the three CI lanes."""
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11ydom as dom


def run(required):
    with tempfile.TemporaryDirectory() as folder:
        page = Path(folder) / 'contrast.html'
        page.write_text('''<!doctype html><html lang="en"><title>Pixel evidence</title>
            <style>p{font: bold 24px/40px sans-serif;background:#fff;width:240px;height:40px}</style>
            <main><h1>Contrast</h1>
            <p id="alpha" style="color:rgba(0,0,0,.5)">Sample</p>
            <p id="opaque" style="color:black">Sample</p>
            <p id="blank"></p></main></html>''', encoding='utf-8')
        url = page.as_uri()
        report = dom.audit_dom_url(url)
        assert report.get('browser') == required, report
        assert not report.get('error'), report
        for selector, method, expected in (('#alpha', 'glyph-diff', 3.95),
                                           ('#opaque', 'glyph-diff', 21),
                                           ('#blank', 'region', 21)):
            evidence = dom.contrast_dom(url, selector)
            assert evidence.get('method') == method, evidence
            assert evidence['worst_ratio'] == expected, evidence
            assert evidence['sampled_pixels'] > 0, evidence
            assert dom._POOL['type'] == required
            print(required, selector, method, expected, evidence['sampled_pixels'])


if __name__ == '__main__':
    if os.environ.get('A11Y_REQUIRED_BROWSER'):
        try:
            run(os.environ['A11Y_REQUIRED_BROWSER'])
        finally:
            dom._close_pool()
    else:
        print('Explicit browser matrix only. Set A11Y_REQUIRED_BROWSER to select a lane.')
