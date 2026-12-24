#!/usr/bin/env python3
"""M-14 de la auditoría 24-dic: SARIF emite URIs válidas.

Una ruta local con espacios no puede viajar cruda en artifactLocation.uri
(RFC 3986). Rutas absolutas → file:// con percent-encoding; nombres
sintéticos ('(html)') y URLs http(s) → tal cual.
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from a11y_toolkit.a11ysarif import from_report, _artifact_uri  # noqa: E402

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


# unidad pura (resolve() sigue symlinks: /tmp → /private/tmp en macOS)
_uri = _artifact_uri('/tmp/page with space.html')
check('ruta absoluta con espacios → file:// percent-encodificado',
      _uri.startswith('file://') and '%20' in _uri and ' ' not in _uri, _uri)
# P3-3 (auditoría 24-dic segunda): las http(s) TAMBIÉN se normalizan; antes
# este check pineaba el bug («ya vienen codificadas» era una suposición)
check('url http con espacio → codificada, esquema y query intactos',
      _artifact_uri('https://x.example/a b?x=1 2') == 'https://x.example/a%20b?x=1 2')
check('url http ya codificada → sin doble codificación',
      _artifact_uri('https://x.example/a%20b') == 'https://x.example/a%20b')
check('(html) sin cambios', _artifact_uri('(html)') == '(html)')
check('ruta relativa con espacios → %20',
      _artifact_uri('page con espacio.html') == 'page%20con%20espacio.html')

# integración: un informe con file local con espacios
report = {'url': '(html)', 'mode': 'static', 'findings': [
    {'criterion': '1.1.1 Non-text Content', 'severity': 'high',
     'signal': 'img_no_alt', 'issue': 'x', 'paths': ['html > body > img']}]}
with tempfile.TemporaryDirectory(prefix='sarif uri-') as work:
    path = os.path.join(work, 'page con espacio.html')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('<html lang="en"><body><img src="x.png"></body></html>')
    rep = {'file': path, 'mode': 'static', 'findings': report['findings']}
    sarif = from_report(rep)
    uris = [r['locations'][0]['physicalLocation']['artifactLocation']['uri']
            for r in sarif['runs'][0]['results']]
    check('from_report: ninguna URI con espacio crudo',
          uris and all(' ' not in u for u in uris), str(uris))
    check('from_report: la URI del fichero local es file://',
          uris and uris[0].startswith('file://'), str(uris))

print('\nOK test_sarif_uri' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
