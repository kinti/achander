#!/usr/bin/env python3
"""M-01 de la auditoría 24-dic: el server no descarta rgaa en crawls y
el error de esquema es limpio.

`standard=rgaa` con `pages>1` se tiraba en silencio (el enriquecimiento
del server solo conocía en301549; la CLI sí lo hacía bien). Y una URL
file:// con pages>1 producía un error de parser confuso en vez del
mensaje de esquema.
"""
import json
import os
import sys
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from a11y_toolkit import server  # noqa: E402

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


PAGES = {
    '/': ('<!doctype html><html lang="en"><head><title>Home</title></head>'
          '<body><main><h1>Home</h1><a href="/about">About</a></main></body></html>'),
    '/about': ('<!doctype html><html lang="en"><head><title>About</title></head>'
               '<body><main><h1>About</h1><img src="x.png"></main></body></html>'),
}


class _Site(BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path)
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        data = body.encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):  # silencio
        pass


httpd = HTTPServer(('127.0.0.1', 0), _Site)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
try:
    # 1. crawl con rgaa: el estándar VIAJA y los hallazgos llevan su rgaa
    res = server.invoke('a11y_audit_url', {'url': f'http://127.0.0.1:{port}/',
                                           'pages': 2, 'standard': 'rgaa',
                                           'lang': 'en'})
    txt = res['content'][0]['text']
    import json as _json
    doc = _json.loads(txt)
    check('crawl rgaa: la respuesta declara el estándar',
          isinstance(doc.get('standard'), dict) or 'rgaa' in str(doc)[:400],
          str(doc.get('standard'))[:160])
    _some_rgaa = any('rgaa' in h for pg in doc.get('reports', [doc]) for h in pg.get('findings', []))
    check('crawl rgaa: algún hallazgo lleva referencia rgaa', _some_rgaa,
          str([h for pg in doc.get('reports', [doc]) for h in pg.get('findings', [])])[:200])

    # 2. control: en301549 en crawl sigue funcionando
    res = server.invoke('a11y_audit_url', {'url': f'http://127.0.0.1:{port}/',
                                           'pages': 2, 'standard': 'en301549',
                                           'lang': 'en'})
    doc = _json.loads(res['content'][0]['text'])
    check('crawl en301549: sigue intacto', isinstance(doc.get('standard'), dict),
          str(doc.get('standard'))[:120])
finally:
    httpd.shutdown()

# 3. esquema no http con pages>1: error limpio de dominio, no de parser
res = server.invoke('a11y_audit_url', {'url': 'file:///tmp/whatever.html',
                                      'pages': 2, 'lang': 'en'})
doc = json.loads(res['content'][0]['text'])
check('file:// con pages>1: mensaje de esquema, no de parser',
      isinstance(doc.get('error'), str) and 'http' in doc['error'].lower()
      and 'unparseable' not in doc['error'].lower(), str(doc)[:200])

print('\nOK test_server_standard' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
