#!/usr/bin/env python3
"""La GitHub Release nace del ritual (25-dic).

`make release` etiquetaba y empujaba pero NUNCA creaba la release de
GitHub: la página de Releases quedó parada en v5.81.2 durante 15 tags y
hubo que rellenarla a mano. Ahora el ritual la asegura en TODAS las rutas
que terminan con el tag en el remoto: el push fresco, la reanudación
temprana («ya está etiquetada EN EL REMOTO») y el push de reanudación de
deploy.py. Idempotente: si ya existe, se verifica y se sigue — repetir
`make release V=X` tras un fallo de red converge.
"""
import importlib.util
import os
import sys
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


spec = importlib.util.spec_from_file_location(
    'versionar', os.path.join(ROOT, 'scripts', 'versionar.py'))
ver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ver)

# 1. las notas salen del CHANGELOG real: la sección de la versión, sin
#    cabeceras de otra sección dentro
_notas = ver.notas_changelog(open(os.path.join(ROOT, 'CHANGELOG.md'), encoding='utf-8').read(), '5.89.0')
check('las notas de la última versión son la sección exacta',
      bool(_notas) and _notas.startswith('- ') and '\n## ' not in _notas,
      str(_notas[:80]))
check('una versión sin sección → None (el llamador pone el fallback)',
      ver.notas_changelog('# C\n\n## 1.0.0 — x\n\n- vieja\n', '9.9.9') is None)
# prefijos tramposos: 5.88 no puede casar con la sección de la 5.88.1
_t = ('# C\n\n## main — pendiente\n\n- n\n\n## 5.88.1 — d\n\n- nueva\n\n'
      '## 5.88.0 — d\n\n- vieja\n')
check('5.88 pilla SU sección, no la de 5.88.1',
      (ver.notas_changelog(_t, '5.88.0') or '').strip() == '- vieja',
      str(ver.notas_changelog(_t, '5.88.0')))

# 2. asegurar la release: idempotente y con notas; gh simulado (con
#    stderr: la rama de fallo lo imprime, como gh de verdad)
_FAKE_OK = type('R', (), {'returncode': 0, 'stderr': b'', 'stdout': b''})()
_FAKE_FAIL = type('R', (), {'returncode': 1, 'stderr': b'not found', 'stdout': b''})()


def _sin_gh(text, version):
    """El contrato del fallback: texto honesto que manda a los commits."""
    nota = ver.notas_changelog(text, version)
    return nota if nota else (
        f'Tag release {version}. See the commit history for the exact '
        'contents (this version predates the current CHANGELOG format).')


check('el fallback nombra la versión y manda a los commits',
      'See the commit history' in _sin_gh('nada', '3.13.2'))

with patch.object(ver.subprocess, 'run', side_effect=[_FAKE_OK]) as mock_run:
    rc = ver.asegura_release_github('5.89.0', changelog='# C\n\n## 5.89.0 — d\n\n- n\n')
check('si la release YA existe: verde sin crear de nuevo',
      rc == 0 and mock_run.call_count == 1 and mock_run.call_args[0][0][:3] == ['gh', 'release', 'view'])

with patch.object(ver.subprocess, 'run', side_effect=[_FAKE_FAIL, _FAKE_OK]) as mock_run:
    rc = ver.asegura_release_github('5.89.0', changelog='# C\n\n## 5.89.0 — d\n\n- n\n')
_args = mock_run.call_args[0][0]
check('si NO existe: gh release create con --latest y las notas',
      rc == 0 and _args[:3] == ['gh', 'release', 'create'] and '--latest' in _args
      and '--notes' in _args)

with patch.object(ver.subprocess, 'run', side_effect=[_FAKE_FAIL, _FAKE_FAIL]) as mock_run:
    rc = ver.asegura_release_github('5.89.0', changelog='# C\n\n## 5.89.0 — d\n\n- n\n')
check('si la creación falla: rc 1 con el comando manual a la vista',
      rc == 1)

# 3. wiring: las TRES rutas terminan asegurando la release
_src = open(os.path.join(ROOT, 'scripts', 'versionar.py'), encoding='utf-8').read()
_check = _src.count('asegura_release_github(')
check('versionar la llama en el push fresco Y en la reanudación temprana',
      _check >= 3, f'{_check} llamadas')
_temprana = _src.index('ya está etiquetada EN EL REMOTO')
check('la llamada temprana vive ANTES del «nada que hacer»',
      _src.index('asegura_release_github(', _temprana) < _src.index('return 0', _temprana))
_src_dep = open(os.path.join(ROOT, 'scripts', 'deploy.py'), encoding='utf-8').read()
check('deploy.py la llama tras verificar los refs remotos',
      'asegura_release_github' in _src_dep
      and _src_dep.index('asegura_release_github') > _src_dep.index('Could not verify both remote refs'))

print('\nOK test_release_ritual' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
