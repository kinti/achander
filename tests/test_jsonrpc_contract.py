#!/usr/bin/env python3
"""M-05 de la auditoría 24-dic: errores de PROTOCOLO como errores de
protocolo.

Tool desconocida, parámetro requerido ausente y tipo violado son
`-32602 Invalid params` (JSON-RPC 2.0), no un result con isError. Lo
mismo para un prompt desconocido. El dominio de la tool (color inválido,
red caída) sigue siendo result+isError: eso es un error de EJECUCIÓN.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

REQ = [
    {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
     'params': {'protocolVersion': '2024-11-05', 'capabilities': {},
                'clientInfo': {'name': 't'}}},
    {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
     'params': {'name': 'nope', 'arguments': {}}},
    {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
     'params': {'name': 'a11y_contrast_pair', 'arguments': {'bg': '#ffffff'}}},
    {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call',
     'params': {'name': 'a11y_contrast_pair',
                'arguments': {'fg': 123, 'bg': '#ffffff'}}},
    {'jsonrpc': '2.0', 'id': 5, 'method': 'prompts/get',
     'params': {'name': 'nope', 'arguments': {}}},
    {'jsonrpc': '2.0', 'id': 6, 'method': 'tools/call',
     'params': {'name': 'a11y_contrast_pair',
                'arguments': {'fg': '#999999', 'bg': '#ffffff'}}},
    {'jsonrpc': '2.0', 'id': 7, 'method': 'initialize', 'params': 'no-objeto'},
]

p = subprocess.run([sys.executable, '-m', 'a11y_toolkit.server'], cwd=ROOT,
                   input='\n'.join(json.dumps(r) for r in REQ),
                   capture_output=True, text=True, timeout=120)
resp = {}
for line in p.stdout.splitlines():
    if line.strip():
        try:
            m = json.loads(line)
            resp[m.get('id')] = m
        except json.JSONDecodeError:
            continue

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


def err_code(mid):
    m = resp.get(mid) or {}
    e = m.get('error') or {}
    return e.get('code')


check('handshake: result normal', 1 in resp and 'result' in resp[1], str(resp.get(1))[:120])
check('tool desconocida: -32602', err_code(2) == -32602, str(resp.get(2))[:160])
check('requerido ausente (fg): -32602',
      err_code(3) == -32602 and 'fg' in str((resp.get(3) or {}).get('error', {})),
      str(resp.get(3))[:160])
check('tipo violado (fg=123): -32602', err_code(4) == -32602, str(resp.get(4))[:160])
check('prompt desconocido: -32602', err_code(5) == -32602, str(resp.get(5))[:160])
_r6 = resp.get(6) or {}
check('control: llamada válida sigue en result con ratio',
      'result' in _r6 and 'ratio' in str(_r6.get('result', {}).get('structuredContent', _r6.get('result'))),
      str(_r6)[:160])
check('initialize con params no-objeto: error JSON-RPC',
      'error' in (resp.get(7) or {}), str(resp.get(7))[:160])

print('\nOK test_jsonrpc_contract' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
