#!/usr/bin/env python3
"""Test de humo del servidor MCP: handshake, tools/list, prompts y llamadas reales."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from a11y_toolkit import server  # noqa: E402
REQ = [
    {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
     'params': {'protocolVersion': '2024-11-05', 'capabilities': {},
                'clientInfo': {'name': 'test'}}},
    {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
    {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
    {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
     'params': {'name': 'a11y_contrast_pair',
                'arguments': {'fg': '#999999', 'bg': '#ffffff'}}},
    {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call',
     'params': {'name': 'a11y_route',
                'arguments': {'goal': 'contrast fix', 'lang': 'en'}}},
    {'jsonrpc': '2.0', 'id': 5, 'method': 'tools/call',
     'params': {'name': 'a11y_aria_live_snippet', 'arguments': {}}},
    {'jsonrpc': '2.0', 'id': 6, 'method': 'tools/call',
     'params': {'name': 'a11y_contrast_image',
                'arguments': {'path': '/no/existe.jpg', 'text_color': '#fff'}}},
    {'jsonrpc': '2.0', 'id': 7, 'method': 'prompts/list'},
    {'jsonrpc': '2.0', 'id': 8, 'method': 'prompts/get',
     'params': {'name': 'audit-page', 'arguments': {'url': 'https://ejemplo.test'}}},
    {'jsonrpc': '2.0', 'id': 9, 'method': 'tools/call',
     'params': {'name': 'a11y_audit_url',
                'arguments': {'html': '<html><body><img src="x.png"><p onclick="ir()">clic</p></body></html>',
                              'lang': 'en'}}},
    {'jsonrpc': '2.0', 'id': 10, 'method': 'tools/call',
     'params': {'name': 'a11y_contrast_pair',
                'arguments': {'fg': 'hsl(0,0%,60%)', 'bg': 'white'}}},
    {'jsonrpc': '2.0', 'id': 14, 'method': 'tools/call',
     'params': {'name': 'a11y_criterion', 'arguments': {'code': '2.5.8', 'lang': 'en'}}},
    {'jsonrpc': '2.0', 'id': 15, 'method': 'tools/call',
     'params': {'name': 'a11y_badge', 'arguments': {'score': 92, 'lang': 'en'}}},
    {'jsonrpc': '2.0', 'id': 16, 'method': 'tools/call',
     'params': {'name': 'a11y_autofix',
                'arguments': {'html': '<html><head><meta name="viewport" content="width=device-width, user-scalable=no"><title></title></head><body><input type="email" name="correo"></body></html>', 'lang': 'es', 'title': 'T'}}},
    # F14 (revisión 2026-12-23): page_lang por MCP — válido sella, hostil es error
    {'jsonrpc': '2.0', 'id': 17, 'method': 'tools/call',
     'params': {'name': 'a11y_patches',
                'arguments': {'html': '<html><head><title>t</title></head><body></body></html>',
                              'page_lang': 'es" onclick="evil'}}},
    {'jsonrpc': '2.0', 'id': 18, 'method': 'tools/call',
     'params': {'name': 'a11y_patches',
                'arguments': {'html': '<html><head><title>t</title></head><body></body></html>',
                              'page_lang': 'gl'}}},
]

p = subprocess.run([sys.executable, '-m', 'a11y_toolkit.server'], cwd=ROOT,
                   input='\n'.join(json.dumps(r) for r in REQ),
                   capture_output=True, text=True, timeout=120)
resp = [json.loads(l) for l in p.stdout.splitlines() if l.strip()]
por_id = {r.get('id'): r for r in resp}

init = por_id[1]['result']
assert init['serverInfo']['name'] == 'a11y-toolkit' and init['serverInfo']['version'] == server.VERSION, (
    f"init responde {init['serverInfo']['version']}, server.VERSION={server.VERSION}")
assert 'WCAG' in init['instructions'] and 'prompts' in init['capabilities']

nombres = [t['name'] for t in por_id[2]['result']['tools']]
assert len(nombres) == len(server.TOOLS) and 'a11y_html_validate' in nombres and 'a11y_forms' in nombres, nombres
assert 'a11y_oracle' in nombres and 'a11y_contrast_dom' in nombres, nombres
assert all(t['description'][0].isupper() for t in por_id[2]['result']['tools'])  # EN-first

d = json.loads(por_id[3]['result']['content'][0]['text'])
assert abs(d['ratio'] - 2.85) < 0.02 and d['verdicts'][0]['passes'] is False
ruta4 = json.loads(por_id[4]['result']['content'][0]['text'])
assert ruta4['route'] == 'contrast' and ruta4['steps'][0]['tool'] == 'a11y_contrast_pair', ruta4['route']
snip = por_id[5]['result']['content'][0]['text']
assert 'alm-panel' in snip and "closest('.alm-panel')" in snip
assert por_id[6]['result'].get('isError') is True

prompts = por_id[7]['result']['prompts']
assert {x['name'] for x in prompts} == {'audit-page', 'fix-contrast', 'pre-deploy-check', 'blindfold-task'}
pr = por_id[8]['result']
assert pr['messages'][0]['content']['text'].startswith('Run a full accessibility audit of https://ejemplo.test')

aud = json.loads(por_id[9]['result']['content'][0]['text'])
crit = {h['criterion'] for h in aud['findings']}
assert any(c.startswith('1.1.1') for c in crit), crit   # img sin alt vía html inline
assert any(c.startswith('2.1.1') for c in crit), crit   # onclick en <p>
assert '1.1.1 Non-text Content' in crit, sorted(crit)  # el criterion completo, no solo el código

fx = json.loads(por_id[16]['result']['content'][0]['text'])
fxs = sorted(a['signal'] for a in fx['applied'])
assert fxs == ['autocomplete', 'lang_missing', 'title_missing', 'zoom_no'], fxs
assert 'user-scalable' not in fx['fixed_html'] and 'autocomplete="email"' in fx['fixed_html']
b15 = por_id[15]['result']['content'][0]['text']
assert b15.startswith('<svg') and '92/100' in b15 and 'role="img"' in b15
c14 = json.loads(por_id[14]['result']['content'][0]['text'])
assert c14['criterion'].startswith('2.5.8') and '24×24' in c14['requires'] and c14['level'] == 'AA'
d2 = json.loads(por_id[10]['result']['content'][0]['text'])
assert d2['text'] == '#999999' and abs(d2['ratio'] - 2.85) < 0.02  # hsl + name CSS

# page_lang por MCP (F14): el valor hostil es ERROR visible, jamás silencio
# (el mensaje cita el valor rechazado — truncado a 32 y escapado por JSON)
err17 = por_id[17]['result']
assert err17.get('isError') is True and 'page language' in err17['content'][0]['text'], err17
ps18 = json.loads(por_id[18]['result']['content'][0]['text'])
assert ps18['patch_set']['params'].get('page_lang') == 'gl', ps18['patch_set']['params']
assert '<html lang="gl">' in ps18['result']['fixed_html'] and any(
    a['signal'] == 'lang_missing' for a in ps18['result']['applied'])

print('TESTS MCP PASAN ✓ (handshake+instructions, tools EN, 4 prompts, criterion 2.5.8, audit html inline, hsl/nombres)')

REQ2 = [
    {'jsonrpc': '2.0', 'id': 10, 'method': 'initialize', 'params': {'protocolVersion': '2024-11-05', 'capabilities': {}, 'clientInfo': {'name': 't'}}},
    {'jsonrpc': '2.0', 'id': 11, 'method': 'tools/call', 'params': {'name': 'a11y_contrast_pair', 'arguments': {'fg': '#999999', 'bg': '#ffffff', 'lang': 'en'}}},
    {'jsonrpc': '2.0', 'id': 12, 'method': 'tools/call', 'params': {'name': 'a11y_badge', 'arguments': {'score': 92, 'lang': 'en'}}},
    {'jsonrpc': '2.0', 'id': 13, 'method': 'prompts/call', 'params': {'name': 'blindfold-task', 'arguments': {'url': 'https://acme.eu/signup', 'goal': 'create an account', 'language': 'es'}}},
]
p2 = subprocess.run([sys.executable, '-m', 'a11y_toolkit.server'], cwd=ROOT,
                    input='\n'.join(json.dumps(r) for r in REQ2),
                    capture_output=True, text=True, timeout=60)
r2 = {json.loads(l).get('id'): json.loads(l) for l in p2.stdout.splitlines() if l.strip()}
d_en = json.loads(r2[11]['result']['content'][0]['text'])
assert d_en['verdicts'][0]['criterion'].startswith('1.4.3 Contrast')
badge_en = r2[12]['result']['content'][0]['text']
assert badge_en.startswith('<svg') and '92/100' in badge_en
prompt_es = r2[13]['result']['messages'][0]['content']['text']
assert prompt_es.startswith('PRUEBA A CIEGAS')
# 5.12: modo señal de a11y_criterion (criterio + reglas ACT con URL oficial)
_req_sig = {'jsonrpc': '2.0', 'id': 99, 'method': 'tools/call',
            'params': {'name': 'a11y_criterion',
                       'arguments': {'signal': 'ctrl_name', 'lang': 'en'}}}
_psig = subprocess.run([sys.executable, '-m', 'a11y_toolkit.server'], cwd=ROOT,
                       input=json.dumps(_req_sig), capture_output=True, text=True, timeout=60)
_rline = [json.loads(l) for l in _psig.stdout.splitlines() if l.strip()][-1]
_sig = json.loads(_rline['result']['content'][0]['text'])
# 4 = las reglas que declara ctrl_name: 97a4e1 (button), c487ae (link), m6b1q3 (menuitem), 2t702h (summary)
assert _sig['criterion'].startswith('4.1.2') and len(_sig['act_rules']) == 4, _sig
assert all(r['url'].startswith('https://www.w3.org/WAI/standards-guidelines/act/rules/') for r in _sig['act_rules'])
assert _sig['understanding'].startswith('https://www.w3.org/WAI/WCAG22/Understanding/name-role-value')
print('A11Y_CRITERION SIGNAL MODE OK ✓ (criterio + 4 reglas ACT + URLs w3.org)')
print('MULTILINGUE MCP OK ✓ (EN pair + EN/EAA declaration + prompt ES)')

# ── 5.26.1: protocolo — stdio UTF-8 forzado, protocolVersion sin eco, enums ──
# initialize responde la versión que SOPORTAMOS, nunca eco de la del cliente
_p3 = subprocess.run([sys.executable, '-m', 'a11y_toolkit.server'], cwd=ROOT,
                     input=json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                                       'params': {'protocolVersion': '2099-99-99'}}),
                     capture_output=True, text=True, timeout=60)
_r3 = json.loads(_p3.stdout.splitlines()[0])
assert _r3['result']['protocolVersion'] == '2025-11-25', _r3['result']['protocolVersion']


# main() reconfigura stdio a UTF-8: un pipe cp1252 no puede matar el server
class _StubStream:
    def __init__(self):
        self.calls = []

    def reconfigure(self, **kw):
        self.calls.append(kw)

    def __iter__(self):
        return iter(())


_sin, _sout = _StubStream(), _StubStream()
_real_in, _real_out = sys.stdin, sys.stdout
sys.stdin, sys.stdout = _sin, _sout
try:
    server.main()   # EOF inmediato: solo reconfigurar y salir limpio
finally:
    sys.stdin, sys.stdout = _real_in, _real_out
assert _sin.calls == [{'encoding': 'utf-8', 'errors': 'replace'}], _sin.calls
# P2-2 (auditoría 24-dic segunda): stdout también degrada (errors='replace'):
# un surrogate en id/method/argumentos ya no mata el proceso
assert _sout.calls == [{'encoding': 'utf-8', 'errors': 'replace'}], _sout.calls

# aria_live: lang omitido = EN (el schema dice "en default"; antes salía es)
assert "ALM_LANG='en'" in server.invoke('a11y_aria_live_snippet', {})['content'][0]['text']
assert "ALM_LANG='en'" not in server.invoke('a11y_aria_live_snippet',
                                            {'lang': 'es'})['content'][0]['text']
assert "ALM_LANG='en'" in server.invoke('a11y_aria_live_snippet',
                                        {'lang': 'en'})['content'][0]['text']

# ledger: action inválida → error de la tool nombrándola, no 'unknown tool'
_led = json.loads(server.invoke('a11y_ledger', {'action': 'frobnicate'})['content'][0]['text'])
assert 'frobnicate' in _led['error'] and 'record' in _led['valid_actions'], _led
assert 'unknown tool' not in _led['error']

# journey: verify-only con SOLO verify_record; el camino juez exige el trio
_sch = next(t for t in server.TOOLS if t['name'] == 'a11y_journey_verdict')['inputSchema']
assert not [k for k in ('task', 'steps', 'outcome') if k in _sch.get('required', [])]
_TASK = {'goal': 'sign up', 'kind': 'sign-up'}
_STEPS = [{'action': 'click', 'target': 'Sign up', 'perceived': 'ok'}]
_OUT = {'completed': True, 'gave_up': False, 'workaround_used': False, 'notes': ''}
_rec = json.loads(server.invoke('a11y_journey_verdict',
                                {'task': _TASK, 'steps': _STEPS, 'outcome': _OUT,
                                 'seal': True})['content'][0]['text'])
_ver = json.loads(server.invoke('a11y_journey_verdict',
                                {'verify_record': _rec})['content'][0]['text'])
assert 'error' not in _ver, _ver
_miss = json.loads(server.invoke('a11y_journey_verdict', {'steps': _STEPS})['content'][0]['text'])
assert 'error' in _miss and 'task' in _miss['error'] and 'outcome' in _miss['error'], _miss
print('PROTOCOLO 5.26.1 OK ✓ (UTF-8 forzado, negociación 2024/2025/última, ledger enum, snippet en, journey verify-only)')

# ── 2026-11-25: structuredContent — el objeto viaja como JSON nativo cuando
# la sesión negociada es moderna (>= 2025-06-18); el texto sigue para los viejos
_req_mod = [
    {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
     'params': {'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 't'}}},
    {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
    {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
     'params': {'name': 'a11y_contrast_pair', 'arguments': {'fg': '#777777', 'bg': '#ffffff'}}},
]
_pm = subprocess.run([sys.executable, '-m', 'a11y_toolkit.server'], cwd=ROOT,
                     input='\n'.join(json.dumps(r) for r in _req_mod),
                     capture_output=True, text=True, timeout=60)
_rm = {json.loads(l).get('id'): json.loads(l) for l in _pm.stdout.splitlines() if l.strip()}
assert _rm[1]['result']['protocolVersion'] == '2025-11-25'
_sc = _rm[2]['result'].get('structuredContent')
assert _sc and _sc.get('ratio', 0) > 4, _sc
assert json.loads(_rm[2]['result']['content'][0]['text']) == _sc, 'texto y nativo difieren'
# la sesión VIEJA de arriba (REQ2, 2024-11-05) NO lleva structuredContent
assert 'structuredContent' not in r2[11]['result']
print('STRUCTURED CONTENT OK ✓ (2025-11-25 nativo + 2024-11-05 texto solo)')
