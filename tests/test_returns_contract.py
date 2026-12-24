#!/usr/bin/env python3
"""M-06 de la auditoría 24-dic: las descripciones de retorno dicen la
verdad y las anotaciones no mienten.

`a11y_reflow` no devuelve `viewport`/`horizontal_scroll` en la raíz,
`a11y_keyboard` no devuelve `trap_detected`, el summary del ledger no
devuelve `entries/active_signals`, y `a11y_journey_verdict` ESCRIBE un
fichero con output_path: readOnlyHint debe ser false.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from a11y_toolkit import server  # noqa: E402

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


RET = server._RETURNS
check('a11y_reflow: sin claves inventadas',
      'horizontal_scroll' not in RET['a11y_reflow'] and 'viewport' not in RET['a11y_reflow'],
      RET['a11y_reflow'][:120])
check('a11y_reflow: describe measurements/findings reales',
      'measurements' in RET['a11y_reflow'] and 'findings' in RET['a11y_reflow'],
      RET['a11y_reflow'][:120])
check('a11y_keyboard: sin trap_detected en la raíz',
      'trap_detected' not in RET['a11y_keyboard'], RET['a11y_keyboard'][:120])
check('a11y_keyboard: describe tab_stops/cycle reales',
      'tab_stops' in RET['a11y_keyboard'] and 'cycle' in RET['a11y_keyboard'],
      RET['a11y_keyboard'][:120])
check('a11y_ledger: summary describe total_urls/mean_score',
      'total_urls' in RET['a11y_ledger'] and 'active_signals' not in RET['a11y_ledger'],
      RET['a11y_ledger'][:120])

_tools = {t['name']: t for t in server.TOOLS}
_jv = _tools.get('a11y_journey_verdict') or {}
_ann = (_jv.get('annotations') or {}).get('readOnlyHint')
check('a11y_journey_verdict: readOnlyHint false (escribe con output_path)',
      _ann is False, str(_ann))

print('\nOK test_returns_contract' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
