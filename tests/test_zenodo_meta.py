#!/usr/bin/env python3
"""Los metadatos de Zenodo del motor (25-dic).

El repo está enlazado en Zenodo: cada release de GitHub acuña un DOI, pero
sin .zenodo.json el registro nace con los metadatos pelados de GitHub (sin
autores ni licencia legible). Este fichero los pone; el test los pina al
identidad pública que ya publicamos (npm/pyproject: mismo autor, misma
licencia) para que no puedan divergir.
"""
import json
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


meta = json.load(open(os.path.join(ROOT, '.zenodo.json'), encoding='utf-8'))
npm = json.load(open(os.path.join(ROOT, 'npm', 'package.json'), encoding='utf-8'))
pyproject = open(os.path.join(ROOT, 'pyproject.toml'), encoding='utf-8').read()

check('upload_type software', meta.get('upload_type') == 'software')
check('licencia MIT igual que pyproject y npm',
      meta.get('license') == 'MIT' and 'license = "MIT"' in pyproject
      and npm.get('license') == 'MIT')
_names = [c.get('name') for c in meta.get('creators', [])]
check('autor: el mismo nombre público de pyproject',
      'Jesús Quintana Fernández' in _names
      and 'Jesús Quintana Fernández' in pyproject, str(_names))
_titulo = meta.get('title', '')
check('título con la marca y el qué', 'Achander' in _titulo and 'WCAG' in _titulo, _titulo)
check('descripción presente y sin versión volátil (la pone el tag)',
      bool(meta.get('description', '').strip()) and '5.8' not in meta.get('description', ''))
check('keywords presentes', len(meta.get('keywords', [])) >= 4)
check('acceso abierto', meta.get('access_right') == 'open')

print('\nOK test_zenodo_meta' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
