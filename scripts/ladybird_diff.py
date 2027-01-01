#!/usr/bin/env python3
"""Medición diferencial: árbol de accesibilidad del motor vs el corpus Ladybird.

El corpus vendoreado en tests/fixtures/ladybird (BSD 2-Clause, sellado por
MANIFEST.sha256) trae 67 fixtures HTML con el volcado ESPERADO del árbol de
accesibilidad de Ladybird: token de rol + nombre accesible por nodo, en
orden de documento. Esta herramienta sirve cada fixture, inyecta los
primitivos PROPIOS del motor (nameOf y computedRoleOf, los mismos que
miden el corpus WPT AccName) y emite con ellos un volcado en el mismo
formato. Luego alinea ambos árboles por subsecuencia común (token+depth) y
compara nombres SOLO en pares alineados: lo que no alinea se cuenta como
divergencia estructural, jamás como acierto (doctrina del panel paired).

Lo que NO es: no es un test de conformidad de Ladybird, no juzga WCAG y
no sustituye el corpus WPT. Es un segundo navegador independiente dando
evidencia sobre nuestras 469/490 de AccName: donde los dos estamos de
acuerdo hay dos implementaciones independientes coincidiendo; donde
divergimos, la zona gris está señalada para revisión.

Uso: python3 scripts/ladybird_diff.py [--json SALIDA] [--fixture nombre]
    [--detallado]
Requiere Playwright + Chromium (política de lanzamiento: _guarded_launch).
"""
import argparse
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from a11y_toolkit.a11ydom import _JS_NAMEOF, _JS_ROLEOF  # noqa: E402

FIXTURES = ROOT / 'tests' / 'fixtures' / 'ladybird'

# ---------------------------------------------------------------------------
# Walker: mismo formato de volcado que Ladybird, con los primitivos del motor.
# Reglas de exclusión espejo de las documentadas por Ladybird
# (Documentation/ScreenReaderSupport.md L192-198): display:none, [hidden],
# visibility hidden/collapse, aria-hidden ancestral, <head> fuera del árbol.
# role=none/presentation promueve los hijos en su misma profundidad (L198).
# ---------------------------------------------------------------------------

_WALKER = r'''
const __tkDump = () => {
  const esc = s => String(s).replace(/\\/g, '\\\\').replace(/"/g, '\\"');
  // roles que Ladybird nombra SOLO desde el autor: el contenido va a las
  // hojas de texto, el nombre impreso es aria-label/labelledby/title/label.
  // El resto (link, button, heading, celdas, option, controles...) se nombra
  // con nameOf completo (autor + contenido), como hace su volcado.
  const AUTHOR_ONLY = new Set(['generic', 'paragraph', 'listitem', 'emphasis',
    'strong', 'code', 'term', 'definition', 'blockquote', 'superscript',
    'subscript', 'insertion', 'deletion', 'mark', 'time', 'cite', 'figure',
    'caption', 'article', 'main', 'banner', 'contentinfo', 'navigation',
    'region', 'complementary', 'form', 'search', 'group', 'list', 'tablist',
    'rowgroup', 'dialog', 'alertdialog', 'status', 'log', 'marquee',
    'timer', 'alert', 'menubar', 'menu', 'separator', 'progressbar', 'meter',
    'iframe', 'document', 'sectionheader', 'sectionfooter']);
  const out = [];
  const push = (depth, token, name) =>
    out.push('  '.repeat(depth) + token + (name ? ' name="' + esc(name) + '"' : ''));
  // se nombran con nameOf completo pese a ser "contenedor": la caption de la
  // tabla y la leyenda del fieldset/label del optgroup son el nombre que
  // Ladybird imprime (no texto decorativo).
  const CONTENT_NAMED_SPECIAL = el => el.localName === 'table'
    || el.localName === 'fieldset' || el.localName === 'optgroup';
  const excludedEl = el => {
    if (el.localName === 'head') return true;
    if (el.matches('input[type="hidden" i], [hidden]')) return true;
    const s = getComputedStyle(el);
    if (!s || s.display === 'none' || s.visibility === 'hidden'
        || s.visibility === 'collapse') return true;
    for (let a = el; a; a = a.parentElement) {
      if ((a.getAttribute('aria-hidden') || '').trim().toLowerCase() === 'true') return true;
    }
    return false;
  };
  const walkEl = (el, depth) => {
    if (excludedEl(el)) return;
    const role = computedRoleOf(el);
    if (role === 'none') {  // promoción de hijos (role=none/presentation)
      const kids = el.shadowRoot ? [...el.shadowRoot.childNodes] : [...el.childNodes];
      for (const k of kids) walk(k, depth);
      return;
    }
    const token = role || 'generic';
    let name = '';
    if (token !== 'text leaf') {
      const raw = (AUTHOR_ONLY.has(token) && !CONTENT_NAMED_SPECIAL(el))
        ? authorNameOf(el, new Set()) : nameOf(el);
      name = String(raw == null ? '' : raw).replace(/\s+/g, ' ').trim();
    }
    push(depth, token, name);
    if (el.localName === 'iframe') return;  // el fallback no es contenido del marco
    const kids = el.shadowRoot ? [...el.shadowRoot.childNodes] : [...el.childNodes];
    for (const k of kids) walk(k, depth + 1);
  };
  const walk = (node, depth) => {
    if (node.nodeType === 3) {
      if (node.data.length) push(depth, 'text leaf', node.data);
      return;
    }
    if (node.nodeType === 1) walkEl(node, depth);
  };
  out.push('document');
  if (document.body) walkEl(document.body, 1);  // un solo generic raíz: body
  return out.join('\n');
};
return __tkDump();
'''

_DUMP_JS = ('(() => {%s;\n%s;\n%s})()'
            % (_JS_NAMEOF.strip('\n'), _JS_ROLEOF.strip('\n'), _WALKER))


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002 — firma de stdlib
        pass


@contextmanager
def _serve(root):
    handler = partial(_QuietHandler, directory=str(root))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            worker.join()


# ---------------------------------------------------------------------------
# Parser de volcados (vale para los expected de Ladybird y para los nuestros:
# nombres con saltos de línea dentro de las comillas, atributos ignorados).
# ---------------------------------------------------------------------------

def parse_dump(text):
    records, buf, in_quote = [], None, False
    for line in text.split('\n'):
        if buf is None:
            if not line.strip():
                continue
            buf = line
        else:
            buf += '\n' + line
        in_quote = _unclosed(buf)
        if not in_quote:
            records.append(_node(buf))
            buf = None
    if buf is not None:  # comilla sin cerrar: registro roto, no silencio
        records.append(_node(buf))
    return records


def _unclosed(record):
    """True si el valor de name= sigue abierto (ninguna comilla de cierre).
    La comilla de APERTURA se consume con el delimitador: basta una comilla
    sin escapar en el resto para que el registro esté cerrado."""
    i = record.find('name="')
    if i < 0:
        return False
    i += len('name="')
    while i < len(record):
        c = record[i]
        if c == '\\':
            i += 2
            continue
        if c == '"':
            return False
        i += 1
    return True


# bandas sueltas que Ladybird pega tras el token (checked, editable, live...):
# no son parte del token a efectos de alineación
_FLAGS = {'checked', 'unchecked', 'disabled', 'enabled', 'expanded', 'collapsed',
          'editable', 'readonly', 'required', 'invalid', 'valid', 'multiselectable',
          'live', 'description', 'accesskey', 'selected', 'busy', 'pressed',
          'multiline'}

# vocabulario del motor → vocabulario del volcado Ladybird
_TOKEN_MAP = {
    'html-summary': 'button',      # Ladybird expone <summary> como botón
}


def _node(record):
    depth = (len(record) - len(record.lstrip(' '))) // 2
    body = record.strip()
    cut = body.find(' name="')
    if cut >= 0:
        token, rest = body[:cut], body[cut + len(' name="'):]
        chars, i = [], 0
        while i < len(rest):
            c = rest[i]
            if c == '\\':
                chars.append(rest[i + 1] if i + 1 < len(rest) else '')
                i += 2
                continue
            if c == '"':
                break
            chars.append(c)
            i += 1
        name = ''.join(chars)
    else:
        token, name = body, ''
    token = re.split(r'\s+[a-z_]+=', token)[0].strip()
    words = token.split()
    while len(words) > 1 and words[-1] in _FLAGS:
        words.pop()
    return {'token': ' '.join(words), 'depth': depth, 'name': name}


def _norm(name):
    return ' '.join(name.split())


def _align(expected, ours):
    """LCS por (token, depth): pares alineados comparan nombre, el resto
    cuenta como divergencia estructural. Nunca un acierto reclamado sobre
    nodos sin par (doctrina paired_panel)."""
    import difflib
    a = [(n['token'], n['depth']) for n in expected]
    b = [(n['token'], n['depth']) for n in ours]
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    pairs, used_b = [], set()
    for block in sm.get_matching_blocks():
        for k in range(block.size):
            pairs.append((block.a + k, block.b + k))
            used_b.add(block.b + k)
    return pairs, used_b


def _classify(expected, ours, pairs, used_b):
    detalle = []
    e_matched = {i for i, _ in pairs}
    for i, j in pairs:
        e, o = expected[i], ours[j]
        en, on = _norm(e['name']), _norm(o['name'])
        if not en and not on:
            bucket = 'sin_nombre_ambos'
        elif en == on:
            bucket = 'ok'
        elif not en:
            bucket = 'nombre_sobra'
        elif not on and e['token'] == 'row':
            # Ladybird concatena el contenido de las celdas como nombre de
            # fila; Chromium no nombra filas y el motor tampoco. Convención
            # de exposición de Ladybird, no un desacuerdo de cálculo.
            bucket = 'convencion_row'
        elif not on:
            bucket = 'vacio_fallo'
        else:
            bucket = 'nombre_distinto'
        detalle.append({'token': e['token'], 'depth': e['depth'],
                        'esperado': e['name'], 'motor': o['name'],
                        'bucket': bucket})
    for i, e in enumerate(expected):
        if i not in e_matched:
            detalle.append({'token': e['token'], 'depth': e['depth'],
                            'esperado': e['name'], 'motor': None,
                            'bucket': 'sin_par_esperado'})
    for j, o in enumerate(ours):
        if j not in used_b:
            detalle.append({'token': o['token'], 'depth': o['depth'],
                            'esperado': None, 'motor': o['name'],
                            'bucket': 'sin_par_motor'})
    return detalle


SCORED = ('ok', 'nombre_distinto', 'vacio_fallo', 'nombre_sobra')


def measure(fixture_filter=None, verbose=False):
    from playwright.sync_api import sync_playwright
    from a11y_toolkit.a11ydom import _guarded_launch

    inputs = sorted(p.name for p in (FIXTURES / 'input').glob('*.html'))
    if fixture_filter:
        inputs = [f for f in inputs if fixture_filter in f]
    if not inputs:
        raise SystemExit('ladybird_diff: sin fixtures que medir')

    results = []
    with _serve(FIXTURES / 'input') as origin:
        with sync_playwright() as pw:
            browser = _guarded_launch(pw.chromium)
            page = browser.new_page()
            for fixture in inputs:
                expected = parse_dump((FIXTURES / 'expected'
                                       / (fixture[:-5] + '.txt')).read_text(encoding='utf-8'))
                page.goto(f'{origin}/{fixture}', wait_until='load', timeout=20000)
                dump = page.evaluate(_DUMP_JS)
                ours = parse_dump(dump)
                for o in ours:
                    o['token'] = _TOKEN_MAP.get(o['token'], o['token'])
                # hojas de texto de solo espacios: fuera de la alineación por
                # AMBOS lados (la granularidad de Ladybird aquí es interna y
                # no cambia ningún nombre medible)
                expected = [n for n in expected
                            if not (n['token'] == 'text leaf' and not n['name'].strip())]
                hojas = sum(1 for o in ours
                            if o['token'] == 'text leaf' and not o['name'].strip())
                ours = [o for o in ours
                        if not (o['token'] == 'text leaf' and not o['name'].strip())]
                pairs, used_b = _align(expected, ours)
                detalle = _classify(expected, ours, pairs, used_b)
                counts = {}
                for d in detalle:
                    counts[d['bucket']] = counts.get(d['bucket'], 0) + 1
                ok = counts.get('ok', 0)
                scored = sum(counts.get(b, 0) for b in SCORED)
                results.append({'fichero': fixture, 'nodos_esperados': len(expected),
                                'nodos_motor': len(ours), 'alineados': len(pairs),
                                'hojas_espacio': hojas,
                                'ok': ok, 'medibles': scored, 'buckets': counts,
                                'detalle': detalle})
                if verbose:
                    print(f'== {fixture}: {ok}/{scored} nombres, '
                          f'{len(pairs)}/{len(expected)} alineados')
                    for d in detalle:
                        if d['bucket'] in SCORED[1:] or d['bucket'].startswith('sin_par'):
                            print(f"   [{d['bucket']}] {d['token']} d{d['depth']} "
                                  f"esperado={d['esperado']!r} motor={d['motor']!r}")
            browser.close()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', type=Path, default=Path('/tmp/a11y-audit/ladybird-diff.json'))
    parser.add_argument('--fixture', default=None, help='filtrar por substring de nombre')
    parser.add_argument('--detallado', action='store_true')
    args = parser.parse_args()

    results = measure(args.fixture, args.detallado)
    totals = {}
    for r in results:
        for k, v in r['buckets'].items():
            totals[k] = totals.get(k, 0) + v
    ok = totals.get('ok', 0)
    scored = sum(totals.get(b, 0) for b in SCORED)
    resumen = {'fixtures': len(results), 'ok': ok, 'medibles': scored,
               'acuerdo': round(ok / scored, 4) if scored else None,
               'buckets': totals}
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps({'resumen': resumen, 'resultados': results},
                                    ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(resumen, ensure_ascii=False))
    print(f'ladybird_diff: informe en {args.json}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
