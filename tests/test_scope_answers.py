#!/usr/bin/env python3
"""M-13 de la auditoría 24-dic: a11y_scope no descarta respuestas en
silencio y los criterios se ordenan numéricamente.

Una respuesta con estado inválido o un código desconocido se declara en
`ignored_answers` (quien excluyó debe saber que su exclusión NO entró),
y 1.4.10 va después de 1.4.2 en scope y en `criteria --list` (el orden
lexicográfico era mentira de lectura).
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from a11y_toolkit.a11yaudit import audit_html  # noqa: E402
from a11y_toolkit.a11yscope import build_scope  # noqa: E402

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


BARE = ('<!doctype html><html lang="en"><head><title>t</title></head>'
        '<body><p>hi</p></body></html>')
r = audit_html(BARE)

# 1. estado inválido: declarado, jamás descartado en silencio
s = build_scope([r], answers={'1.1.1': {'status': 'not-applicable'}}, lang='en')
row11 = next(c for c in s['criteria'] if c['criterion'].startswith('1.1.1'))
check('estado inválido: el criterio queda in-scope', row11['status'] == 'in-scope',
      row11['status'])
ign = s.get('ignored_answers') or []
check('estado inválido: declarado en ignored_answers',
      any('1.1.1' in str(x) for x in ign), str(ign))

# 2. código desconocido: declarado
s2 = build_scope([r], answers={'9.9.9': {'status': 'excluded'}}, lang='en')
ign2 = s2.get('ignored_answers') or []
check('código desconocido: declarado en ignored_answers',
      any('9.9.9' in str(x) for x in ign2), str(ign2))

# 3. respuesta válida: aplica y no hay ignoradas
s3 = build_scope([r], answers={'1.1.1': 'excluded'}, lang='en')
row = next(c for c in s3['criteria'] if c['criterion'].startswith('1.1.1'))
check('respuesta válida: aplica (excluded)', row['status'] == 'excluded', row['status'])
check('respuesta válida: sin ignored_answers', not s3.get('ignored_answers'),
      str(s3.get('ignored_answers')))

# 4. orden numérico en scope: 1.4.2 antes que 1.4.10
codes = [c['criterion'].split(' ')[0] for c in s3['criteria']]
check('scope: 1.4.2 antes que 1.4.10',
      codes.index('1.4.2') < codes.index('1.4.10'),
      str([c for c in codes if c.startswith('1.4.1')]))
check('scope: 2.4.3 antes que 2.4.11',
      codes.index('2.4.3') < codes.index('2.4.11'))

# 5. orden numérico en `criteria --list` (CLI, salida JSON)
out = subprocess.run([sys.executable, '-m', 'a11y_toolkit.a11y', 'criteria', '--list'],
                     capture_output=True, text=True, cwd=ROOT,
                     env={**os.environ, 'PYTHONPATH': ROOT})
try:
    listed = [row['code'] for row in json.loads(out.stdout)['criteria']]
except Exception:
    listed = []
if len(listed) >= 2:
    check('criteria --list: 1.4.2 antes que 1.4.10',
          listed.index('1.4.2') < listed.index('1.4.10'),
          str([c for c in listed if c.startswith('1.4.')][:8]))
else:
    check('criteria --list: numerable', False, out.stdout[:120])

print('\nOK test_scope_answers' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
