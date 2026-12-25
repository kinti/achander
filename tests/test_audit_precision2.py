#!/usr/bin/env python3
"""Segunda auditoría de precisión (5.89.2): F01-F04 y equivalencias HTML.

La lección de la auditoría es que cada corrección debe resolver la FAMILIA
completa: presencia de atributo, representaciones booleanas, restauración de
visibility y el primer summary efectivo de un details cerrado."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from a11y_toolkit.a11yaudit import audit_html  # noqa: E402


def page(body):
    return audit_html(
        '<html lang="es"><head><title>t</title></head><body><main>'
        f'<h1>Informe de results Q3</h1>{body}</main></body></html>', lang='es')


def signals(body):
    return {f['signal'] for f in page(body)['findings']}


def score(body):
    return page(body)['score']


def potential_states(body):
    return [p['initial_state'] for p in page(body).get('potential_findings', [])]


# F01/F02: href presente sin valor es EXACTAMENTE href="" en sintaxis HTML.
for empty_anchor in ('<a href></a>', '<a href=""></a>', "<a href=''></a>",
                     '<a HREF=""></a>', '<a href=" "></a>'):
    assert 'ctrl_name' in signals(empty_anchor), (empty_anchor, signals(empty_anchor))
assert 'ctrl_name' not in signals('<a></a>')
for named_anchor in ('<a href tabindex="0">Home</a>',
                     '<a href="" tabindex="0">Home</a>',
                     '<a href=" " tabindex="0">Home</a>'):
    assert 'a_no_href' not in signals(named_anchor), (named_anchor, signals(named_anchor))
assert 'a_no_href' in signals('<a tabindex="0">Home</a>')
# <a href role="button"> sin nombre: ctrl_name sí; a_no_href NO.
_role = page('<a href role="button"></a>')
_role_signals = {f['signal'] for f in _role['findings']}
assert _role_signals == {'ctrl_name'}, _role_signals

# F03: visibility:hidden es heredable PERO restaurable; display:none no.
assert 'ctrl_name' not in signals(
    '<button><span style="visibility:hidden">'
    '<span style="visibility:visible">Save</span></span></button>')
assert 'ctrl_name' in signals('<button><span style="visibility:hidden">Save</span></button>')
assert 'ctrl_name' in signals(
    '<button><span style="display:none">'
    '<span style="display:block">Save</span></span></button>')
assert 'ctrl_name' not in signals(
    '<button><span style="visibility:collapse">'
    '<span style="visibility:visible">Save</span></span></button>')

# F04: TODOS los summary directos son visibles en un details cerrado
# (confirmado en Chromium: el segundo queda display:block), pero solo el
# PRIMERO es un host interactivo. El botón interno sigue visible y debe
# acusar ctrl_name; nested_interactive desaparece.
_multi_summary = signals('<details><summary>More</summary>'
                         '<summary><button></button></summary></details>')
assert _multi_summary == {'ctrl_name'}, _multi_summary
assert signals('<details open><summary>More</summary>'
               '<summary><button></button></summary></details>') == {
                   'ctrl_name'}
assert score('<details><summary>More</summary>'
             '<summary><button></button></summary></details>') == 88
# El primer summary vacío sigue siendo un fallo presente (ACT 2t702h).
assert 'ctrl_name' in signals('<details><summary></summary><p>x</p></details>')
# El botón del segundo summary NO es potencial: es visible desde el inicio.
_states = potential_states('<details><summary>More</summary>'
                           '<summary><button></button></summary></details>')
assert _states == [], _states

# Metamorfismo: atributos booleanos y mayúsculas no cambian el diagnóstico.
for hidden_dialog in ('<dialog hidden><button></button></dialog>',
                      '<dialog HIDDEN><button></button></dialog>',
                      '<dialog hidden=""><button></button></dialog>'):
    assert 'ctrl_name' not in signals(hidden_dialog), hidden_dialog
for open_dialog in ('<dialog open><button></button></dialog>',
                    '<dialog OPEN><button></button></dialog>',
                    '<dialog open=""><button></button></dialog>'):
    assert 'ctrl_name' in signals(open_dialog), open_dialog

print('OK test_audit_precision2: F01-F04, equivalencias de href, visibility restaurable '
      'y primer summary efectivo ✓')
