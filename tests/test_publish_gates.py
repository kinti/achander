#!/usr/bin/env python3
"""El ritual de publicación verifica la TERCERA tienda: el registro MCP.

publish.yml ya esperaba a que PyPI y npm sirvieran la versión, pero el paso
del registro publicaba server.json y nadie comprobaba que el registro lo
SIRVIERA de verdad: la verificación era manual en cada release (lección
25-dic, hecha a mano en la 5.87.0 y la 5.88.0). Ahora el flujo consulta el
endpoint canónico (/v0.1/servers/<id>/versions/X — el /v0/servers?search=
está paginado y devuelve versiones viejas) con reintentos acotados y falla
en rojo si el registro no la sirve. Corre SIEMPRE: si la publicación se
saltó porque la versión ya estaba, la verificación lo confirma igual.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


wf = open(os.path.join(ROOT, '.github/workflows/publish.yml'), encoding='utf-8').read()

check('existe el paso que verifica el registro',
      'Verify the registry serves this version' in wf)
_step = wf.split('- name: Verify the registry serves this version', 1)
_step = _step[1].split('- name:', 1)[0] if len(_step) > 1 else ''
check('consulta el endpoint canónico del paquete',
      '/v0.1/servers/io.github.kinti%2Fa11y-toolkit/versions/' in _step, _step[:150])
check('reintentos acotados y ::error al agotarse',
      'seq 1' in _step and '::error::' in _step, _step[:300])
check('comprueba nombre Y versión del server.json servido',
      _step.count('io.github.kinti/a11y-toolkit') >= 1 and 'version' in _step)
check('la verificación corre siempre (sin condición if:)',
      'if:' not in _step, _step[:200])

# el paso vive DESPUÉS de publicar, no antes de las esperas de PyPI/npm
check('después del paso de publicación al registro',
      wf.index('Publish server.json to the MCP registry')
      < wf.index('Verify the registry serves this version'))

print('\nOK test_publish_gates' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
