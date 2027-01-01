#!/usr/bin/env python3
"""Ronda 34 (replay axe-core 4.14.1, cierre Precision33): cinco precisiones
con evidencia externa y una revisión honesta.

Los 124 pases de axe con señal nuestra en AMBOS perfiles se investigaron caso
a caso. La mayoría son aciertos que otras reglas de axe cazan bajo el mismo
criterio (el oráculo es por criterio, no por regla). Los arreglos aquí, cada
uno con su evidencia:

  aria_attr_unknown  4.1.2  aria-actions existe en WAI-ARIA 1.3 y axe-core la
                            declara (lib/standards/aria-attrs.js, idrefs
                            global); aria-cats/aria-scale siguen sin existir.
  contrast_review    1.4.3  la silueta del halo (sombra contra el fondo) y el
                            trazo -webkit-text-stroke (≥0.025em, umbral de
                            axe) también acreditan el carácter: revisión en
                            vez de fallo alto (doctrina de la casa: sombra
                            salva → revisión, nunca aprobado). Con la tabla
                            oficial text-shadows.html esto pasa de fallo a
                            revisión en los 14 pases axe.
  color_only_link    1.4.1  mismo color exacto, tamaño de fuente distinto o
                            fondo opaco con ≥3:1 no dependen del tono (axe:
                            allowSameColor + link-in-text-block-style).
  label_in_name      2.5.3  NFKC (Ｍｏｄｅｌ ≡ Model, fixture axe pass17) y el
                            texto recortado a área nula no es VISIBLE
                            (ACT 59br37 compara lo que se ve; el NOMBRADO no
                            cambia: Chromium nativo nombra igual).
  table_no_th        1.3.1  td con rol columnheader/rowheader es celda de
                            encabezado (fixtures axe pass4/pass5).
  target_size_ua_    2.5.8  control nativo menor de 24×24 pero con tamaño del
  review                    user agent (sin estilos de tamaño del autor):
                            exención del estándar; revisión, no fallo.

Se auto-omite si no hay Playwright o ningún navegador (igual que test_dom).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from browser_preflight import require_or_skip  # noqa: E402
from a11y_toolkit.a11yaudit import audit_html  # noqa: E402
from a11y_toolkit import a11ydom  # noqa: E402

require_or_skip(os.path.abspath(__file__))

import tempfile  # noqa: E402

TMP = tempfile.mkdtemp(prefix='a11y-p34-')


def page(name, body, head=''):
    path = os.path.join(TMP, name + '.html')
    html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>{name}</title>{head}</head><body><main>{body}</main></body></html>'''
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(html)
    return 'file://' + path


def rd_audit(name, body, head=''):
    return a11ydom.audit_dom_url(page(name, body, head), lang='en')


def st_audit(body):
    return audit_html(body, lang='en')


def finding(rep, signal):
    return next((h for h in rep['findings'] if h['signal'] == signal), None)


# ── 1. aria-actions existe (estático) ────────────────────────────────────────
_st = st_audit('<div role="alert" aria-actions="x">ok</div>'
               '<div role="dialog" aria-cats="meow" aria-scale="2.4">x</div>')
_u = finding(_st, 'aria_attr_unknown')
assert _u is not None, 'aria-cats/aria-scale deben seguir sin existir'
assert 'aria-actions' not in str(_u.get('examples')), _u.get('examples')
assert 'aria-cats' in str(_u.get('examples')), _u.get('examples')
print('1. aria-actions conocida; aria-cats/aria-scale siguen acusadas ✓')

# ── 2. silueta de sombra y trazo (renderizado) ──────────────────────────────
# halo oscuro con silueta ≥3:1 contra el fondo: revisión, no fallo alto
_rd = rd_audit('p34_sil', '<p style="color:#666;background:#aaa;'
               'font-size:32px;text-shadow:0 0 0.03em #444">texto</p>')
assert 'error' not in _rd, _rd.get('error')
assert finding(_rd, 'contrast_fail') is None, finding(_rd, 'contrast_fail')
_rv = finding(_rd, 'contrast_review')
assert _rv is not None and _rv['severity'] == 'low', 'la silueta salva a revisión'
# trazo 0.03em (#444 sobre blanco = 9.74): revisión; 0.02em < umbral de axe: fallo
_rd = rd_audit('p34_stroke', '<p style="color:#ccc;'
               '-webkit-text-stroke:0.03em #444">texto</p>')
assert finding(_rd, 'contrast_fail') is None, finding(_rd, 'contrast_fail')
_rd = rd_audit('p34_stroke2', '<p style="color:#ccc;'
               '-webkit-text-stroke:0.02em #444">texto</p>')
assert finding(_rd, 'contrast_fail') is not None, 'trazo fino no acredita'
# resplandor inútil (blanco sobre blanco): fallo se mantiene
_rd = rd_audit('p34_glow', '<p style="color:#fff;'
               'text-shadow:0 0 3px rgba(255,255,255,.9)">texto</p>')
assert finding(_rd, 'contrast_fail') is not None, 'glow inútil sigue fallando'
print('2. silueta y trazo salvan a revisión; trazo fino y glow inútil fallan ✓')

# ── 3. indicadores no cromáticos en enlaces (renderizado) ───────────────────
# párrafos con prosa suficiente (≥40 chars) y enlaces sin subrayar
_prose = 'párrafo de texto con suficiente longitud para el bloque circundante'
_rd = rd_audit('p34_same', f'<p style="color:black">{_prose} '
               '<a style="text-decoration:none;color:black" href="#">enlace</a></p>')
assert finding(_rd, 'color_only_link') is None, finding(_rd, 'color_only_link')
_rd = rd_audit('p34_size', f'<p style="color:black">{_prose} '
               '<a style="text-decoration:none;font-size:larger" href="#">enlace</a></p>')
assert finding(_rd, 'color_only_link') is None, finding(_rd, 'color_only_link')
_rd = rd_audit('p34_bg', f'<p style="color:black;background-color:white">{_prose} '
               '<a style="text-decoration:none;color:blue;background-color:black" '
               'href="#">enlace</a></p>')
assert finding(_rd, 'color_only_link') is None, finding(_rd, 'color_only_link')
_rd = rd_audit('p34_color', f'<p style="color:black;background-color:white">{_prose} '
               '<a style="text-decoration:none;color:blue" href="#">enlace</a></p>')
assert finding(_rd, 'color_only_link') is not None, 'solo tono distinto sigue acusando'
print('3. mismo color, tamaño y fondo acreditan; tono solo sigue acusando ✓')

# ── 4. label-in-name: NFKC y texto recortado (renderizado) ──────────────────
_rd = rd_audit('p34_nfkc', '<button aria-label="model ABC123">Ｍｏｄｅｌ ＡＢＣ１２３</button>')
assert finding(_rd, 'label_in_name') is None, finding(_rd, 'label_in_name')
_rd = rd_audit('p34_clip', '<style>.ch{position:absolute;clip:rect(0,0,0,0)}'
               '.cp{position:absolute;clip-path:inset(50%)}</style>'
               '<a href="#" aria-label="deque are great">deque <span class="ch">labs</span> are great</a> '
               'y otro <a href="#" aria-label="deque are great">deque <span class="cp">labs</span> are great</a>')
assert finding(_rd, 'label_in_name') is None, finding(_rd, 'label_in_name')
_rd = rd_audit('p34_mismatch', '<button aria-label="Save all">Delete everything</button>')
_h = finding(_rd, 'label_in_name')
assert _h is not None, 'la discrepancia visible/nombre sigue acusando'
print('4. NFKC y recortes de área nula pasan; discrepancia real sigue ✓')

# ── 5. td con rol de encabezado (renderizado) ───────────────────────────────
_tab = ('<table><tr><td role="columnheader">A</td><td role="columnheader">B</td></tr>'
        '<tr><td>1</td><td>2</td></tr></table>')
_rd = rd_audit('p34_tdrole', _tab)
assert finding(_rd, 'table_no_th') is None, finding(_rd, 'table_no_th')
_rd = rd_audit('p34_tdplain', '<table><tr><td>a</td><td>b</td></tr>'
               '<tr><td>1</td><td>2</td></tr></table>')
assert finding(_rd, 'table_no_th') is not None, 'sin encabezados sigue acusando'
print('5. td role=columnheader cuenta como encabezado ✓')

# ── 6. control nativo con tamaño del user agent (renderizado) ───────────────
# dos botones nativos pegados: menores de 24×24 pero tamaño del navegador →
# revisión (2.5.8 exime al control del user agent), no fallo. El tamaño
# DEFAULT del botón lo decide cada navegador: si el user agent ya lo pinta
# ≥24×24 no hay nada que revisar (el aviso tampoco aparece — CI webkit); si lo
# pinta menor, sale la revisión baja. El invariante es NUNCA fallo medium.
_rd = rd_audit('p34_ua', '<div><button>xx</button><button>yy</button></div>')
assert finding(_rd, 'target_small') is None, finding(_rd, 'target_small')
_ua = finding(_rd, 'target_size_ua_review')
assert _ua is None or (_ua['severity'] == 'low'
                       and _ua.get('requires_review') is True), _ua
# el autor que reduce el tamaño sigue fallando (inline Y clase)
_rd = rd_audit('p34_author', '<style>.mini{font-size:10px;padding:0;width:14px;height:14px;margin:0}</style>'
               '<div><button class="mini">a</button><button class="mini">b</button>'
               '<button style="width:14px;height:14px;margin:0">c</button><button>c</button></div>')
_h = finding(_rd, 'target_small')
assert _h is not None, 'los botones reducidos por el autor siguen fallando'
_paths = ' '.join(_h.get('examples', []))
assert '#p34_author' in _paths or len(_h.get('examples', [])) >= 2, _h.get('examples')
print('6. control del user agent a revisión; el autor reducido sigue fallando ✓')

print('precision34: OK (aria-actions, silueta/trazo, color-only, NFKC/clip, td roles, UA target)')
