#!/usr/bin/env python3
"""M-02 de la auditoría 24-dic: el JS que sirve el MCP no puede derivar
del fichero fuente. El monitor embebido se regenera desde arialive.js y
esta prueba pinea la igualdad byte a byte: editar arialive.js sin
regenerar deja la suite roja.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pathlib import Path  # noqa: E402

from a11y_toolkit import arialive_js  # noqa: E402

js_path = Path(arialive_js.__file__).with_name('arialive.js')
source = js_path.read_text(encoding='utf-8')

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


check('ARIALIVE_JS == arialive.js byte a byte',
      arialive_js.ARIALIVE_JS == source,
      'embebido %d chars vs fuente %d chars' % (len(arialive_js.ARIALIVE_JS), len(source)))

# los dos fixes que el embebido viejo no llevaba (verificación 24-dic)
check('el monitor no anuncia regiones aria-live="off"',
      "cortesia === 'off'" in source)
check('cerrar el panel desconecta los MutationObserver',
      'disconnect' in source and 'observadores' in source)

print('\nOK test_arialive_sync' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
