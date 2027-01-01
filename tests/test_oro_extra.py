#!/usr/bin/env python3
"""Oro extra (informe del fundador, 1-ene-2027): outcome con causa y diff
semántico del árbol. Todo sin navegador.

1. EARL: el outcome de una aserción depende de si el hallazgo es EXPLÍCITO o
   queda en REVISIÓN, no de la severidad (un medio con requires_review es
   earl:cantTell; un bajo explícito es earl:failed).
2. Todo hallazgo lleva outcome ('fail' | 'cantTell') y los de revisión un
   missing_facts estable en inglés: qué hecho concreto falta para decidir.
3. El diff del árbol de accesibilidad compara SEMÁNTICA (rol, nombre,
   estado, posición emparejada), no líneas crudas: renombrados, cambios de
   estado, añadidos y eliminados clasificados; el ruido posicional de
   hermano-igual-rol no produce añadidos+eliminados fantasma.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from a11y_toolkit.a11yact import earl  # noqa: E402
from a11y_toolkit.a11yaudit import audit_html  # noqa: E402
from a11y_toolkit.a11ydiff import diff, snapshot_from_tree  # noqa: E402

# ── 1. EARL por explícito-vs-revisión, no severidad ─────────────────────────
# señales CON mapeo ACT (el EARL solo aserta las mapeadas): la misma señal
# con y sin bandera de revisión separa el outcome de la severidad
_REVIEW = {'signal': 'ctrl_name', 'severity': 'medium',
           'criterion': '4.1.2 Name, Role, Value', 'requires_review': True}
_EXPLICIT_LOW = {'signal': 'ctrl_name', 'severity': 'low',
                 'criterion': '4.1.2 Name, Role, Value'}
_rep = {'url': 'https://example.com/', 'findings': [_REVIEW, _EXPLICIT_LOW]}
_out = earl(_rep)
# 4 reglas ACT por hallazgo: el de revisión debe salir cantTell en las suyas
# y el explícito bajo failed en las suyas (antes: todos por severidad)
_vals = [a['earl:result']['outcome']
         for a in _out.get('assertions', _out.get('@graph', []))]
assert len(_vals) == 8, f'esperaba 4 reglas x 2 hallazgos, hay {len(_vals)}'
assert _vals.count('earl:cantTell') == 4 and _vals.count('earl:failed') == 4, _vals
print('1. EARL: outcome por explícito-vs-revisión ✓')

# ── 2. outcome + missing_facts en el informe ────────────────────────────────
_rep = audit_html('<video controls src="a.mp4"></video>', lang='en')
_vc = next(h for h in _rep['findings'] if h['signal'] == 'video_captions')
assert _vc['outcome'] == 'cantTell', _vc.get('outcome')
assert _vc.get('missing_facts'), 'missing_facts vacío en revisión'
assert _vc['missing_facts'].endswith(('exist', 'needed', 'required')) or len(_vc['missing_facts']) > 20
_rep = audit_html('<button></button>', lang='en')
_cn = next(h for h in _rep['findings'] if h['signal'] == 'ctrl_name')
assert _cn['outcome'] == 'fail', _cn.get('outcome')
assert 'missing_facts' not in _cn
print('2. outcome + missing_facts estables ✓')

# ── 3. diff semántico del árbol ─────────────────────────────────────────────
A = '- button "Pay"\n- textbox "Email" [disabled]\n- link "Home"\n- heading "Title" [level=1]'
B = '- button "Pagar"\n- textbox "Email"\n- link "Home"\n- heading "Title" [level=1]'
d = diff(snapshot_from_tree(A), snapshot_from_tree(B))
sem = d['tree']['semantic']
assert d['tree']['changed'] is True
assert any(c['kind'] == 'renamed' and c['before'] == 'Pay' and c['after'] == 'Pagar'
           for c in sem['changes']), sem['changes']
assert any(c['kind'] == 'state_changed' and 'disabled' in c['before'] + c['after']
           for c in sem['changes']), sem['changes']
assert not any(c['kind'] in ('added', 'removed') for c in sem['changes']), sem['changes']

C = A + '\n- button "Extra"'
d = diff(snapshot_from_tree(A), snapshot_from_tree(C))
sem = d['tree']['semantic']
assert any(c['kind'] == 'added' and c['role'] == 'button' and c['name'] == 'Extra'
           for c in sem['changes']), sem['changes']
assert not any(c['kind'] == 'removed' for c in sem['changes'])

d = diff(snapshot_from_tree(A), snapshot_from_tree(A))
assert d['ok'] is True and d['tree']['changed'] is False and not d['tree']['semantic']['changes']

# nodos de texto de Playwright («- text: Hola», sin comillas): su CONTENIDO
# es semántica — un texto visible cambiado es un renamed, no ruido
T1 = '- link "Checkout"\n  - text: Pay now'
T2 = '- link "Checkout"\n  - text: Pay later'
d = diff(snapshot_from_tree(T1), snapshot_from_tree(T2))
assert any(c['kind'] == 'renamed' and c['before'] == 'Pay now' and c['after'] == 'Pay later'
           for c in d['tree']['semantic']['changes']), d['tree']['semantic']
print('3. diff semántico: renombrado, estado, añadido, texto visible, quieto ✓')

print('oro_extra: OK (EARL por revisión, outcome con causa, diff semántico)')
