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

# ── P2-5 (auditoría 24-dic segunda): los READMEs citan comandos que EXISTEN ──
# La lección: README.es/gl listaban `evidence`, `vpat` y `openacr`, retirados
# en 5.81.0 (los generadores de conformidad viven en el SaaS). Todo token en
# backticks dentro de una fila de tabla debe ser un subcomando de la CLI, una
# tool MCP, un prompt o uno de los pocos no-comandos declarados; un token
# nuevo y desconocido ROMPE, para que citar algo retirado sea imposible.
import re as _re  # noqa: E402
import inspect as _insp  # noqa: E402
from a11y_toolkit import server as _srv  # noqa: E402
from a11y_toolkit import a11y as _cli_mod  # noqa: E402
_subcomandos = set(_re.findall(r"^    '([a-z0-9-]+)': \(", _insp.getsource(_cli_mod), _re.M))
_tools = {t['name'] for t in _srv.TOOLS}
_prompts = set(_srv._PROMPT_NAMES)
# tokens de tabla que NO son comandos y se citan a propósito (campos de
# informe y targets de make documentados): declarados, nunca sorpresa
_NO_COMANDO = {'computed_roles', 'html-aria', 'audit-page', 'pre-deploy-check',
               'a11y-toolkit-mcp', 'aria-live', 'prefers-reduced-motion',
               'aria-busy', 'aria-controls'}
_desconocidos = []
for _f in ('README.md', 'README.es.md', 'README.gl.md'):
    for _linea in open(os.path.join(ROOT, _f), encoding='utf-8'):
        if not _linea.startswith('|'):
            continue
        for _tok in _re.findall(r'`([a-z][a-z0-9_-]{1,24})`', _linea):
            if _tok not in _subcomandos | _tools | _prompts | _NO_COMANDO:
                _desconocidos.append(f'{_f}: {_tok}')
check('los tres READMEs citan solo comandos que existen (tabla por tabla)',
      not _desconocidos, '; '.join(_desconocidos[:6]))
_retirados = [f'{_f}:{n}' for n in ('`evidence`', '`vpat`', '`openacr`')
              for _f in ('README.md', 'README.es.md', 'README.gl.md')
              if n in open(os.path.join(ROOT, _f), encoding='utf-8').read()]
check('los nombres retirados (evidence/vpat/openacr) no vuelven a ningún README',
      not _retirados, '; '.join(_retirados))

print('\nOK test_cli_surface' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
