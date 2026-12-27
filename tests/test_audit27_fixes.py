#!/usr/bin/env python3
"""Regresiones de la auditoría externa del 27-dic sobre la 5.90.1 (A1-A4).

A1 La opacidad de un grupo compone TODO el grupo (fondo incluido) con el
   exterior: el motor aplicaba la opacidad solo al texto. Cazado en los dos
   sentidos (falso positivo y falso negativo) y en contrast_walk.
A2 placeholder_contrast ignora la opacidad del campo y de sus ancestros.
A3 Un control con opacity:0 sigue en el árbol de accesibilidad de Chromium
   (aria_snapshot lo incluye, checkVisibility true, es enfocable): la
   opacidad propia y la heredada no eximen de las señales de nombre, y la
   decisión no depende de DÓNDE esté la opacidad. Las imágenes del fixture
   llevan tamaño explícito: una imagen ROTA y sin tamaño es una caja 0x0
   en WebKit y saltarla es correcto contra el árbol de ese canal (la CI
   de la 5.91.0 lo cazó; la 5.91.1 fija el fixture).
A4 El contenido oculto por display:none no alimenta señales estructurales
   (cabeceras, target=_blank, dl, tabindex) en ninguno de los dos pases.

Canal: Chromium mediante _guarded_launch (check_browser_launch antes).
Sin navegador esta suite declara el salto; no cuenta como verde.
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from a11y_toolkit import a11yaudit, a11ydom  # noqa: E402

BASE = ('<!doctype html><html lang="en"><head><title>T</title></head>'
        '<body style="background:{body};margin:0"><main><h1>H</h1>{r}</main></body></html>')

_A1_FP = ('<div style="background:#fff;opacity:.5;padding:20px">'
          '<p style="color:#000;font-size:16px">Hello world contrast test</p></div>')
_A1_FN = ('<div style="background:#000;opacity:.5;padding:20px">'
          '<p style="color:#fff;font-size:16px">White text on faded black card</p></div>')


def _tmp(html):
    f = tempfile.NamedTemporaryFile('w', suffix='.html', delete=False)
    f.write(html)
    f.close()
    return f.name


def _signals_dom(html):
    path = _tmp(html)
    try:
        r = a11ydom.audit_dom_url('file://' + path, lang='en')
        return r.get('findings', [])
    finally:
        os.unlink(path)


def _static(html):
    return a11yaudit.audit_html(html, lang='en').get('findings', [])


def main():
    from a11y_toolkit.a11ydom import check_browser_launch
    check_browser_launch()

    # A1: grupo con fondo propio y opacidad: la opacidad compone texto Y fondo
    fp = _signals_dom(BASE.format(body='#000', r=_A1_FP))
    contrast_fp = [x for x in fp if x.get('signal') == 'contrast_fail']
    assert not contrast_fp, f'A1 falso positivo: {contrast_fp}'

    fn = _signals_dom(BASE.format(body='#fff', r=_A1_FN))
    contrast_fn = [x for x in fn if x.get('signal') == 'contrast_fail']
    assert contrast_fn, 'A1 falso negro: contrast_fail no emitido'
    ratio = contrast_fn[0].get('ratio') or ''
    assert '3.95' in str(contrast_fn[0].get('examples', [''])[0]), (
        f'A1 ratio inesperado: {contrast_fn[0]}')

    # A1 en contrast_walk: el párrafo sobre grupo oscuro desvanecido falla
    path = _tmp(BASE.format(body='#fff', r=_A1_FN))
    try:
        w = a11ydom.contrast_walk('file://' + path, lang='en')
        p = [e for e in w['elements'] if e['path'].endswith('p')]
        assert p and p[0]['verdict'] == 'fail', f'contrast_walk A1: {p}'
    finally:
        os.unlink(path)

    # A2: placeholder con opacidad propia en el campo
    a2 = _signals_dom(
        '<!doctype html><html lang="en"><head><title>T</title>'
        '<style>::placeholder { color: #000; }</style></head>'
        '<body style="background:#fff;margin:0"><main><h1>H</h1>'
        '<input placeholder="Enter email" '
        'style="opacity:.5;background:#fff;border:0;font-size:16px">'
        '</main></body></html>')
    assert [x for x in a2 if x.get('signal') == 'placeholder_contrast'], (
        f'A2: placeholder_contrast no emitido: {[x.get("signal") for x in a2]}')

    # A3: opacidad propia y heredada deciden IGUAL y ninguna exime de nombre
    for label, body in (
            ('botón propio', '<button style="opacity:0"></button>'),
            ('botón heredado', '<div style="opacity:0"><button></button></div>'),
            ('imagen propia', '<img src="x.png" width="100" height="100" style="opacity:0">'),
            ('imagen heredada', '<div style="opacity:0"><img src="x.png" width="100" height="100"></div>'),
            ('iframe propio', '<iframe style="opacity:0" src="about:blank"></iframe>'),
            ('iframe heredado', '<div style="opacity:0"><iframe src="about:blank"></iframe></div>'),
            ('campo propio', '<input style="opacity:0" type="text">'),
            ('campo heredado', '<div style="opacity:0"><input type="text"></div>'),
    ):
        got = sorted(x.get('signal') for x in _signals_dom(BASE.format(body='#fff', r=body)))
        expected = {
            'botón propio': 'ctrl_name', 'botón heredado': 'ctrl_name',
            'imagen propia': 'img_no_alt', 'imagen heredada': 'img_no_alt',
            'iframe propio': 'iframe_title', 'iframe heredado': 'iframe_title',
            'campo propio': 'field_name_missing', 'campo heredado': 'field_name_missing',
        }[label]
        assert expected in got, f'A3 ({label}): falta {expected}: {got}'
    # target_small: la opacidad tampoco lo exime (el puntero sigue llegando)
    got = sorted(x.get('signal') for x in _signals_dom(
        BASE.format(body='#fff', r=(
            '<div style="opacity:0"><button style="width:16px;height:16px"></button>'
            '<button style="width:16px;height:16px"></button></div>'))))
    assert 'target_small' in got, f'A3 target_small heredado: {got}'
    got = sorted(x.get('signal') for x in _signals_dom(
        BASE.format(body='#fff', r=(
            '<button style="width:16px;height:16px;opacity:0"></button>'
            '<button style="width:16px;height:16px;opacity:0"></button>'))))
    assert 'target_small' in got, f'A3 target_small propio: {got}'

    # A4: display:none no alimenta señales estructurales (renderizado).
    # La cabecera oculta no cuenta para el árbol: con SOLO un h1 oculto el
    # árbol no tiene h1 y no_h1 es CORRECTO (no se prohíbe). Los dos casos de
    # cabecera usan página propia SIN el h1 de la plantilla BASE.
    _RAW = ('<!doctype html><html lang="en"><head><title>T</title></head>'
            '<body style="background:#fff;margin:0"><main>{}</main></body></html>')
    for label, page, forbidden in (
            ('h1 oculto + h2', _RAW.format('<div style="display:none"><h1>Hidden</h1></div><h2>Visible</h2>'),
             {'multi_h1', 'heading_skips'}),
            ('h1 oculto + h3', _RAW.format('<div style="display:none"><h1>Hidden</h1></div><h3>Visible</h3>'),
             {'multi_h1', 'heading_skips'}),
    ):
        got = {x.get('signal') for x in _signals_dom(page)}
        bad = got & forbidden
        assert not bad, f'A4 renderizado ({label}): {bad} sobre contenido oculto'
    for label, body, forbidden in (
            ('h4 oculto en la serie', '<h1>H</h1><h2>S</h2>'
             '<div style="display:none"><h4>Deep</h4></div><h3>Sub</h3>',
             {'heading_skips'}),
            ('a _blank oculto', '<div style="display:none">'
             '<a href="https://x.test" target="_blank">Docs</a></div>', {'blank_no_warning'}),
            ('dl oculto huérfano', '<div style="display:none"><dl><dt>Term</dt></dl></div>',
             {'dl_structure'}),
            ('tabindex oculto', '<div style="display:none"><button tabindex="2">Hidden</button></div>',
             {'tabindex_pos'}),
    ):
        got = {x.get('signal') for x in _signals_dom(BASE.format(body='#fff', r=body))}
        bad = got & forbidden
        assert not bad, f'A4 renderizado ({label}): {bad} sobre contenido oculto'

    # A4 estático: la pila ya salta cabeceras ocultas (no_h1 resultante es
    # correcto contra el árbol); lo que NO consultaba la ocultación es
    # tabindex y los huérfanos dt/dd
    for label, html, forbidden in (
            ('tabindex estático', '<!doctype html><html lang="en"><head><title>T</title></head>'
             '<body><h1>H</h1><div style="display:none"><button tabindex="2">Hidden</button></div>'
             '</body></html>', {'tabindex_pos'}),
            ('dl estático', '<!doctype html><html lang="en"><head><title>T</title></head>'
             '<body><h1>H</h1><div style="display:none"><dt>Orphan</dt></div></body></html>',
             {'dl_structure'}),
            ('dl anidado oculto estático',
             '<!doctype html><html lang="en"><head><title>T</title></head>'
             '<body><h1>H</h1><div style="display:none"><dl><dt>Term</dt></dl></div></body></html>',
             {'dl_structure'}),
    ):
        got = {x.get('signal') for x in _static(html)}
        bad = got & forbidden
        assert not bad, f'A4 estático ({label}): {bad} sobre contenido oculto'

    # La ocultación REAL sigue eximiendo: display:none sigue sacando del circuito
    got = sorted(x.get('signal') for x in _signals_dom(
        BASE.format(body='#fff', r='<div style="display:none"><button></button></div>')))
    assert 'ctrl_name' not in got, f'ocultación real eximida rota: {got}'

    print('A1-A4 regresión 27-dic OK')


if __name__ == '__main__':
    main()
