#!/usr/bin/env python3
"""M-11 de la auditoría 24-dic: la superficie CLI no miente.

`init` devuelve 1 cuando el gate NO se pudo instalar (antes 0: los
automatismos creían instalado lo que no estaba), `doctor` valida sus
flags (--help funciona, flag desconocido rc 2) y existe `--version`
global.
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


def cli(*args, **kw):
    return subprocess.run([sys.executable, '-m', 'a11y_toolkit.a11y', *args],
                          capture_output=True, text=True, cwd=ROOT,
                          env={**os.environ, 'PYTHONPATH': ROOT}, **kw)


# 1. init con settings ilegible: rc 1 (el gate NO quedó instalado)
with tempfile.TemporaryDirectory(prefix='a11y-init-') as work:
    bad = os.path.join(work, '.claude')
    os.makedirs(bad, exist_ok=True)
    with open(os.path.join(bad, 'settings.json'), 'w', encoding='utf-8') as f:
        f.write('{broken')
    r = cli('init', work)
    check('init con settings ilegible: rc 1', r.returncode == 1,
          'rc=%r out=%r' % (r.returncode, r.stdout[-200:]))

# 2. doctor: --help rc 0 con usage
r = cli('doctor', '--help')
check('doctor --help: rc 0 con usage', r.returncode == 0 and 'usage' in (r.stdout + r.stderr).lower(),
      'rc=%r' % r.returncode)

# 3. doctor: flag desconocido rc 2
r = cli('doctor', '--definitely-not-a-flag')
check('doctor flag desconocido: rc 2', r.returncode == 2, 'rc=%r' % r.returncode)

# 4. --version global
from a11y_toolkit import __version__ as VER  # noqa: E402
r = cli('--version')
check('--version: rc 0 y muestra la versión real',
      r.returncode == 0 and VER in r.stdout, 'rc=%r out=%r' % (r.returncode, r.stdout[:80]))

# 5. control: doctor sin flags sigue funcionando (texto, rc del veredicto)
r = cli('doctor')
check('doctor sin flags: corre los checks (salida con [+]/[~]/[x])',
      any(m in r.stdout for m in ('[+]', '[~]', '[x]')) or 'READY' in r.stdout or 'DEGRADED' in r.stdout,
      r.stdout[:120])

print('\nOK test_cli_surface' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
