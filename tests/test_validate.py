#!/usr/bin/env python3
"""F09 (revisión externa 2026-12-23): la integración W3C Nu tenía CERO pruebas.
`_call` es la única frontera de red — aquí se sustituye por un doble y se
clava el mapeo de mensajes, el aviso de privacidad por idioma, el modo POST
de HTML (no comparte URL) y la base self-hosted. Además F06: --lang acepta
todos los packs presentes (pt-BR incluido) sin romper nada."""

import io
import json
import os
import sys
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from a11y_toolkit import a11yvalidate  # noqa: E402

# doble de red: la respuesta CANNEADA del servicio Nu
_CANNED = {'messages': [
    {'type': 'error', 'lastLine': 3,
     'message': 'An “img” element must have an “alt” attribute'},
    {'type': 'error', 'lastLine': 7,
     'message': 'Bad value “banana” for attribute “role” on element “div”'},
    {'type': 'info', 'lastLine': 1, 'message': 'info que no cuenta'},
]}
_llamadas = []


def _doble(data=None, url=None, timeout=60, base_url=None):
    _llamadas.append({'data': data, 'url': url, 'base_url': base_url})
    return _CANNED


a11yvalidate._call = _doble

# 1. modo URL: GET, mensaje → hallazgo, criterio mapeado donde solapa
r = a11yvalidate.validate_url('https://ejemplo.test/', lang='en')
assert r['mode'] == 'w3c-nu' and 'error' not in r, r.get('error')
assert r['summary'] == {'high': 0, 'medium': 2, 'low': 0}, r['summary']
crits = {h['criterion'] for h in r['findings']}
assert '1.1.1' in crits and '4.1.2' in crits, crits
assert r['findings'][0]['line'] == 3 and r['findings'][0]['signal'] == 'html_invalid'
assert _llamadas[-1]['url'] == 'https://ejemplo.test/' and _llamadas[-1]['data'] is None
print('1. validate_url: mapeo 1.1.1/4.1.2, severidades y línea ✓')

# 2. modo HTML: POST del contenido, SIN url compartida; textos en es
r2 = a11yvalidate.validate_html('<html><body></body></html>', lang='es')
assert _llamadas[-1]['data'] == '<html><body></body></html>' and _llamadas[-1]['url'] is None
assert r2['findings'][0]['remediation'].startswith('Corrige'), r2['findings'][0]
assert 'validador' in r2['notice'] and 'Report from' not in r2['notice']
print('2. validate_html: POST sin URL, remedio y aviso en español ✓')

# 3. idiomas de pack completos (F06): pt-BR funciona, cae al aviso en
r3 = a11yvalidate.validate_html('<html>', lang='pt-BR')
assert 'error' not in r3 and 'validator.w3.org' in r3['notice']
print('3. pt-BR aceptado (aviso en inglés, contrato documentado) ✓')

# 4. self-hosted: la base viaja a la llamada (ruta de privacidad)
a11yvalidate.validate_html('<html>', base_url='http://vnu.interno/nu')
assert _llamadas[-1]['base_url'] == 'http://vnu.interno/nu'
print('4. base_url self-hosted llega al doble ✓')

# 5. CLI: fichero inexistente → error JSON + rc 1; fichero bueno → rc 0
_f = os.path.join(ROOT, 'tests', 'no-existe.html')
_buf = io.StringIO()
with redirect_stdout(_buf):
    rc = a11yvalidate.main(['--file', _f])
assert rc == 1 and _buf.getvalue().startswith('{"error"'), _buf.getvalue()[:80]
open('/tmp/validate-ok.html', 'w').write('<html><body></body></html>')
_buf2 = io.StringIO()
with redirect_stdout(_buf2):
    rc2 = a11yvalidate.main(['--file', '/tmp/validate-ok.html', '--lang', 'pt-BR'])
assert rc2 == 0 and json.loads(_buf2.getvalue())['mode'] == 'w3c-nu'
print('5. CLI: error controlado rc 1; --lang pt-BR hasta el final ✓')

# 6. F06 estático: NINGÚN add_argument('--lang') del motor puede quedarse
# en una lista fija es/en — los choices salen de los packs presentes
import re  # noqa: E402
from a11y_toolkit import a11yi18n  # noqa: E402
_disponibles = set(a11yi18n.available())
_cerrados = []
for _fich in sorted(os.listdir(os.path.join(ROOT, 'a11y_toolkit'))):
    if not _fich.endswith('.py'):
        continue
    _src = open(os.path.join(ROOT, 'a11y_toolkit', _fich), encoding='utf-8').read()
    for _m in re.finditer(r"add_argument\('--lang'[^\n]*", _src):
        _lin = _m.group(0)
        if 'choices' not in _lin or 'available()' in _lin or '_locales' in _lin:
            continue
        if not all(cod in _lin for cod in _disponibles):
            _cerrados.append(f'{_fich}: {_lin.strip()[:90]}')
assert not _cerrados, f'--lang con lista fija (F06): {_cerrados}'
print(f'6. todos los --lang del motor aceptan los packs presentes {_disponibles} ✓')

print('VALIDATE OK ✓ (W3C Nu con doble de red, privacidad por idioma, F06 estático)')
