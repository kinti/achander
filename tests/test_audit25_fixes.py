#!/usr/bin/env python3
"""Auditoría independiente del 25-dic: F01-F07 reproducidos y pineados.

F01/F02  presencia de href ≠ href no vacío
F03      <a role="button" tabindex="0"> entra en las reglas de controles ARIA
F04      <dialog> cerrado oculta su contenido en el estado inicial
F05      details cerrado, popover cerrado y noscript: estado inicial oculto;
         el summary del details sigue expuesto (ACT 2t702h)
F06      el validador MCP respeta integer/minimum/maximum del inputSchema
F07      release-check pide la ejecución push de la ETIQUETA exacta
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from a11y_toolkit.a11yaudit import (  # noqa: E402
    _in_tab_order, _is_native_focusable, audit_html)
from a11y_toolkit import server  # noqa: E402
from a11y_toolkit.server import _validate_tool_call  # noqa: E402


def page(body, lang='es'):
    return audit_html(
        '<html lang="%s"><head><title>t</title></head><body><main>'
        '<h1>Informe de results Q3</h1>%s</main></body></html>' % (lang, body),
        lang=lang)


def finding(report, signal):
    return next((h for h in report['findings'] if h['signal'] == signal), None)


def signals(report):
    return [h['signal'] for h in report['findings']]


# ── F01: href="" es un enlace real y exige nombre accesible ────────────────
for html in ('<a href=""></a>', '<a href="#"></a>'):
    assert finding(page(html), 'ctrl_name') is not None, (html, signals(page(html)))
assert finding(page('<a></a>'), 'ctrl_name') is None, 'un ancla sin href no es un control'

# Las funciones auxiliares de foco usan la MISMA distinción (F01/F02).
assert _is_native_focusable('a', {'href': ''})
assert _is_native_focusable('area', {'href': ''})
assert not _is_native_focusable('a', {})
assert _in_tab_order('a', {'href': ''})
assert not _in_tab_order('a', {})

# ── F02: la misma distinción no puede crear un falso positivo a_no_href ────
for html in ('<a href="" tabindex="0">Home</a>',
             '<a href="/" tabindex="0">Home</a>'):
    assert finding(page(html), 'a_no_href') is None, (html, signals(page(html)))
assert finding(page('<a tabindex="0">Home</a>'), 'a_no_href') is not None

# ── F03: controles ARIA construidos sobre <a> sin href ─────────────────────
for html in ('<button></button>',
             '<div role="button" tabindex="0"></div>',
             '<span role="button" tabindex="0"></span>',
             '<a role="button" tabindex="0"></a>'):
    hit = finding(page(html), 'ctrl_name')
    assert hit is not None and hit.get('count') == 1, (html, signals(page(html)))
assert finding(page('<a role="button" tabindex="0">Save</a>'), 'ctrl_name') is None
assert finding(page('<a role="link" tabindex="0"></a>'), 'ctrl_name') is not None

# ── F04: <dialog> cerrado no expone su contenido en el estado inicial ───────
closed = page('<dialog aria-label="Test"><button></button></dialog>')
opened = page('<dialog aria-label="Test" open><button></button></dialog>')
hidden = page('<dialog aria-label="Test" hidden><button></button></dialog>')
assert finding(closed, 'ctrl_name') is None, closed['findings']
assert finding(hidden, 'ctrl_name') is None, hidden['findings']
assert finding(opened, 'ctrl_name') is not None, opened['findings']

# ── F05: estados iniciales no renderizados ─────────────────────────────────
for hidden_html in (
        '<details><summary>More</summary><button></button></details>',
        '<div popover role="note"><button></button></div>',
        '<noscript><button></button></noscript>',
        '<template><button></button></template>'):
    assert finding(page(hidden_html), 'ctrl_name') is None, (hidden_html, signals(page(hidden_html)))
# El summary SÍ es el botón expuesto de un details cerrado (ACT 2t702h).
assert finding(page('<details><summary></summary><p>x</p></details>'),
               'ctrl_name') is not None
for visible_html in (
        '<details open><summary>More</summary><button></button></details>',
        '<div popover defaultopen role="note"><button></button></div>'):
    assert finding(page(visible_html), 'ctrl_name') is not None, visible_html

# ── F06: integer/minimum/maximum del esquema, también por JSON-RPC real ─────
for value in (False, -1, 1.5, 21, 'abc'):
    problems = _validate_tool_call('a11y_audit_url', {'html': 'x', 'pages': value})
    assert problems, (value, problems)
    assert any('pages' in p for p in problems), (value, problems)
for value in (1, 20):
    assert _validate_tool_call('a11y_audit_url', {'html': 'x', 'pages': value}) == [], value
# Los demás enteros del esquema usan el MISMO validador.
for tool, key in (('a11y_contrast_image', 'sample'),
                  ('a11y_keyboard', 'max_steps'),
                  ('a11y_scroll', 'max_batches'),
                  ('a11y_contrast_dom', 'sample')):
    assert _validate_tool_call(tool, {key: 'abc'}), (tool, key)
assert _validate_tool_call('a11y_vtt_check', {'url': 'u', 'duration': 0}),     'minimum declarado en number también se valida'

req = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
        'params': {'protocolVersion': '2024-11-05', 'capabilities': {},
                   'clientInfo': {'name': 'f06'}}}]
for idx, value in enumerate((False, -1, 1.5, 21, 'abc'), start=2):
    req.append({'jsonrpc': '2.0', 'id': idx, 'method': 'tools/call',
                'params': {'name': 'a11y_audit_url',
                           'arguments': {'html': '<p>x</p>', 'pages': value}}})
req.append({'jsonrpc': '2.0', 'id': 99, 'method': 'tools/call',
            'params': {'name': 'a11y_audit_url',
                       'arguments': {'html': '<p>x</p>', 'pages': 1}}})
proc = subprocess.run([sys.executable, '-m', 'a11y_toolkit.server'], cwd=ROOT,
                      input='\n'.join(json.dumps(r) for r in req),
                      capture_output=True, text=True, timeout=120)
responses = {}
for line in proc.stdout.splitlines():
    if line.strip():
        try:
            msg = json.loads(line)
            responses[msg.get('id')] = msg
        except json.JSONDecodeError:
            pass
for idx in range(2, 7):
    err = (responses.get(idx) or {}).get('error') or {}
    assert err.get('code') == -32602, (idx, responses.get(idx), proc.stderr)
    assert 'pages' in json.dumps(err), (idx, err)
assert 'result' in responses.get(99, {}), (responses.get(99), proc.stderr)

# ── E1 (análisis integral): display en línea reabre dialog/popover cerrados ─
for visible_html in (
        '<dialog style="display:block"><button></button></dialog>',
        '<dialog style="display:flex"><button></button></dialog>',
        '<div popover style="display:block" role="note"><button></button></div>'):
    assert finding(page(visible_html), 'ctrl_name') is not None, visible_html
for hidden_html in (
        '<dialog style="display:none"><button></button></dialog>',
        '<dialog style="display:revert"><button></button></dialog>',
        '<dialog style="display:var(--x)"><button></button></dialog>'):
    assert finding(page(hidden_html), 'ctrl_name') is None, hidden_html

# ── E2: los problemas POTENCIALES no puntúan, pero quedan con su estado ────
_pot = page('<dialog aria-label="Test"><button></button></dialog>'
            '<details><summary>More</summary><button></button></details>'
            '<div popover role="note"><button></button></div>'
            '<noscript><button></button></noscript>')
assert not [f for f in _pot['findings'] if f['signal'] == 'ctrl_name'], _pot['findings']
assert _pot['control_coverage'] == {'examined': 1, 'affected': 0, 'pending': 4}, _pot['control_coverage']
_states = sorted(pf['initial_state'] for pf in _pot.get('potential_findings', []))
assert _states == ['closed_details', 'closed_dialog', 'closed_popover', 'noscript'], _states
for pf in _pot['potential_findings']:
    assert pf['potential'] is True and pf['signal'] == 'ctrl_name' and pf['severity'] == 'high'
# Un control CON nombre dentro del estado oculto no genera pendiente.
_named_pending = page('<dialog><button>Save</button></dialog>')
assert _named_pending['control_coverage']['pending'] == 0
assert 'potential_findings' not in _named_pending

# ── E3: la API Python directa valida igual que la ruta JSON-RPC ─────────────
for bad_pages in ('abc', False, -1, 1.5, 21):
    _bad_invoke = server.invoke('a11y_audit_url', {'html': '<p>x</p>', 'pages': bad_pages})
    assert _bad_invoke.get('isError') is True, (bad_pages, _bad_invoke)
    assert 'pages' in _bad_invoke['content'][0]['text'], (bad_pages, _bad_invoke)

# ── F07: la publicación consulta la ejecución de la ETIQUETA, no la rama ────
release_check = (ROOT / '.github/workflows/release-check.yml').read_text(encoding='utf-8')
assert 'branch=$TAG' in release_check, 'release-check debe filtrar por la etiqueta'
assert 'head_sha=$sha&event=push' in release_check, 'la consulta base cambió'
assert '"missing"' in release_check, 'una ejecución inexistente no debe aparentar pending'

print('OK test_audit25_fixes: F01 href vacío, F02 sin a_no_href, F03 ancla ARIA, '
      'F04 dialog cerrado, F05 estados iniciales, F06 límites MCP y F07 CI de etiqueta ✓')
