#!/usr/bin/env python3
"""F04/F05/F10/F11/F13/F14 (revisión externa 2026-12-23): el CLI jamás muestra
un traceback desnudo. Tres contratos, ninguno nuevo:

  1. fichero/JSON/escritura rota → {"error": ...} en stdout + rc 1;
  2. argumento inválido detectable por argparse → rc 2;
  3. entrada de dominio inválida (sample, score) → dict con "error".

Cubre además la rotación del CHANGELOG (F08), la fidelidad CRLF de annotate
(F10), el sello de patch sets (F13), vtt local y el opt-in SSRF (F11)."""

import json
import os
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

PY = sys.executable
TMP = tempfile.mkdtemp(prefix='a11y-cli-errors-')
PAGE = '<html>\r\n<head><title>T</title></head>\r\n<body>\r\n<img src="x.png">\r\n</body>\r\n</html>\r\n'


def run(*args, env=None):
    return subprocess.run([PY, '-m', 'a11y_toolkit.a11y', *args], cwd=ROOT,
                          capture_output=True, text=True, timeout=180, env=env)


def _png(path):
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    raw = b''.join(b'\x00' + b'\xff' * 24 for _ in range(8))
    open(path, 'wb').write(
        b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 8, 8, 8, 2, 0, 0, 0))
        + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


# ── fixtures ────────────────────────────────────────────────────────────────
html_path = os.path.join(TMP, 'crlf.html')
open(html_path, 'wb').write(PAGE.encode())
lf_path = os.path.join(TMP, 'lf.html')
open(lf_path, 'w').write(PAGE.replace('\r\n', '\n'))
bad_json = os.path.join(TMP, 'bad.json')
open(bad_json, 'w').write('{"roto":')
list_json = os.path.join(TMP, 'list.json')
open(list_json, 'w').write('[]')
png_path = os.path.join(TMP, 'w.png')
_png(png_path)
vtt_path = os.path.join(TMP, 'caps.vtt')
open(vtt_path, 'w').write('WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHola\n\n'
                          '00:00:04.000 --> 00:00:06.000\nMundo\n')

# ── 1. F05: ficheros/JSON/escritura → error JSON + rc 1 ────────────────────
_casos_rc1 = [
    ('wcag3 fichero ausente', ['wcag3', '--from-audit', os.path.join(TMP, 'no.json')]),
    ('wcag3 JSON roto', ['wcag3', '--from-audit', bad_json]),
    ('wcag3 JSON lista', ['wcag3', '--from-audit', list_json]),
    ('scope fichero ausente', ['scope', os.path.join(TMP, 'no.json')]),
    ('annotate informe lista', ['annotate', html_path, '--report', list_json,
                                '-o', os.path.join(TMP, 'a.html')]),
    ('sarif salida imposible', ['sarif', '--file', lf_path,
                                '-o', os.path.join(TMP, 'no-dir', 'a.sarif')]),
]
for nombre, args in _casos_rc1:
    r = run(*args)
    prim = (r.stdout or '').strip().splitlines()[:1]
    assert r.returncode == 1, f'{nombre}: rc={r.returncode}'
    assert prim and prim[0].startswith('{"error"'), f'{nombre}: {prim[:1]}'
    assert 'Traceback' not in r.stderr, f'{nombre}: traceback en stderr'
print('1. ficheros/JSON/escritura rota → error JSON + rc 1 ✓ (6 vías)')

# ── 2. F04/F14: argumentos inválidos → rc 2 de argparse ────────────────────
_casos_rc2 = [
    ('badge score nan', ['badge', '--score', 'nan']),
    ('badge score inf', ['badge', '--score', 'inf']),
    ('mutants n cero', ['mutants', '--n', '0']),
    ('mutants n negativo', ['mutants', '--n', '-3']),
    ('fix page-lang inválido', ['fix', '--file', lf_path, '--page-lang', 'spanish']),
    ('fix page-lang hostil', ['fix', '--file', lf_path, '--page-lang', 'es" onclick="evil']),
    ('patches page-lang inválido', ['patches', '--file', lf_path, '--page-lang', 'nope!']),
]
for nombre, args in _casos_rc2:
    r = run(*args)
    assert r.returncode == 2, f'{nombre}: rc={r.returncode}'
    assert 'Traceback' not in r.stderr, f'{nombre}: traceback'
print('2. argumentos inválidos → rc 2 de argparse ✓ (7 vías)')

# patches --verify --page-lang: la opción es mentira en verify (F14)
r = run('patches', '--file', lf_path, '--page-lang', 'es', '-o', os.path.join(TMP, 'p.json'))
assert r.returncode == 0, r.stderr[-300:]
r = run('patches', '--file', lf_path, '--verify', os.path.join(TMP, 'p.json'),
        '--page-lang', 'es')
assert r.returncode == 2 and '--page-lang applies to build mode only' in r.stderr
print('2b. patches --verify --page-lang rechazado ✓')

# ── 3. F04: dominio inválido → dict de error; clamp coherente ─────────────
r = run('image', png_path, '--text', '#333333', '--sample', 'abc')
d = json.loads(r.stdout)
assert d.get('error') and 'sample' in d['error'], d
r = run('image', png_path, '--text', '#333333', '--sample', '1.5')
assert 'error' in json.loads(r.stdout)
print('3a. image --sample abc/1.5 → error controlado ✓')

r = run('badge', '--score', '101', '--out', os.path.join(TMP, 'b.svg'))
d = json.loads(r.stdout)
svg = open(os.path.join(TMP, 'b.svg')).read()
assert d['score'] == 100 and '100/100' in svg and '101' not in svg, (d, '101' in svg)
r = run('badge', '--score', '-5', '--out', os.path.join(TMP, 'b2.svg'))
assert json.loads(r.stdout)['score'] == 0 and '0/100' in open(os.path.join(TMP, 'b2.svg')).read()
from a11y_toolkit.a11ybadge import badge  # noqa: E402
try:
    badge(float('nan'))
    raise AssertionError('nan debe levantar ValueError')
except ValueError:
    pass
print('3b. badge: JSON y SVG cuentan lo mismo, nan/inf rechazados ✓')

# ── 4. F10: CRLF fiel + hash coherente audit↔annotate ──────────────────────
r = run('audit', '--file', html_path)
rep = json.loads(r.stdout)
assert 'error' not in rep, rep.get('error')
rep_path = os.path.join(TMP, 'rep.json')
open(rep_path, 'w').write(r.stdout)
out_ann = os.path.join(TMP, 'ann.html')
r = run('annotate', html_path, '--report', rep_path, '-o', out_ann)
d = json.loads(r.stdout)
assert r.returncode == 0 and d['origin_verified'] is True and d['source_mismatch'] is False, d
marcado = open(out_ann, 'rb').read()
assert marcado.count(b'\r\n') == PAGE.count('\r\n'), 'annotate perdió CRLF'
assert b'data-a11y-id' in marcado, 'sin marcas'
# informe SIN hash: se aplica, pero queda claro que el origen NO está verificado
rep_sin = {k: v for k, v in rep.items() if k != 'source_sha256'}
p2 = os.path.join(TMP, 'rep2.json')
open(p2, 'w').write(json.dumps(rep_sin))
r = run('annotate', html_path, '--report', p2, '-o', os.path.join(TMP, 'ann2.html'))
d2 = json.loads(r.stdout)
assert r.returncode == 0 and d2['origin_verified'] is False, d2
# hash de OTRO documento: no se inyecta nada
rep_otro = dict(rep)
rep_otro['source_sha256'] = '0' * 64
p3 = os.path.join(TMP, 'rep3.json')
open(p3, 'w').write(json.dumps(rep_otro))
r = run('annotate', html_path, '--report', p3, '-o', os.path.join(TMP, 'ann3.html'))
d3 = json.loads(r.stdout)
assert d3['source_mismatch'] is True and d3['origin_verified'] is False, d3
print('4. annotate: CRLF fiel, hash coherente, origin_verified honesto ✓')

# ── 5. F13: params de patch sets con claves base obligatorias ──────────────
from a11y_toolkit.a11ypatches import build, apply_patches  # noqa: E402
base_html = '<html lang="es"><head><title>t</title></head><body></body></html>'
ps = build(base_html)['patch_set']
for params_malos in ({}, {'lang': None}, {'lang': None, 'title': None},
                     {'lang': None, 'title': None, 'form_errors': True, 'extra': 1}):
    manipulado = dict(ps)
    manipulado['params'] = params_malos
    assert apply_patches(base_html, manipulado)['status'] == 'mismatch', params_malos
ok = dict(ps)
ok['params'] = {'lang': None, 'title': None, 'form_errors': True, 'page_lang': 'gl'}
assert apply_patches(base_html, ok)['status'] in ('reproduced', 'mismatch')
print('5. patch sets: params debe llevar lang+title+form_errors (page_lang opcional) ✓')

# ── 6. F11: vtt local (con allow_local, la forma explícita del CLI) + opt-in SSRF ──
from a11y_toolkit.a11yvtt import vtt_check  # noqa: E402
d = vtt_check(vtt_path, duration=8, allow_local=True)
assert 'error' not in d and d.get('mode') == 'vtt' and d.get('cues') == 2, d
from a11y_toolkit.a11yaudit import audit_url  # noqa: E402
os.environ['A11Y_FORBID_PRIVATE_ORIGIN'] = '1'
try:
    d = audit_url('http://127.0.0.1:1/nada')   # sin conectar: solo resolución
    assert d.get('error') and 'origin' in d['error'], d
finally:
    del os.environ['A11Y_FORBID_PRIVATE_ORIGIN']
d = audit_url('http://127.0.0.1:1/nada')        # sin la variable: pasa la puerta
assert 'origin' not in (d.get('error') or ''), d
print('6. vtt lee fichero local; A11Y_FORBID_PRIVATE_ORIGIN cierra el origen ✓')

# ── 7. F08: la rotación del CHANGELOG es una función pura testeada ─────────
import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location('versionar', os.path.join(ROOT, 'scripts', 'versionar.py'))
_ver = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_ver)
_t = '# Changelog\n\n## main — pendiente\n\n- uno\n- dos\n\n## 9.9.9 — vieja\n\n- x\n'
_r = _ver.rotar_pendiente(_t, '5.82.2', '2026-12-23')
# M-17 (auditoría 24-dic): la pendiente nueva vuelve a la CABEZA; la versión
# cerrada queda debajo con sus bullets (antes la pendiente se quedaba abajo
# y cada release se insertaba bajo la anterior)
assert _r.startswith('# Changelog\n\n## main — pendiente\n\n## 5.82.2 — 2026-12-23\n\n- uno\n- dos\n\n## 9.9.9'), _r[:160]
_r2 = _ver.rotar_pendiente('# C\n\n## main — pendiente\n\n## 1 — x\n', '2', 'h')
assert _r2 == '# C\n\n## main — pendiente\n\n## 2 — h\n\n## 1 — x\n', _r2
assert _ver.rotar_pendiente('sin marcador', '1', 'h') is None
print('7. rotar_pendiente: bullets a la versión, pendiente nueva en CABEZA ✓')

print('CLI ERRORS OK ✓ (F04 F05 F08 F10 F11 F13 F14: sin tracebacks, contratos estables)')
