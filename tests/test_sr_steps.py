#!/usr/bin/env python3
"""Oro-extra 3, joyas 3-5: transcript estructurado + diff de lo que se oye,
semántica diferida de Flutter web y reglas forced-colors estáticas. Puro."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from a11y_toolkit.a11ydom import sr_steps  # noqa: E402
from a11y_toolkit.a11ydiff import transcript_diff  # noqa: E402
from a11y_toolkit.a11yaudit import audit_html  # noqa: E402

# ── Joya 3: pasos estructurados y listas de navegación ───────────────────────
TREE = '''- main
  - heading "Tienda" [level=1]
  - text: Bienvenido
  - button "Pagar"
  - link "Ayuda"
    - text: Más
  - textbox "Correo" [disabled]'''
st = sr_steps(TREE)
S = st['steps']
assert S[0]['type'] == 'Start' and S[0]['role'] == 'main' and S[0]['depth'] == 0, S[0]
kinds = [s['type'] for s in S]
assert kinds.count('Start') == 2 and kinds.count('End') == 2, kinds   # main + link
assert kinds.count('Text') == 2 and kinds.count('Element') == 3, kinds
# el interior cierra antes que su contenedor y el End de main es lo último
ends = [i for i, s in enumerate(S) if s['type'] == 'End']
assert S[ends[0]]['depth'] > S[ends[1]]['depth'] and ends[1] == len(S) - 1, S[ends[0]:]
assert S[ends[0]]['role'] == 'link', S[ends[0]]
nav = st['nav']
assert nav['headings'] == [{'name': 'Tienda', 'level': '1'}], nav['headings']
assert {'role': 'main', 'name': ''} in nav['landmarks'], nav['landmarks']
assert 'Ayuda' in nav['links'] and 'Pagar' not in nav['links'], nav['links']
assert nav['fields'] == [{'role': 'textbox', 'name': 'Correo'}], nav['fields']
print('1. sr_steps: Start/End anidados, Text/Element, nav estructural ✓')

# ── Joya 3: diff de transcript — qué cambió en lo que se OYE ────────────────
A = '- button "Pay"\n- textbox "Email"'
B = '- button "Pagar"\n- textbox "Email"\n- link "Ayuda"'
d = transcript_diff({'arbol_raw': A}, {'arbol_raw': B})
assert d['heard_changed'] is True
assert d['counts'] == {'changed': 1, 'added': 1, 'removed': 0}, d['counts']
assert d['changed'][0]['before']['name'] == 'Pay' \
    and d['changed'][0]['after']['name'] == 'Pagar', d['changed']
assert d['added'][0]['name'] == 'Ayuda', d['added']
d2 = transcript_diff({'arbol_raw': A}, {'arbol_raw': A})
assert d2['heard_changed'] is False and not any(d2[k] for k in ('changed', 'added', 'removed'))
print('2. transcript_diff: renombrado oído, añadido oído, quieto ✓')

# ── Joya 4: Flutter web difiere su semántica ─────────────────────────────────
r = audit_html('<body><div class="flt-glass-pane"><flt-view></flt-view></div></body>', lang='en')
fl = next(h for h in r['findings'] if h['signal'] == 'flutter_semantics_deferred')
assert fl['outcome'] == 'cantTell' and fl.get('requires_review'), fl
assert 'semantics tree' in fl['missing_facts'], fl['missing_facts']
r2 = audit_html('<body><flt-semantics role="button" aria-label="OK"></flt-semantics></body>', lang='en')
assert not any(h['signal'] == 'flutter_semantics_deferred' for h in r2['findings'])
assert not any(h['signal'] == 'flutter_semantics_deferred'
               for h in audit_html('<body><button>Normal</button></body>', lang='en')['findings'])
print('3. Flutter: acusa sin flt-semantics, calla con él y sin marcadores ✓')

# ── Joya 5: forced-colors estático ───────────────────────────────────────────
CSS = '''<style>@media (forced-colors: active) {
 .btn { color: #1a73e8; background: linear-gradient(#fff,#eee); box-shadow: 0 1px #000; }
}
@media (forced-colors) { .ok { color: CanvasText; background-color: Canvas; } }</style>'''
r3 = audit_html(CSS + '<body><button class="btn">Comprar</button><button class="ok">V</button></body>', lang='en')
fc = next(h for h in r3['findings'] if h['signal'] == 'forced_colors_hardcoded')
assert fc['count'] == 2 and fc['outcome'] == 'cantTell', fc   # hex + degradado; Canvas* pasa
adv = r3['forced_colors_advisory']
assert adv['queries_with_value'] == ['@media (forced-colors: active)'], adv
assert len(adv['blend_effects']) == 1, adv
# sin consulta forced-colors no hay nada que decir
r4 = audit_html('<style>.b { color: #1a73e8; }</style><body><button class="b">X</button></body>', lang='en')
assert not any(h['signal'] == 'forced_colors_hardcoded' for h in r4['findings'])
assert 'forced_colors_advisory' not in r4
print('4. forced-colors: hardcoded revisión, advisory consulta+mezcla, sin consulta calla ✓')

print('sr_steps + flutter + forced_colors: OK (joyas 3, 4 y 5)')
