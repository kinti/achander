#!/usr/bin/env python3
"""A-05 de la auditoría 24-dic: `_load` del ledger sobre ficheros reales.

Un ledger válido con `entries: {}` no puede reventar (UnboundLocalError), y
la migración de claves 5.11.0 (`ultimo_audit` → `last_audit`) aplica a TODAS
las entradas de un ledger legado, no solo a la última.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from a11y_toolkit.a11yledger import _load  # noqa: E402

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


with tempfile.TemporaryDirectory(prefix='a11y-led-') as work:
    # 1. ledger válido VACÍO: carga sin excepción
    p = os.path.join(work, 'empty.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump({'version': 1, 'entries': {}, 'history': []}, f)
    try:
        led = _load(p)
        check('ledger vacío: carga sin excepción', led.get('entries') == {})
    except Exception as exc:  # noqa: BLE001
        check('ledger vacío: carga sin excepción', False, repr(exc))

    # 2. ledger legado multi-entrada: TODAS las entradas migran
    p2 = os.path.join(work, 'legacy.json')
    with open(p2, 'w', encoding='utf-8') as f:
        json.dump({'version': 1, 'history': [], 'entries': {
            'https://a.example': {'ultimo_audit': '2026-01-01', 'active_signals': ['img_no_alt']},
            'https://b.example': {'ultimo_audit': '2026-02-02', 'active_signals': []},
            'https://c.example': {'ultimo_audit': '2026-03-03', 'active_signals': []},
        }}, f)
    try:
        led = _load(p2)
        migrated = [k for k, e in led['entries'].items() if 'last_audit' in e]
        check('legado 3 entradas: las 3 reciben last_audit', len(migrated) == 3,
              'migradas=%r' % migrated)
        check('legado: ultimo_audit queda consumido', all(
            'ultimo_audit' not in e for e in led['entries'].values()))
    except Exception as exc:  # noqa: BLE001
        check('legado multi-entrada migra', False, repr(exc))

    # 3. JSON malformado: aislado como corrupto (comportamiento existente)
    p3 = os.path.join(work, 'broken.json')
    with open(p3, 'w', encoding='utf-8') as f:
        f.write('{oops')
    try:
        _load(p3)
        check('malformado: no revienta', True)
    except Exception as exc:  # noqa: BLE001
        check('malformado: no revienta', False, repr(exc))

    # 4. entries no-dict (hostil): sin excepción, tratado como vacío o error limpio
    p4 = os.path.join(work, 'hostile.json')
    with open(p4, 'w', encoding='utf-8') as f:
        json.dump({'version': 1, 'entries': [1, 2], 'history': []}, f)
    try:
        _load(p4)
        check('entries no-dict: sin excepción', True)
    except Exception as exc:  # noqa: BLE001
        check('entries no-dict: sin excepción', False, repr(exc))

print('\nOK test_ledger_files' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
