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

print('\n== P1-1/P2-1 (auditoría 24-dic segunda): validate y la política única ==')

# El "validador" falso: cuenta hits en loopback. La frontera que _fetch ya
# tenía debe cubrir también a11yvalidate: esquema, origen con el flag y
# saltos de redirección (el OPENER con _CheckedRedirect SIEMPRE).
HITS_V = {'n': 0}


class _Validador(BaseHTTPRequestHandler):
    def do_GET(self):
        HITS_V['n'] += 1
        body = b'{"messages": []}'
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.do_GET()

    def log_message(self, *a):  # silencio
        pass


# el señuelo de destino privado para el salto: OTRO puerto = netloc distinto
HITS_R = {'n': 0}


class _Secreto(BaseHTTPRequestHandler):
    def do_GET(self):
        HITS_R['n'] += 1
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"messages": []}')

    def log_message(self, *a):  # silencio
        pass


class _Redirector(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(302)
        self.send_header('Location', f'http://127.0.0.1:{PUERTO_SECRETO}/priv')
        self.end_headers()

    def log_message(self, *a):  # silencio
        pass


httpd_v = HTTPServer(('127.0.0.1', 0), _Validador)
PUERTO_V = httpd_v.server_address[1]
httpd_s = HTTPServer(('127.0.0.1', 0), _Secreto)
PUERTO_SECRETO = httpd_s.server_address[1]
httpd_r = HTTPServer(('127.0.0.1', 0), _Redirector)
PUERTO_R = httpd_r.server_address[1]
for _h in (httpd_v, httpd_s, httpd_r):
    threading.Thread(target=_h.serve_forever, daemon=True).start()

from a11y_toolkit import a11yvalidate  # noqa: E402
from a11y_toolkit.a11yaudit import _fetch, _forbid_private  # noqa: E402

try:
    # sin flag: el flujo local documentado (self-hosted en loopback) SIGUE
    HITS_V['n'] = 0
    res = a11yvalidate.validate_html('<p>hola</p>', base_url=f'http://127.0.0.1:{PUERTO_V}')
    check('validate sin flag: el vnu local de dev responde', HITS_V['n'] == 1 and res.get('score') == 100,
          f"hits={HITS_V['n']} res={str(res)[:120]}")

    # flag activo: ni directo ni por redirección se llega al loopback
    os.environ['A11Y_FORBID_PRIVATE_ORIGIN'] = '1'
    try:
        HITS_V['n'] = 0
        res = a11yvalidate.validate_html('<p>hola</p>', lang='pt-BR',
                                         base_url=f'http://127.0.0.1:{PUERTO_V}')
        check('validate con flag=1: CERO hits al loopback',
              HITS_V['n'] == 0 and res.get('error'),
              f"hits={HITS_V['n']} res={str(res)[:160]}")
        # el salto a otro netloc privado se corta SIEMPRE (sin flag también)
        os.environ['A11Y_FORBID_PRIVATE_ORIGIN'] = '0'
        HITS_R['n'] = 0
        res = a11yvalidate.validate_url(f'http://127.0.0.1:{PUERTO_V}/page',
                                        base_url=f'http://127.0.0.1:{PUERTO_R}')
        check('validate: redirección a netloc privado cortada (flag=0 también)',
              HITS_R['n'] == 0 and res.get('error'),
              f"hits_secreto={HITS_R['n']} res={str(res)[:160]}")
    finally:
        del os.environ['A11Y_FORBID_PRIVATE_ORIGIN']

    # esquema: file:// como endpoint no es URLError críptico, es dominio
    res = a11yvalidate.validate_html('<p>x</p>', base_url='file:///tmp')
    check('validate: base_url file:// rechazado con error de dominio',
          bool(res.get('error')) and 'scheme' in str(res.get('error')),
          str(res)[:160])

    # matriz del interruptor: una sola semántica (no vacío salvo '0')
    casos = {None: False, '': False, '0': False, '1': True, 'true': True,
             'TRUE': True, 'yes': True, 'on': True, 'false': True, 'x': True}
    mal = []
    for valor, esperado in casos.items():
        if valor is None:
            os.environ.pop('A11Y_FORBID_PRIVATE_ORIGIN', None)
        else:
            os.environ['A11Y_FORBID_PRIVATE_ORIGIN'] = valor
        if _forbid_private() is not esperado:
            mal.append(f'{valor!r}->{_forbid_private()} (esperado {esperado})')
    os.environ.pop('A11Y_FORBID_PRIVATE_ORIGIN', None)
    check('matriz del flag: no vacío salvo 0 activa; vacío/0/None desactiva',
          not mal, '; '.join(mal))

    # _fetch respeta la desactivación explícita con '0' (antes truthy ciego)
    HITS_V['n'] = 0
    os.environ['A11Y_FORBID_PRIVATE_ORIGIN'] = '0'
    try:
        _fetch(f'http://127.0.0.1:{PUERTO_V}/x', timeout=10, accept_ct=('application/json',))
        check('_fetch con flag=0: desactivado de verdad (llega al local)', HITS_V['n'] == 1,
              f"hits={HITS_V['n']}")
    except Exception as exc:  # noqa: BLE001 — el fallo también rompe el check
        check('_fetch con flag=0: desactivado de verdad (llega al local)', False, repr(exc))
    finally:
        del os.environ['A11Y_FORBID_PRIVATE_ORIGIN']

    # verify_record_live: el salto a netloc privado se corta SIEMPRE
    # (antes: urlopen directo seguía el 302 y traía el secreto)
    rec_salto = oracle(audit_html(PAGINA.format(url=url_img), lang='en'),
                      [{'question_id': q['question_id'], 'answer': 'no',
                        'observation': 'nada'} for q in audit_html(
                          PAGINA.format(url=url_img), lang='en').get('questions', [])],
                      lang='en',
                      resource_digests={f'http://127.0.0.1:{PUERTO_R}/hop':
                                        hashlib.sha256(BYTES_A).hexdigest()})
    HITS_R['n'] = 0
    vivo_salto = verify_record_live(rec_salto)
    check('verify_record_live: el salto privado NO se sigue (secreto intacto)',
          HITS_R['n'] == 0 and f'http://127.0.0.1:{PUERTO_R}/hop' in [
              str(u) for u in vivo_salto.get('unreachable', [])],
          f"hits={HITS_R['n']} unreach={str(vivo_salto.get('unreachable'))[:200]}")

    # P1-2 se prueba tras apagar estos servidores: sigue abajo
finally:
    for _h in (httpd_v, httpd_s, httpd_r):
        _h.shutdown()

print('\n== P1-2: vtt local solo con allow_local y nunca con el flag ==')
from a11y_toolkit import a11yvtt  # noqa: E402
from a11y_toolkit import server as _srv  # noqa: E402
_vtt_path = os.path.join(ROOT, 'tests', 'fixtures_secret_probe.vtt')
with open(_vtt_path, 'w', encoding='utf-8') as f:
    f.write('WEBVTT\n\n00:00:00.000 --> 00:00:05.000\nSECRET_TOKEN_ABC123\n')
try:
    r = a11yvtt.vtt_check(_vtt_path, lang='en')
    check('vtt sin allow_local: la ruta local se rechaza por contrato',
          bool(r.get('error')) and 'http' in str(r.get('error')).lower(),
          str(r)[:160])
    r = a11yvtt.vtt_check(_vtt_path, allow_local=True, lang='en')
    check('vtt con allow_local (CLI): el fichero propio se lee como siempre',
          not r.get('error') and isinstance(r.get('findings'), list),
          str(r)[:160])
    os.environ['A11Y_FORBID_PRIVATE_ORIGIN'] = '1'
    try:
        r = a11yvtt.vtt_check(_vtt_path, allow_local=True, lang='en')
        check('vtt con flag=1: ni con allow_local se lee el disco',
              bool(r.get('error')), str(r)[:160])
    finally:
        del os.environ['A11Y_FORBID_PRIVATE_ORIGIN']
    # y por MCP el contrato es URL: la tool no lee disco ni con suerte
    _res = _srv.invoke('a11y_vtt_check', {'url': _vtt_path})
    _txt = _res['content'][0]['text']
    check('a11y_vtt_check por MCP: la ruta local da error de dominio',
          '"error"' in _txt and 'SECRET_TOKEN' not in _txt, _txt[:160])
finally:
    os.unlink(_vtt_path)

print('\nOK test_origin_guards' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
