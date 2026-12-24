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

# P2-2/P2-3 (auditoría 24-dic segunda): robustez ante mensajes hostiles y
# protocolo estricto. Todo por stdio con SUBPROCESO REAL: un crash mata el
# proceso y las respuestas restantes desaparecen.
REQ2 = [
    # surrogates: id, method y argumento — el servidor debe SOBREVIVIR y
    # responder (jamás rc 1 con stdout vacío)
    {'jsonrpc': '2.0', 'id': '\ud800', 'method': 'ping'},
    {'jsonrpc': '2.0', 'id': 21, 'method': '\ud83d'},
    {'jsonrpc': '2.0', 'id': 22, 'method': 'tools/call',
     'params': {'name': 'a11y_autofix', 'arguments': {'html': '<p>\ud800</p>', 'title': '\ud83d'}}},
    # jsonrpc ausente / versión falsa: Invalid Request
    {'id': 23, 'method': 'ping'},
    {'jsonrpc': '1.0', 'id': 24, 'method': 'ping'},
    # method no-string e id no-escalar: Invalid Request
    {'jsonrpc': '2.0', 'id': 25, 'method': 123},
    {'jsonrpc': '2.0', 'id': {'x': 1}, 'method': 'ping'},
    # params no-objeto en tools/call y prompts/get: Invalid Request
    {'jsonrpc': '2.0', 'id': 26, 'method': 'tools/call', 'params': 'no-objeto'},
    {'jsonrpc': '2.0', 'id': 27, 'method': 'prompts/get', 'params': ['x']},
    # arguments no-objeto: -32602 (antes AttributeError en result)
    {'jsonrpc': '2.0', 'id': 28, 'method': 'tools/call',
     'params': {'name': 'a11y_route', 'arguments': 'x'}},
    {'jsonrpc': '2.0', 'id': 29, 'method': 'tools/call',
     'params': {'name': 'a11y_route', 'arguments': ['x']}},
    # NaN literal: JSON inválido para el parser estricto → Parse error
    '{"jsonrpc":"2.0","id":30,"method":"ping"}',
    '{"jsonrpc":"2.0","id":NaN,"method":"ping"}',
    # control final: el servidor sigue vivo
    {'jsonrpc': '2.0', 'id': 31, 'method': 'ping'},
]
p2 = subprocess.run([sys.executable, '-m', 'a11y_toolkit.server'], cwd=ROOT,
                    input='\n'.join(json.dumps(r) if isinstance(r, dict) else r for r in REQ2),
                    capture_output=True, text=True, timeout=120)
respuestas2 = []
for line in p2.stdout.splitlines():
    if line.strip():
        try:
            respuestas2.append(json.loads(line))
        except json.JSONDecodeError:
            pass


def _por_id(mid):
    for m in respuestas2:
        if m.get('id') == mid:
            return m
    return {}


def err2(mid):
    return (_por_id(mid).get('error') or {}).get('code')


check('P2-2 surrogates: el servidor NO muere (rc distinto de 1 o respuestas)',
      p2.returncode != 1 or bool(respuestas2), f'rc={p2.returncode} stdout={p2.stdout[:80]!r}')
check('P2-2 surrogate en id: responde con el id degradado (?, marcador de '
      "errors='replace' al codificar), sesión viva",
      bool(respuestas2) and isinstance(respuestas2[0].get('id'), str)
      and respuestas2[0]['id'] == '?' and 'result' in respuestas2[0],
      f'respuestas={[str(m.get("id"))[:20] for m in respuestas2][:6]}')
check('P2-2 surrogate en method: -32600/-32601, proceso vivo',
      err2(21) in (-32600, -32601), str(_por_id(21))[:120])
check('P2-2 surrogate en argumentos: isError controlado, no crash',
      bool(_por_id(22)) and 'result' in _por_id(22), str(_por_id(22))[:120])
check('P2-3 jsonrpc ausente: -32600', err2(23) == -32600, str(_por_id(23))[:120])
check('P2-3 jsonrpc 1.0: -32600', err2(24) == -32600, str(_por_id(24))[:120])
check('P2-3 method numérico: -32600', err2(25) == -32600, str(_por_id(25))[:120])
_id_null_invalid = [m for m in respuestas2
                    if m.get('id') is None and (m.get('error') or {}).get('code') == -32600]
check('P2-3 id no-escalar: -32600 con id null (la basura NO se devuelve)',
      bool(_id_null_invalid) and not [m for m in respuestas2 if isinstance(m.get('id'), dict)]
      and 'NaN' not in p2.stdout,
      str(_id_null_invalid[:1])[:120])
check('P2-3 params no-objeto (tools/call): -32600', err2(26) == -32600, str(_por_id(26))[:120])
check('P2-3 params no-objeto (prompts/get): -32600', err2(27) == -32600, str(_por_id(27))[:120])
check('P2-3 arguments string: -32602', err2(28) == -32602, str(_por_id(28))[:120])
check('P2-3 arguments array: -32602', err2(29) == -32602, str(_por_id(29))[:120])
check('P2-3 NaN literal: Parse error -32700 con id null, nunca NaN emitido',
      any(m.get('id') is None and (m.get('error') or {}).get('code') == -32700
          for m in respuestas2) and 'NaN' not in p2.stdout,
      f'stdout={p2.stdout[:120]!r}')
check('control final: el servidor sigue respondiendo pings', bool(_por_id(31)),
      str([str(m.get('id'))[:20] for m in respuestas2])[:80])

print('\nOK test_jsonrpc_contract' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
