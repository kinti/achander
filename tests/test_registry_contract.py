#!/usr/bin/env python3
"""A-03 de la auditoría 24-dic: el comando que un cliente del MCP
Registry construye a partir de server.json ARRANCA el servidor.

`packageArguments` son argumentos del binario del paquete;
`runtimeArguments` (con `runtimeHint`) van al runtime (npx/uvx). Con la
semántica anterior, un cliente que montara `npx -y <identifier>
<packageArguments>` obtenía la ayuda de la CLI y exit 2, nunca el
servidor MCP. Aquí se reconstruyen AMBOS comandos canónicos y se valida
la forma del esquema 2025-12-11.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


server = json.load(open(os.path.join(ROOT, 'server.json'), encoding='utf-8'))

for pkg in server['packages']:
    rid = pkg['identifier']
    rt = pkg.get('runtimeHint')
    rargs = [a['value'] for a in pkg.get('runtimeArguments', [])]
    pargs = [a['value'] for a in pkg.get('packageArguments', [])]
    check(f'{rid}: runtimeHint presente con runtimeArguments',
          bool(rt) and bool(rargs), f'rt={rt} rargs={rargs}')
    check(f'{rid}: packageArguments vacío (el servidor no toma flags de arranque)',
          pargs == [], str(pargs))
    if rt == 'npx':
        derived = ['npx'] + rargs
        check('npm: el comando derivado es el documentado que SÍ arranca',
              derived == ['npx', '-y', '-p', rid, 'a11y-toolkit-mcp'], str(derived))
    elif rt == 'uvx':
        derived = ['uvx'] + rargs
        check('pypi: el comando derivado es el documentado que SÍ arranca',
              derived == ['uvx', '--from', 'a11y-toolkit', 'a11y-toolkit-mcp'], str(derived))

# el paquete npm realmente tiene ese bin: el comando derivado no es humo
npm_pkg = json.load(open(os.path.join(ROOT, 'npm', 'package.json'), encoding='utf-8'))
check('el bin a11y-toolkit-mcp existe en el paquete npm',
      'a11y-toolkit-mcp' in npm_pkg.get('bin', {}), str(npm_pkg.get('bin')))

print('\nOK test_registry_contract' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
