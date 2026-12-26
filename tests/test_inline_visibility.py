"""Static name and scoring invariants for inline CSS, with counterexamples."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11yaudit import audit_html  # noqa: E402


def check(body, missing):
    html = ('<!doctype html><html lang="en"><title>Orders</title><body>'
            '<main><h1>Orders</h1>' + body + '</main></body></html>')
    report = audit_html(html)
    actual = [f['signal'] for f in report['findings']]
    assert actual == (['ctrl_name'] if missing else []), (body, actual)
    assert report['score'] == (88 if missing else 100), body


for style in (
    'display:none;display:invalid', 'display:none;display:block flex grid!important',
    'visibility:hidden;visibility:bogus!important', 'display:none!important;display:flex',
    'display:inline-block;content-visibility:hidden', 'content-visibility:hidden;content-visibility:none',
    'CONTENT-VISIBILITY: HIDDEN !important;content-visibility:auto',
):
    check(f'<button><span style="{style}">Save</span></button>', True)

for value in ('block', 'inline flex', 'grid inline', 'flow-root list-item block',
              'contents', 'initial', 'inline-block', 'table-cell'):
    check(f'<button><span style="display:none;display:{value}">Save</span></button>', False)

for value in ('visible', 'initial', 'INITIAL !important', 'inherit', 'unset'):
    child = f'<span style="visibility:{value}">Save</span>'
    check(f'<button><span style="visibility:hidden">{child}</span></button>',
          value in ('inherit', 'unset'))
    for barrier in ('display:none', 'display:inline-block;content-visibility:hidden'):
        check(f'<button><span style="{barrier}">{child}</span></button>', True)

check('<button style="content-visibility:hidden">Save</button>', True)
check('<button aria-label="Save" style="content-visibility:hidden">Text</button>', False)
check('<button><span style="content-visibility:hidden">A</span>Save</button>', False)
check('<button><span style="content-visibility:hidden;content-visibility:auto">Save</span></button>', False)
check('<button aria-labelledby="n"></button><span id="n" style="content-visibility:hidden">Save</span>', False)
check('<button aria-labelledby="n"></button><span id="n"><span style="display:inline-block;content-visibility:hidden">Save</span></span>', True)
print('OK inline visibility and accessible names')
