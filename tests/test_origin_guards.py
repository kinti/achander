#!/usr/bin/env python3
"""M-15 de la auditoría 24-dic: dos huecos de red cerrados sin romper el
flujo legítimo.

1. Un redirect a CGNAT (100.64.0.0/10, RFC 6598) pasa hoy el filtro de
   redes privadas (is_private False, is_reserved False): fail-closed
   con `not is_global`.
2. `verify_record_live` aceptaba `file://` y le devolvía al llamante el
   hash de un fichero LOCAL (oráculo de discos ajenos). Ahora: solo
   http/https, tope de 20 MB por recurso, y el interruptor de operador
   A11Y_FORBID_PRIVATE_ORIGIN respeta el flujo local documentado.
"""
import hashlib
import os
import sys
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from a11y_toolkit.a11yaudit import _redirect_to_private, audit_html  # noqa: E402
from a11y_toolkit.a11yoracle import oracle, verify_record_live  # noqa: E402

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


# 1. CGNAT: fail-closed
check('redirect a 100.64.0.1 (CGNAT) bloqueado', _redirect_to_private('http://100.64.0.1/x') is True,
      str(_redirect_to_private('http://100.64.0.1/x')))
check('IP pública no se bloquea', _redirect_to_private('http://93.184.216.34/') is False)
check('loopback sigue bloqueado', _redirect_to_private('http://127.0.0.1/x') is True)

# 2. verify_record_live: file:// fuera, flujo local http intacto
BYTES_A = b'\x89PNG\r\n\x1a\n' + b'fuegos-artificiales' * 6
SERVIDOR = {'bytes': BYTES_A}


class _Imagen(BaseHTTPRequestHandler):
    def do_GET(self):
        data = SERVIDOR['bytes']
        self.send_response(200)
        self.send_header('Content-Type', 'image/png')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):  # silencio
        pass


PAGINA = ('<!doctype html><html lang="en"><head><title>Sales report 2026</title></head>'
          '<body><main><h1>Quarterly results</h1>'
          '<img src="{url}" alt="Bar chart of quarterly revenue">'
          '<p>Call 555-0100.</p></main></body></html>')

httpd = HTTPServer(('127.0.0.1', 0), _Imagen)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
try:
    url_img = f'http://127.0.0.1:{port}/img.png'
    local_secret = os.path.join(ROOT, 'tests', 'test_origin_guards.py')
    # sello un hash FALSO para el fichero local: si verify_record_live lo
    # llegara a leer, devolvería el hash REAL en drift (la fuga). Con el
    # guarda, jamás se toca.
    sealed_secret = '0' * 64
    r = audit_html(PAGINA.format(url=url_img), lang='en')
    respuestas = [{'question_id': q['question_id'], 'answer': 'no',
                   'observation': 'nothing to declare'} for q in r.get('questions', [])]
    rec = oracle(r, respuestas, lang='en',
                 resource_digests={'file://' + local_secret: sealed_secret,
                                   url_img: hashlib.sha256(BYTES_A).hexdigest()})
    vivo = verify_record_live(rec)
    check('file:// rechazado: no hay deriva de ficheros locales',
          not any(str(d.get('url', '')).startswith('file://') for d in vivo.get('drift', [])),
          str(vivo.get('drift'))[:200])
    check('file:// declarado inalcanzable',
          any(str(u).startswith('file://') for u in vivo.get('unreachable', [])),
          str(vivo.get('unreachable'))[:200])
    check('el hash del fichero local NO viaja en la respuesta',
          sealed_secret not in str(vivo), 'fuga del sha256 local')
    check('flujo local http intacto: sin deriva con bytes sellados',
          vivo.get('drift') == [], str(vivo.get('drift'))[:200])

    # deriva real sigue detectándose por defecto (los guardas no cierran de más)
    SERVIDOR['bytes'] = b'\x89PNG\r\n\x1a\n' + b'un-perro-distinto' * 6
    vivo2 = verify_record_live(rec)
    check('la deriva real sigue declarándose',
          len(vivo2.get('drift', [])) == 1 and vivo2['drift'][0]['url'] == url_img,
          str(vivo2.get('drift'))[:200])

    # operador que cierra el origen: A11Y_FORBID_PRIVATE_ORIGIN=1
    os.environ['A11Y_FORBID_PRIVATE_ORIGIN'] = '1'
    try:
        vivo3 = verify_record_live(rec)
        check('con A11Y_FORBID_PRIVATE_ORIGIN=1 el loopback queda inalcanzable',
              url_img in [str(u) for u in vivo3.get('unreachable', [])],
              str(vivo3.get('unreachable'))[:200])
    finally:
        del os.environ['A11Y_FORBID_PRIVATE_ORIGIN']
finally:
    httpd.shutdown()

print('\nOK test_origin_guards' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
