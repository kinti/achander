#!/usr/bin/env python3
"""Tests del núcleo de contraste con valores canónicos WCAG."""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from a11y_toolkit.contrast import pair, parse_color, ratio, suggest  # noqa: E402


def cerca(a, b, tol=0.01):
    assert abs(a - b) <= tol, f'{a} != {b}'


# 1. Casos canónicos de la especificación
cerca(ratio(parse_color('#ffffff'), parse_color('#000000')), 21.0)
cerca(ratio(parse_color('#000000'), parse_color('#ffffff')), 21.0)  # simetría
cerca(ratio(parse_color('#767676'), parse_color('#ffffff')), 4.54, 0.02)  # frontera AA
r = pair('#999999', '#ffffff')
cerca(r['ratio'], 2.85, 0.02)
assert r['verdicts'][0]['passes'] is False  # text normal AA falla
assert r['verdicts'][4]['passes'] is False  # 1.4.11 (3:1) también falla
r2 = pair('#1f2328', '#fbfaf7')
cerca(r2['ratio'], 15.13, 0.02)

# 2. Formatos de entry
assert parse_color('rgb(255, 0, 0)') == {'r': 255, 'g': 0, 'b': 0}
assert parse_color('#f00') == {'r': 255, 'g': 0, 'b': 0}
assert parse_color('naranja') is None

# 3. Sugerencia: desde #999999 sobre white debe alcanzar AA
s = suggest(parse_color('#999999'), parse_color('#ffffff'), 4.5)
assert s and s['ratio'] >= 4.5, s
cerca(ratio(parse_color(s['color']), parse_color('#ffffff')), s['ratio'], 0.02)

# 4. Modo imagen con PPM sintético (gradiente white→negro)
with tempfile.NamedTemporaryFile(suffix='.ppm', delete=False) as f:
    w = h = 100
    f.write(b'P6\n%d %d\n255\n' % (w, h))
    for j in range(h):
        v = int(255 * j / h)
        f.write(bytes([v, v, v]) * w)
    path = f.name
from a11y_toolkit.contrast import image_contrast  # noqa: E402
res = image_contrast(path, '#ffffff', sample=2)
os.unlink(path)
cerca(res['worst_ratio'], 1.05, 0.02)          # contra la row más clara (v=252)
assert res['median_ratio'] >= 3             # mitad de la rampa already es oscura
assert res['area_passes_aa_normal_text_4_5'] > 40
# región inválida → error amigable, no traceback
assert 'error' in image_contrast('/dev/null', '#fff', region='a,b,c')

# 5. CLI end-to-end
out = subprocess.run(
    [sys.executable, '-m', 'a11y_toolkit.contrast',
     'pair', '#767676', '#ffffff'],
    capture_output=True, text=True)
d = json.loads(out.stdout)
cerca(d['ratio'], 4.54, 0.02)

print('TODOS LOS TESTS DE CONTRASTE PASAN ✓')

# 6. Multilenguaje
r_en = pair('#999999', '#ffffff', lang='en')
assert r_en['verdicts'][0]['criterion'].startswith('1.4.3 Contrast'), r_en['verdicts'][0]
assert r_en['aa_suggestion']['action'] == 'darkening'
r_es = pair('#999999', '#ffffff', lang='es')
assert r_es['verdicts'][0]['criterion'].startswith('1.4.3 Contraste')
print('MULTILINGUE PAR OK ✓')

# 7. Grid de zona hostil (región ≥99×99)
import tempfile as _tf
with _tf.NamedTemporaryFile(suffix='.ppm', delete=False) as _f:
    _w, _h = 300, 150
    _f.write(b'P6\n%d %d\n255\n' % (_w, _h))
    for _j in range(_h):
        for _i in range(_w):
            _v = int(255 * _i / _w)
            _f.write(bytes([_v, _v, _v]))
    _ruta = _f.name
_g = image_contrast(_ruta, '#ffffff', sample=3)
os.unlink(_ruta)
assert _g['worst_zone']['cell'] == 'top-right', _g['worst_zone']
assert _g['worst_zone']['pct_passes_aa'] < 10
print('GRID ZONA HOSTIL OK ✓')

# 8. Matiz con unidades CSS reales (turn/rad/grad/deg) + colores malformados
# → None limpio, nunca traceback (antes: rstrip('deg') cascaba con 0.5turn)
r_turn = pair('hsl(0.5turn,100%,50%)', '#ffffff')
assert 'error' not in r_turn and r_turn['text'] == '#00ffff', r_turn  # 0.5turn=180°=cyan
cerca(r_turn['ratio'], 1.25, 0.02)                                     # cyan vs blanco
assert parse_color('hsl(90deg,50%,50%)') is not None
assert parse_color('hsl(1rad,10%,10%)') is not None
assert parse_color('hsl(200grad,10%,10%)') is not None
assert parse_color('hsl(0.5turn,10%,10%)') is not None
assert parse_color('hsl(banana,10%,10%)') is None
assert parse_color('hsl(10,10%,apple%)') is None
assert parse_color('rgb(x,y,z)') is None
assert parse_color('rgb(1,2)') is None
# CLI: color inválido → JSON de error, exit 1 (falso verde fuera: A-06 de la
# auditoría 24-dic; antes pineaba rc 0 y protegía el bug), SIN traceback
out = subprocess.run(
    [sys.executable, '-m', 'a11y_toolkit.contrast',
     'pair', 'hsl(banana,10%,10%)', '#ffffff'],
    capture_output=True, text=True)
d = json.loads(out.stdout)
assert 'error' in d and out.returncode == 1 and not out.stderr, (d, out.returncode, out.stderr)
print('8. unidades de matiz + colores malformados → None/JSON, no crash ✓')

# 9. (revisión externa, 3ª pasada) El UMBRAL juzga el valor EXACTO; el
# redondeo es presentación. #557e7d sobre blanco = 4,499934646:1 — WCAG lo
# reprueba y un «4,50» en pantalla no lo convierte en conforme. Cuando el
# redondeo maquilla el veredicto, ratio_exact viaja aparte para el lector.
res = pair('#557e7d', '#ffffff', with_suggestion=False)
assert res['ratio'] == 4.5, res['ratio']                      # presentación
_aa = [v for v in res['verdicts'] if v['threshold'] == 4.5 and v['level'] == 'AA'][0]
assert _aa['passes'] is False, _aa                             # el estándar manda
assert res['ratio_exact'] == 4.499935, res['ratio_exact']      # el porqué visible
assert 'aa_suggestion' in pair('#557e7d', '#ffffff')          # reprueba → sugiere
_ok = pair('#000000', '#ffffff')
assert _ok['verdicts'][0]['passes'] is True and 'ratio_exact' not in _ok
print('9. umbral EXACTO: 4,4999 reprueba AA (display 4,50 + ratio_exact); conforme pasa ✓')

# ── revisión externa ronda 2: alfa con barra en hsl() (CSS moderno) ──────────
import sys as _sys2, os as _os2
_sys2.path.insert(0, _os2.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from a11y_toolkit.contrast import parse_color as _pc2
c = _pc2('hsl(0 0% 0% / 0.5)')
assert c and c.get('a') == 0.5, f'hsl con barra pierde alfa: {c}'
c2 = _pc2('hsl(120 50% 40% / 25%)')
assert c2 and c2.get('a') == 0.25, f'hsl con barra % pierde alfa: {c2}'
print('hsl(… / alfa) conserva el canal ✓')

# Clipping must preserve the original right and bottom edges.
from unittest.mock import patch
from a11y_toolkit.contrast import image_contrast

with patch('a11y_toolkit.contrast.load_image',
           return_value=(2, 2, bytes(3) + b'\xff' * 9)) as loader:
    for roi in ('-1,0,2,1', '0,-1,1,2', '-1,-1,2,2'):
        result = image_contrast('grid.png', '#fff', roi, sample=1)
        assert result['region']['sampled_pixels'] == 1, (roi, result['region'], result['worst_ratio'])
        assert result['worst_ratio'] == 21
    for roi in ('-2,0,1,1', '0,-1,1,1', '2,0,1,1', '0,2,1,1'):
        assert 'error' in image_contrast('grid.png', '#fff', roi)
    loader.reset_mock()
    assert 'error' in image_contrast('grid.png', '#fff', sample=0)
    loader.assert_not_called()

from a11y_toolkit.a11ydom import _sample_clips
from a11y_toolkit.contrast import decode_png, load_image, sample_rgb, reported_ratio

for limit in (3, 4.5, 7):
    assert reported_ratio(limit - .000001) < limit <= reported_ratio(limit)
for ink, limit in (('#0099ff', 3), ('#557e7d', 4.5)):
    color = _pc2(ink)
    white = (3, 3, bytes([255]) * 27)
    before = (3, 3, bytes.fromhex(ink[1:]) * 9)
    glyphs = _sample_clips(before, white, color)
    assert glyphs['method'] == 'glyph-diff'
    for m in (glyphs, sample_rgb(*white, color, sample=1)):
        assert limit - .005 < m['worst_ratio'] < limit

try:
    from PIL import Image
except ImportError:
    print('Skipping Pillow comparison')
else:
    from pathlib import Path
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as folder:
        path = Path(folder) / 'alpha.png'
        for mode, key in [('L', 0), ('RGB', (0, 0, 0)), ('P', 0), ('RGBA', None)]:
            im = Image.new(mode, (1, 1))
            if mode == 'P':
                im.putpalette(bytes(768))
            im.save(path, transparency=key)
            assert load_image(str(path)) == decode_png(path.read_bytes()) == (1, 1, bytes([255])*3)
        im = Image.new('RGBA', (256, 1))
        im.putdata([(1, 77, 201, a) for a in range(256)])
        im.save(path)
        assert load_image(str(path)) == decode_png(path.read_bytes())
    print('PNG transparency and threshold checks OK')
