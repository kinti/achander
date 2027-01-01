#!/usr/bin/env python3
"""A11Y Contrast Toolkit — shared core (CLI, skill and MCP). Bilingual es/en.

1. Flat color pair     →  ratios and 1.4.3 / 1.4.6 / 1.4.11 verdicts
2. Text over image     →  pixel-by-pixel sampling of the text area

Zero dependencies: Pillow if present, else `sips` (macOS); PPM always.

Usage:
  contrast.py pair "#ffffff" "#000000" [--lang es]
  contrast.py image photo.jpg --text "#ffffff" [--region 120,40,420,90] [--sample 4] [--lang es]
"""

import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import os
from . import a11yi18n

T = a11yi18n.pair('contrast')  # locales/<lang>.json — community-editable


def _t(lang):
    return T.get(lang, T['es'])

# ---------------------------------------------------------------- colores ---

# Nombres CSS (X11/CSS Color Module Level 4), 148 entradas
_NAMES = '''
aliceblue:f0f8ff antiquewhite:faebd7 aqua:00ffff aquamarine:7fffd4 azure:f0ffff
beige:f5f5dc bisque:ffe4c4 black:000000 blanchedalmond:ffebcd blue:0000ff
blueviolet:8a2be2 brown:a52a2a burlywood:deb887 cadetblue:5f9ea0 chartreuse:7fff00
chocolate:d2691e coral:ff7f50 cornflowerblue:6495ed cornsilk:fff8dc crimson:dc143c
cyan:00ffff darkblue:00008b darkcyan:008b8b darkgoldenrod:b8860b darkgray:a9a9a9
darkgreen:006400 darkgrey:a9a9a9 darkkhaki:bdb76b darkmagenta:8b008b
darkolivegreen:556b2f darkorange:ff8c00 darkorchid:9932cc darkred:8b0000
darksalmon:e9967a darkseagreen:8fbc8f darkslateblue:483d8b darkslategray:2f4f4f
darkslategrey:2f4f4f darkturquoise:00ced1 darkviolet:9400d3 deeppink:ff1493
deepskyblue:00bfff dimgray:696969 dimgrey:696969 dodgerblue:1e90ff firebrick:b22222
floralwhite:fffaf0 forestgreen:228b22 fuchsia:ff00ff gainsboro:dcdcdc ghostwhite:f8f8ff
gold:ffd700 goldenrod:daa520 gray:808080 green:008000 greenyellow:adff2f grey:808080
honeydew:f0fff0 hotpink:ff69b4 indianred:cd5c5c indigo:4b0082 ivory:fffff0
khaki:f0e68c lavender:e6e6fa lavenderblush:fff0f5 lawngreen:7cfc00
lemonchiffon:fffacd lightblue:add8e6 lightcoral:f08080 lightcyan:e0ffff
lightgoldenrodyellow:fafad2 lightgray:d3d3d3 lightgreen:90ee90 lightgrey:d3d3d3
lightpink:ffb6c1 lightsalmon:ffa07a lightseagreen:20b2aa lightskyblue:87cefa
lightslategray:778899 lightslategrey:778899 lightsteelblue:b0c4de lightyellow:ffffe0
lime:00ff00 limegreen:32cd32 linen:faf0e6 magenta:ff00ff maroon:800000
mediumaquamarine:66cdaa mediumblue:0000cd mediumorchid:ba55d3 mediumpurple:9370db
mediumseagreen:3cb371 mediumslateblue:7b68ee mediumspringgreen:00fa9a
mediumturquoise:48d1cc mediumvioletred:c71585 midnightblue:191970 mintcream:f5fffa
mistyrose:ffe4e1 moccasin:ffe4b5 navajowhite:ffdead navy:000080 oldlace:fdf5e6
olive:808000 olivedrab:6b8e23 orange:ffa500 orangered:ff4500 orchid:da70d6
palegoldenrod:eee8aa palegreen:98fb98 paleturquoise:afeeee palevioletred:db7093
papayawhip:ffefd5 peachpuff:ffdab9 peru:cd853f pink:ffc0cb plum:dda0dd
powderblue:b0e0e6 purple:800080 rebeccapurple:663399 red:ff0000 rosybrown:bc8f8f
royalblue:4169e1 saddlebrown:8b4513 salmon:fa8072 sandybrown:f4a460 seagreen:2e8b57
seashell:fff5ee sienna:a0522d silver:c0c0c0 skyblue:87ceeb slateblue:6a5acd
slategray:708090 slategrey:708090 snow:fffafa springgreen:00ff7f steelblue:4682b4
tan:d2b48c teal:008080 thistle:d8bfd8 tomato:ff6347 turquoise:40e0d0 violet:ee82ee
wheat:f5deb3 white:ffffff whitesmoke:f5f5f5 yellow:ffff00 yellowgreen:9acd32
'''
COLOR_NAMES = {n: h for n, h in (par.split(':') for par in _NAMES.split())}


def _hsl_a_rgb(h, s, light):
    """h [0,360), s/l [0,1] → (r,g,b) 0-255."""
    h = (h % 360) / 360.0
    def f(n):
        k = (n + h * 12) % 12
        a = s * min(light, 1 - light)
        return int(255 * (light - a * max(-1, min(k - 3, 9 - k, 1))) + 0.5)
    return f(0), f(8), f(4)


def _hue_deg(x):
    """Ángulo CSS con unidades — deg (por defecto), turn, rad, grad → grados.
    None si no es numérico (antes: rstrip('deg') tragaba '0.5turn' y cascaba)."""
    x = x.strip().lower()
    for suf, factor in (('turn', 360.0), ('grad', 0.9),
                        ('rad', 180.0 / math.pi), ('deg', 1.0)):
        if x.endswith(suf):
            try:
                return _number(x[:-len(suf)]) * factor
            except ValueError:
                return None
    try:
        return _number(x)
    except ValueError:
        return None


_CSS_NUMBER = re.compile(r'[+-]?(?:[0-9]*\.[0-9]+|[0-9]+)(?:e[+-]?[0-9]+)?')


def _number(token):
    if not _CSS_NUMBER.fullmatch(token):
        raise ValueError
    value = float(token)
    if not math.isfinite(value):
        raise ValueError
    return value


def _component(token, scale):
    if token.endswith('%'):
        return _number(token[:-1]) / 100 * scale
    return _number(token)


def _channel(token):
    # Quantize to the nearest byte, including positive half steps.
    return int(max(0, min(255, _component(token, 255))) + 0.5)


def parse_color(s):
    """Parse literal sRGB colors into byte channels and optional unit alpha."""
    if not isinstance(s, str):
        return None
    t = s.strip().lower()
    if t == 'transparent':
        return {'r': 0, 'g': 0, 'b': 0, 'a': 0.0}
    h = COLOR_NAMES.get(t)
    # CSS exige el '#' para hex (CSS.supports('color','facade') es false):
    # palabras como 'facade' o 'fff' NO son colores aquí (M-04, 24-dic)
    if h is None and re.fullmatch(r'#(?:[0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})', t):
        h = t.lstrip('#')
        if len(h) <= 4:
            h = ''.join(ch * 2 for ch in h)
    if h is not None:
        color = dict(zip('rgb', bytes.fromhex(h[:6])))
        if len(h) == 8:
            color['a'] = int(h[6:], 16) / 255
        return color
    match = re.fullmatch(r'(rgba?|hsla?)\(([^()]*)\)', t)
    if not match:
        return None
    kind, body = match.groups()
    alpha = None
    legacy = ',' in body
    if legacy:
        parts = [part.strip() for part in body.split(',')]
        if len(parts) == 4:
            alpha = parts.pop()
    else:
        body, slash, tail = body.partition('/')
        if slash:
            alpha = tail.strip()
        parts = body.split()
    if len(parts) != 3:
        return None
    try:
        if kind.startswith('rgb'):
            if legacy and len({part.endswith('%') for part in parts}) != 1:
                return None
            channels = [_channel(part) for part in parts]
        else:
            if legacy and not all(part.endswith('%') for part in parts[1:]):
                return None
            hue = _hue_deg(parts[0])
            if hue is None or not math.isfinite(hue):
                return None
            sat, light = (max(0, min(1, _number(part.removesuffix('%')) / 100))
                          for part in parts[1:])
            channels = _hsl_a_rgb(hue, sat, light)
        color = dict(zip('rgb', channels))
        if alpha is not None:
            color['a'] = max(0.0, min(1.0, _component(alpha, 1)))
        return color
    except (ValueError, OverflowError):
        return None


WHITE = {'r': 255, 'g': 255, 'b': 255}


def composite(c, bg):
    """Compone c (con alfa) sobre fondo opaco → dict opaco r,g,b."""
    a = c.get('a', 1.0)
    return {'r': round(c['r'] * a + bg['r'] * (1 - a)),
            'g': round(c['g'] * a + bg['g'] * (1 - a)),
            'b': round(c['b'] * a + bg['b'] * (1 - a))}


def hexs(c):
    # defensa: canales fuera de [0,255] (parse malformado) → acotados, hex válido
    return '#%02x%02x%02x' % (max(0, min(255, c['r'])),
                              max(0, min(255, c['g'])),
                              max(0, min(255, c['b'])))


def _lin(v):
    c = v / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(c):
    return 0.2126 * _lin(c['r']) + 0.7152 * _lin(c['g']) + 0.0722 * _lin(c['b'])


def ratio(fg, bg):
    l1, l2 = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def verdicts(r, lang='en'):
    return [
        {'criterion': n, 'level': lvl, 'threshold': u, 'passes': r >= u}
        for n, lvl, u in _t(lang)['criteria']
    ]


def suggest(fg, bg, target=4.5, lang='en'):
    """Color opaco que cumple el objetivo por el camino más corto de DOS rectas.

    Recorre la recta fg→blanco y la recta fg→negro (400 pasos cada una), se
    queda con el primer paso que cumple en cada una y elige la de menor
    distancia real. Es una heurística honesta de dos rectas, NO una búsqueda
    exhaustiva del color más cercano del cubo RGB (F12, revisión 2026-12-23:
    la documentación anterior decía «más cercano» y el algoritmo no lo es)."""
    t9 = _t(lang)
    if bg.get('a', 1) < 1:
        bg = composite(bg, WHITE)
    fg0 = composite(fg, bg) if fg.get('a', 1) < 1 else fg
    if ratio(fg0, bg) >= target:
        return None
    best = None
    for white in (True, False):
        o = (255, 255, 255) if white else (0, 0, 0)
        for step in range(1, 401):
            tt = step / 400
            c = {'r': round(fg0['r'] + (o[0] - fg0['r']) * tt),
                 'g': round(fg0['g'] + (o[1] - fg0['g']) * tt),
                 'b': round(fg0['b'] + (o[2] - fg0['b']) * tt)}
            if ratio(c, bg) >= target:
                d = (c['r'] - fg0['r']) ** 2 + (c['g'] - fg0['g']) ** 2 + (c['b'] - fg0['b']) ** 2
                if best is None or d < best['_d']:
                    best = {'color': hexs(c), 'ratio': round(ratio(c, bg), 2),
                             'action': t9['lightening'] if white else t9['darkening'],
                             'step': tt, '_d': d}
                break
    if best:
        del best['_d']
    return best


def pair(fg_s, bg_s, with_suggestion=True, lang='en'):
    fg, bg = parse_color(fg_s), parse_color(bg_s)
    if not fg or not bg:
        return {'error': _t(lang)['invalid_color']}
    alpha_note = None
    if bg.get('a', 1) < 1:
        bg = composite(bg, WHITE)
        alpha_note = hexs(bg)
    if fg.get('a', 1) < 1:
        fg = composite(fg, bg)
        alpha_note = hexs(fg)
    # el UMBRAL se aplica al valor EXACTO y el redondeo es solo presentación
    # (revisión externa, 3ª pasada: #557e7d sobre blanco da 4,499934646:1 —
    # redondear a 4,50 ANTES del veredicto aprobaba un contraste que el
    # estándar reprueba). Cuando el redondeo maquilla el veredicto (4,4999 →
    # «4,50»), el valor exacto viaja aparte para que el lector vea el porqué.
    r_exact = ratio(fg, bg)
    r = round(r_exact, 2)
    out = {
        'text': hexs(fg), 'background': hexs(bg),
        'ratio': r,
        'verdicts': verdicts(r_exact, lang),
    }
    if [v['passes'] for v in out['verdicts']] != \
            [v['passes'] for v in verdicts(r, lang)]:
        out['ratio_exact'] = round(r_exact, 6)
    if alpha_note:
        out['effective_color'] = alpha_note
    if with_suggestion and r_exact < 4.5:
        s = suggest(fg, bg, 4.5, lang)
        if s:
            out['aa_suggestion'] = s
    return out

# ---------------------------------------------------------------- imagen ----

def _load_ppm(path):
    with open(path, 'rb') as f:
        data = f.read()
    if not data.startswith(b'P6'):
        raise ValueError('no es PPM P6')
    pos = 2
    fields = []
    while len(fields) < 3:
        while pos < len(data) and data[pos:pos + 1].isspace():
            if data[pos:pos + 2] == b'\r\n':
                pos += 2
            else:
                pos += 1
        if data[pos:pos + 1] == b'#':
            while data[pos:pos + 1] not in (b'\n', b''):
                pos += 1
            continue
        start = pos
        while pos < len(data) and not data[pos:pos + 1].isspace():
            pos += 1
        try:
            fields.append(int(data[start:pos]))
        except ValueError:
            raise ValueError('cabecera PPM malformada') from None
    # tras maxval: saltar UN fin de línea (\n o \r\n) — con CRLF un solo
    # byte desplazaría TODOS los píxeles (salida plausible y falsa)
    if data[pos:pos + 2] == b'\r\n':
        pos += 2
    else:
        pos += 1
    # M-03 (auditoría 24-dic): la cabecera declara, el motor decide. Antes
    # maxval se ignoraba (un blanco 15/15/15 con maxval=15 se medía como
    # #0f0f0f), un PPM truncado reventaba con IndexError y una cabecera de
    # 50000×50000 forzaba ~7,5 GB antes de fallar.
    w, h, maxv = fields
    if w <= 0 or h <= 0:
        raise ValueError(f'dimensiones no positivas: {w}x{h}')
    _MAX_PPM_PIXELS = 20_000_000
    if w * h > _MAX_PPM_PIXELS:
        raise ValueError(f'imagen demasiado grande: {w}x{h} supera {_MAX_PPM_PIXELS} píxeles')
    if not 1 <= maxv <= 65535:
        raise ValueError(f'maxval fuera de rango (1..65535): {maxv}')
    bpp = 2 if maxv >= 256 else 1
    need = w * h * 3 * bpp
    body = data[pos:pos + need]
    if len(body) < need:
        raise ValueError(f'PPM truncado: {len(body)} de {need} bytes de píxel')
    if bpp == 2:
        if w * h > 2_000_000:
            raise ValueError('imagen 16 bits demasiado grande para escalar aquí')
        from array import array as _array
        arr = _array('H')
        arr.frombytes(body)
        if sys.byteorder == 'little':
            arr.byteswap()  # PPM es big-endian
        body = bytes(min(255, (v * 255 + maxv // 2) // maxv) for v in arr)
    elif maxv != 255:
        # escalado honesto a 8 bits: translate mantiene O(n) en C
        table = bytes(min(255, (i * 255 + maxv // 2) // maxv) for i in range(256))
        body = body.translate(table)
    return w, h, body


def load_image(path):
    # .ppm → parser propio: PIL desplaza los píxeles cuando el header lleva
    # CRLF (el \n del fin de línea entra como primer byte de la imagen)
    if path.lower().endswith('.ppm'):
        return _load_ppm(path)
    try:
        from PIL import Image
        with Image.open(path) as source:
            if 'A' in source.getbands() or 'transparency' in source.info:
                rgba = source.convert('RGBA')
                im = Image.new('RGB', source.size, 'white')
                im.paste(rgba, mask=rgba.getchannel('A'))
            else:
                im = source.convert('RGB')
        return im.width, im.height, im.tobytes()
    except ImportError:
        pass
    if not shutil.which('sips'):
        raise RuntimeError('need Pillow (pip install pillow) or macOS (sips)')
    with tempfile.NamedTemporaryFile(suffix='.ppm', delete=False) as tf:
        tmp = tf.name
    try:
        subprocess.run(['sips', '-s', 'format', 'ppm', path, '--out', tmp],
                       check=True, capture_output=True)
        return _load_ppm(tmp)
    finally:
        os.unlink(tmp)


# ---------------------------------------------------------------- PNG puro ---
# Playwright devuelve capturas PNG; sin Pillow no hay forma de leerlas, así que
# el core decodifica PNG por sí mismo (zero-dep): IHDR/PLTE/IEND, filtros 0-4,
# color types 0/2/3/6 a 8 bits. Lo que no sepa → ValueError con mensaje claro.


def decode_png(data):
    """Bytes PNG → (ancho, alto, bytes RGB). Sin dependencias.

    Soporta color types 0 (gris), 2 (RGB), 3 (paleta) y 6 (RGBA) a 8 bits,
    SIN entrelazado (Adam7); el alfa se compone sobre blanco (las capturas
    de navegador son opacas). Lanza ValueError si el PNG está fuera de ese
    soporte (p. ej. 16 bits, gris+alfa, entrelazado)."""
    import struct
    import zlib
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('not a PNG file')
    pos, idat, w, h, bd, ct, plte = 8, b'', 0, 0, 0, 0, None
    transparency = b''
    interlace = 0
    while pos < len(data):
        ln = struct.unpack('>I', data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        if kind == b'IHDR':
            w, h, bd, ct = struct.unpack('>IIBB', body[:10])
            interlace = body[12] if len(body) >= 13 else 0
        elif kind == b'IDAT':
            idat += body
        elif kind == b'tRNS':
            transparency = body
        elif kind == b'PLTE':
            plte = body
        elif kind == b'IEND':
            break
        pos += 12 + ln
    if bd != 8:
        raise ValueError(f'PNG bit depth {bd} unsupported (8-bit only)')
    if ct == 4:
        raise ValueError('PNG color type 4 (grayscale+alpha) unsupported '
                         '(convert to RGBA (6) or RGB (2))')
    channels = {0: 1, 2: 3, 3: 1, 6: 4}.get(ct)
    if channels is None:
        raise ValueError(f'PNG color type {ct} unsupported')
    if interlace:
        raise ValueError('PNG interlaced (Adam7) unsupported '
                         '(export non-interlaced)')
    if ct == 3 and not plte:
        raise ValueError('PNG palette without PLTE chunk')
    raw = zlib.decompress(idat)
    step = w * channels
    rows = []
    for y in range(h):
        base = y * (step + 1)
        filter = raw[base]
        f = bytearray(raw[base + 1:base + 1 + step])
        prev = rows[-1] if rows else bytearray(step)
        for i in range(step):
            a = f[i - channels] if i >= channels else 0
            b = prev[i]
            c = prev[i - channels] if i >= channels else 0
            if filter == 1:
                f[i] = (f[i] + a) & 255
            elif filter == 2:
                f[i] = (f[i] + b) & 255
            elif filter == 3:
                f[i] = (f[i] + ((a + b) >> 1)) & 255
            elif filter == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                f[i] = (f[i] + pr) & 255
        rows.append(f)
    out = bytearray(w * h * 3)
    for y in range(h):
        f = rows[y]
        for x in range(w):
            o = x * channels
            al = 255
            if ct == 0:
                r = g = b = f[o]
                if transparency and transparency == bytes((0, r)):
                    al = 0
            elif ct == 2:
                r, g, b = f[o], f[o + 1], f[o + 2]
                if transparency and transparency == bytes((0, r, 0, g, 0, b)):
                    al = 0
            elif ct == 3:
                if f[o] < len(transparency):
                    al = transparency[f[o]]
                i = f[o] * 3
                r, g, b = plte[i], plte[i + 1], plte[i + 2]
            else:  # ct 6
                r, g, b, al = f[o], f[o + 1], f[o + 2], f[o + 3]
            if al < 255:
                r = (r * al + 255 * (255 - al) + 127) // 255
                g = (g * al + 255 * (255 - al) + 127) // 255
                b = (b * al + 255 * (255 - al) + 127) // 255
            p = (y * w + x) * 3
            out[p], out[p + 1], out[p + 2] = r, g, b
    return w, h, bytes(out)


_LINEAR_BYTES = tuple(_lin(channel) for channel in range(256))


def reported_ratio(value):
    """Keep full precision when display rounding would change a verdict."""
    rounded = round(value, 2)
    if any(value < limit <= rounded for limit in (3, 4.5, 7)):
        return value
    return rounded


def _area_percent(passed, total):
    """Keep 0% and 100% exclusive to unanimous samples."""
    value = round(100.0 * passed / total, 1)
    if 0 < passed < total and value in (0.0, 100.0):
        return 100.0 * passed / total
    return value


def sample_rgb(w, h, rgb, text_color, sample=4, exclude_text=False):
    """Núcleo de muestreo compartido: bytes RGB + color de texto sRGB → métricas.

    excluir_texto=True salta los píxeles próximos al color del texto (distancia
    RGB < 40): así, al capturar un elemento ENTERO (captura de navegador), se
    mide el FONDO real y no el propio texto (que siempre fallaría 1:1). Cuando
    se excluye >90% de la región no hay fondo medible → None.
    Incluye la rejilla 3×3 de zona hostil cuando la región es ≥99×99."""
    linear = _LINEAR_BYTES
    l_text = luminance(text_color)
    alpha = text_color.get('a', 1)
    if alpha < 1:
        # Composite once per possible background channel, outside the pixel loop.
        tables = [[linear[round(text_color[k] * alpha + v * (1 - alpha))]
                   for v in range(256)] for k in ('r', 'g', 'b')]
    tr, tg, tb = text_color['r'], text_color['g'], text_color['b']
    ratios = []
    excluded = 0
    use_grid = w >= 99 and h >= 99
    cells = [[0, 0] for _ in range(9)]
    for j in range(0, h, sample):
        row = j * w
        cy = (j * 3) // h if use_grid else 0
        for i in range(0, w, sample):
            o = (row + i) * 3
            if exclude_text and ((rgb[o] - tr) ** 2 + (rgb[o + 1] - tg) ** 2
                                  + (rgb[o + 2] - tb) ** 2) < 1600:
                excluded += 1
                continue
            lpix = (0.2126 * linear[rgb[o]] + 0.7152 * linear[rgb[o + 1]]
                    + 0.0722 * linear[rgb[o + 2]])
            if alpha < 1:
                l_text = (0.2126 * tables[0][rgb[o]] + 0.7152 * tables[1][rgb[o + 1]]
                          + 0.0722 * tables[2][rgb[o + 2]])
            l1, l2 = (l_text, lpix) if l_text > lpix else (lpix, l_text)
            r = (l1 + 0.05) / (l2 + 0.05)
            ratios.append(r)
            if use_grid:
                cx = (i * 3) // w
                cells[cy * 3 + cx][1] += 1
                if r >= 4.5:
                    cells[cy * 3 + cx][0] += 1
    if not ratios:
        return None
    if exclude_text and excluded / max(1, len(ratios) + excluded) > 0.9:
        return None
    passes45 = sum(1 for v in ratios if v >= 4.5)
    passes30 = sum(1 for v in ratios if v >= 3.0)
    ratios.sort()
    last = len(ratios) - 1
    out = {
        'worst_ratio': reported_ratio(ratios[0]),
        'median_ratio': reported_ratio(ratios[round(.50 * last)]),
        'p95_ratio': reported_ratio(ratios[round(.95 * last)]),
        'area_passes_aa_normal_text_4_5': _area_percent(passes45, len(ratios)),
        'area_passes_aa_min_3_0': _area_percent(passes30, len(ratios)),
        'sampled_pixels': len(ratios),
    }
    if exclude_text:
        out['excluded_text_pixels'] = excluded
    if use_grid:
        worst = min((k for k in range(9) if cells[k][1]), key=lambda k: cells[k][0] / cells[k][1])
        py_, px_ = worst // 3, worst % 3
        # Invert floor(3 * coordinate / size) using ceiling boundaries.
        x, y = (w * px_ + 2) // 3, (h * py_ + 2) // 3
        out['worst_zone'] = {
            'cell': f'{["top","middle","bottom"][py_]}-{["left","center","right"][px_]}',
            'x': x, 'y': y,
            'width': (w * (px_ + 1) + 2) // 3 - x,
            'height': (h * (py_ + 1) + 2) // 3 - y,
            'pct_passes_aa': _area_percent(*cells[worst]) if cells[worst][1] else None,
        }
    return out


def image_contrast(path, text_color, region=None, sample=4, lang='en'):
    t9 = _t(lang)
    c = parse_color(text_color)
    if not c:
        return {'error': t9['invalid_color']}
    if region:
        try:
            x, y, rw, rh = (int(v) for v in region.split(','))
        except ValueError:
            return {'error': t9['invalid_region']}
    # P3-1 (auditoría 24-dic segunda): sample es un paso de píxeles, y como
    # tal un entero positivo FINITO. Antes: 0 y negativos se normalizaban en
    # silencio a 1 (la ayuda promete "positive integer") y 1e400/inf
    # reventaban con OverflowError fuera del except (TypeError, ValueError).
    try:
        if isinstance(sample, float) and not sample.is_integer():
            return {'error': t9['invalid_sample']}
        sample = int(sample)
    except (TypeError, ValueError, OverflowError):
        return {'error': t9['invalid_sample']}
    if sample <= 0:
        return {'error': t9['invalid_sample']}
    try:
        w, h, rgb = load_image(path)
    except Exception as e:  # noqa: BLE001
        return {'error': f'{t9["load_error"]}: {e}'}
    if region:
        right, bottom = min(w, x + rw), min(h, y + rh)
        x, y = max(0, x), max(0, y)
        rw, rh = right - x, bottom - y
        if rw <= 0 or rh <= 0:
            return {'error': t9['region_outside']}
    else:
        x, y, rw, rh = 0, 0, w, h

    # Guardián de rendimiento: regiones gigantes aumentan el paso automáticamente.
    budget = 2_000_000
    if (rw // sample) * (rh // sample) > budget:
        sample = max(sample, int(((rw * rh) / budget) ** 0.5) + 1)
    clip = bytearray(rw * rh * 3)
    for j in range(rh):
        clip[j * rw * 3:(j + 1) * rw * 3] = rgb[(y + j) * w * 3 + x * 3:
                                                    (y + j) * w * 3 + (x + rw) * 3]
    m = sample_rgb(rw, rh, bytes(clip), c, sample)
    if not m:
        return {'error': t9['no_pixels']}

    out = {
        'image': os.path.basename(path),
        'text_color': hexs(c),
        'region': {'x': x, 'y': y, 'width': rw, 'height': rh,
                   'sampled_pixels': m.pop('sampled_pixels'), 'step': sample},
        'worst_ratio': m['worst_ratio'],
        'median_ratio': m['median_ratio'],
        'p95_ratio': m['p95_ratio'],
        'area_passes_aa_normal_text_4_5': m['area_passes_aa_normal_text_4_5'],
        'area_passes_aa_min_3_0': m['area_passes_aa_min_3_0'],
        'interpretation': t9['interp'],
    }
    if c.get('a', 1) < 1:
        out['text_alpha'] = c['a']
    if 'worst_zone' in m:
        out['worst_zone'] = m['worst_zone']
    return out

# ---------------------------------------------------------------- CLI -------

def main(argv):
    # A-06 (auditoría 24-dic): argparse en lugar del parser artesanal.
    # Un error de dominio devuelve rc 1 (antes SIEMPRE 0: falsos verdes en
    # CI), un flag desconocido o sin valor rc 2, --help rc 0, y --lang se
    # valida contra los idiomas que el módulo habla de verdad.
    import argparse
    if not argv or argv[0] not in ('pair', 'image'):
        print(__doc__)
        return 1
    sub = argv[0]
    ap = argparse.ArgumentParser(
        prog=f'achander {sub}',
        description='WCAG contrast: %s.' % (
            'ratio and verdicts per criterion for a color pair' if sub == 'pair'
            else 'text-over-image contrast by pixel sampling'))
    if sub == 'pair':
        ap.add_argument('text', help='foreground color: #hex, rgb(), hsl() or a CSS name')
        ap.add_argument('background', help='background color')
    else:
        ap.add_argument('image', help='image file path (PNG/JPG/PPM)')
        ap.add_argument('--text', required=True, help='text color over the image')
        ap.add_argument('--region', default=None, help='text bounding box as x,y,w,h')
        ap.add_argument('--sample', default='4', help='pixel step (default 4)')
    ap.add_argument('--lang', default='en', choices=['en', 'es', 'pt-BR'],
                    help='output language (default en)')
    args = ap.parse_args(argv[1:])
    if sub == 'pair':
        res = pair(args.text, args.background, with_suggestion=True, lang=args.lang)
    else:
        res = image_contrast(args.image, args.text, region=args.region,
                             sample=args.sample, lang=args.lang)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 1 if isinstance(res, dict) and res.get('error') else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
