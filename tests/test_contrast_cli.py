#!/usr/bin/env python3
"""A-06 + M-04 de la auditoría 24-dic: la CLI de contraste no miente.

Errores de dominio → código de salida 1 (falsos verdes en CI fuera),
flags desconocidos rechazados, `--lang` desconocido no cae al español en
silencio, `--help` funciona, y `parse_color` exige el `#` (CSS no acepta
`facade` como color y nosotros tampoco).
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


def cli(*args):
    return subprocess.run([sys.executable, '-m', 'a11y_toolkit.a11y', *args],
                          capture_output=True, text=True, cwd=ROOT,
                          env={**os.environ, 'PYTHONPATH': ROOT})

# A-06: errores de dominio → rc 1 (hoy: rc 0)
r = cli('pair', 'nope', '#fff')
check('pair con color inválido: rc 1', r.returncode == 1,
      'rc=%r out=%r' % (r.returncode, r.stdout[:120]))
r = cli('image', '/no/such/file.png', '--text', '#fff')
check('image con fichero inexistente: rc 1', r.returncode == 1,
      'rc=%r' % r.returncode)
r = cli('pair', '#999', '#fff', '--bogus')
check('flag desconocido: rechazado (rc 2 o error rc 1)', r.returncode in (1, 2),
      'rc=%r out=%r' % (r.returncode, r.stdout[:120]))
r = cli('pair', '#999', '#fff', '--lang')
check('--lang sin valor: rechazado', r.returncode in (1, 2),
      'rc=%r' % r.returncode)
r = cli('pair', '#999', '#fff', '--lang', 'xx')
check('--lang desconocido: error o inglés, jamás español en silencio',
      r.returncode != 0 or '"lang": "xx"' not in r.stdout
      and 'Ratio' not in r.stdout and 'contraste' not in r.stdout.lower(),
      'rc=%r out=%r' % (r.returncode, r.stdout[:160]))
r = cli('pair', '--help')
check('--help: rc 0 con usage', r.returncode == 0 and 'usage' in r.stdout.lower(),
      'rc=%r' % r.returncode)

# control: un par válido sigue en rc 0
r = cli('pair', '#767676', '#ffffff')
check('par válido: rc 0', r.returncode == 0 and '"ratio"' in r.stdout,
      'rc=%r' % r.returncode)

# M-04: hex sin # no es color CSS
from a11y_toolkit.contrast import parse_color  # noqa: E402
check('parse_color("facade") → None', parse_color('facade') is None,
      str(parse_color('facade')))
check('parse_color("fff") → None', parse_color('fff') is None,
      str(parse_color('fff')))
check('parse_color("#fff") sigue funcionando',
      (parse_color('#fff') or {}).get('r') == 255)
check('parse_color("#facade") sigue funcionando',
      (parse_color('#facade') or {}).get('r') == 250,
      str(parse_color('#facade')))

# ── P3-1 (auditoría 24-dic segunda): sample es entero positivo finito ──────
# Antes: 0 y negativos se normalizaban en silencio a 1 (paso disfrazado) y
# 1e400/inf mataban con OverflowError fuera del except.
import tempfile  # noqa: E402
from a11y_toolkit.contrast import image_contrast  # noqa: E402
with tempfile.TemporaryDirectory(prefix='a11y-p3') as _d:
    ppm = os.path.join(_d, 'w.ppm')
    with open(ppm, 'wb') as f:
        f.write(b'P6\n2 2\n255\n' + b'\xff' * 12)
    for _mal in (0, -3, 1.5, float('inf'), 1e400):
        r = image_contrast(ppm, '#000000', sample=_mal)
        check(f'image sample={_mal!r} → error de dominio (jamás paso silencioso)',
              bool(r.get('error')) and 'sample' in str(r['error']),
              str(r)[:120])
    r = image_contrast(ppm, '#000000', sample=4)
    check('image sample=4 sigue midiendo',
          'error' not in r and r.get('worst_ratio') is not None, str(r)[:120])

print('\nOK test_contrast_cli' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
