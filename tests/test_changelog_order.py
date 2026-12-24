#!/usr/bin/env python3
"""M-17 de la auditoría 24-dic: el CHANGELOG real mantiene su orden.

La pendiente vive en CABEZA (la release la rota y la devuelve arriba), y
las versiones publicadas van en orden descendente — el lector ve primero
lo más nuevo. Antes cada release se insertaba debajo de la anterior porque
rotar_pendiente dejaba el marcador donde estaba.
"""
import importlib.util
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


# 1. el fichero real: pendiente en cabeza, una sola, versiones descendentes
t = open(os.path.join(ROOT, 'CHANGELOG.md'), encoding='utf-8').read()
secs = re.findall(r'^## (.+)$', t, flags=re.M)
check('la primera sección es la pendiente', secs and secs[0] == 'main — pendiente',
      str(secs[:3]))
check('la pendiente aparece una sola vez', secs.count('main — pendiente') == 1)


def vtuple(s):
    return tuple(int(p) for p in s.split(' — ')[0].split('.'))


vers = [s for s in secs if re.match(r'\d+\.\d+\.\d+ — ', s)]
decl = [vtuple(s) for s in vers]
check('versiones en orden descendente', decl == sorted(decl, reverse=True),
      str(decl[:6]))


# 2. la función pura mantiene el contrato en ficheros sintéticos
spec = importlib.util.spec_from_file_location(
    'versionar', os.path.join(ROOT, 'scripts', 'versionar.py'))
ver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ver)
r = ver.rotar_pendiente(
    '# C\n\n## main — pendiente\n\n- nuevo\n\n## 1.0.0 — x\n\n- viejo\n',
    '2.0.0', 'h')
check('rotar: la pendiente queda en cabeza',
      r.startswith('# C\n\n## main — pendiente\n\n## 2.0.0 — h\n\n- nuevo\n\n## 1.0.0'),
      r[:120])
check('rotar: la versión cerrada conserva sus bullets', '- nuevo\n' in r)
check('rotar: sin marcador → None', ver.rotar_pendiente('nada', '1', 'h') is None)

print('\nOK test_changelog_order' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
