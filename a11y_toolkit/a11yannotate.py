#!/usr/bin/env python3
"""Per-element annotation — the kernel that turns findings into marks.

A finding says "2 <img> without alt"; the kernel says WHICH imgs exactly:
the auditor now stamps every finding it can with `paths` (deterministic CSS
routes computed during the parse: tag:nth-of-type(n) from the root — ids are
ignored on purpose, duplicate ids cannot break identity), and
`annotate(html, report)` re-parses the SAME html with the SAME route
algorithm (shared with a11yaudit) to inject
`data-a11y-id="mN"` attributes at byte-exact positions — offset surgery,
the rest of the document is preserved byte for byte.

The honesty rule, same as everywhere: what cannot be located is returned in
`unplaced` — a finding without a mark, never a wrong mark. That includes the
whole-report case: if the report's `source_sha256` does not match this html,
NOTHING is injected (paths can collide by accident on a different document and
a mark would land on the wrong element) — every finding falls to `unplaced`
and the result carries `source_mismatch: True` plus a `note`.

Output:
  {'annotated_html': str,          # the COPY with data-a11y-id attrs
   'marks': [{id, path, criterion, severity, signal}, …],
   'unplaced': [{criterion, signal}, …],   # findings without paths
   'source_mismatch': bool, 'note': str}   # note only on mismatch

CLI:
  a11yannotate.py page.html --report audit.json -o copy.html [--marks m.json]
"""

import argparse
import json
import re
import sys
from html.parser import HTMLParser

from .a11yaudit import _ElementPaths

_DIRECT_TABLE_ROW = re.compile(r'(?:^|>)table:nth-of-type\(\d+\)>tr:nth-of-type\(')

# nota de mismatch, bilingüe (mismo patrón que _labels en a11yaudit):
# annotate no tiene idioma propio — 'en' por defecto, idioma explícito opcional
_NOTES = {
    'es': 'el informe no proviene de este html (source_sha256 distinto): '
          'sin marcas, todo el informe cae a unplaced — nunca una marca en el '
          'elemento equivocado',
    'en': 'the report did not come from this html (source_sha256 differs): '
          'no marks, the whole report falls to unplaced — never a '
          'wrong-element mark',
}


class _Locator(HTMLParser):
    """Re-parses the original html and records, for every element route, the
    byte offset where an attribute could be injected (right after the tag
    name). Same route algorithm as the auditor → same routes → exact match."""

    def __init__(self, html_text, implicit_tbody=True):
        super().__init__(convert_charrefs=True)
        self.route_offset = {}      # path index → insertion offset
        self.route_pos = {}         # path index → (line, col) del '<' (M-18)
        self._line_starts = None    # built lazily at feed()
        self._paths = _ElementPaths(implicit_tbody)
        self.feed(html_text)
        self.close()

    def feed(self, data):
        lines = data.split('\n')
        starts, off = [], 0
        for _ln in lines:
            starts.append(off)
            off += len(_ln) + 1
        self._line_starts = starts
        super().feed(data)

    def handle_starttag(self, tag, attrs):
        pos = self.getpos()                 # (line, col) — 1-based line
        # offset absoluto del '<' + largo de "<tag" → punto de inyección
        try:
            abs_off = self._line_starts[pos[0] - 1] + pos[1]
        except IndexError:
            return
        # start() EMPILA la ruta: UNA sola llamada por tag (la segunda
        # llamada delataría el índice y corrompería la pila)
        index = self._paths.start(tag)
        self.route_offset[index] = abs_off + 1 + len(tag)
        # M-18: la posición viaja con la marca — quién consuma `marks` no
        # tiene que re-parsear para saber la línea del elemento
        self.route_pos[index] = pos

    def handle_endtag(self, tag):
        self._paths.end(tag)

    def insertion_offset(self, path):
        if isinstance(path, str):
            return self.route_offset.get(self._paths.lookup(path))

    def position_for(self, path):
        if isinstance(path, str):
            return self.route_pos.get(self._paths.lookup(path))


def annotate(html_text, report, lang='en'):
    """Informe (dict de audit_html/audit_url) + html ORIGINAL → copia marcada.

    El html debe ser el mismo que produjo el informe (mismo parseo, mismas
    rutas). Si el informe sella un source_sha256 y no casa con este html, NO
    se inyecta nada — todo el informe cae a unplaced con source_mismatch True
    (los paths pueden colisionar por accidente en otro documento y la marca
    caería en el elemento equivocado). `origin_verified` dice si hubo sello Y
    coincidió: un informe SIN source_sha256 se aplica, pero queda marcado
    origin_verified False — aceptar sus paths es decisión del que llama.
    El convenio de hash: sha256 del texto decodificado TAL CUAL (fidelidad de
    bytes: un CRLF en el fichero es un CRLF en el hash y en la salida — el
    CLI lee y escribe con newline='', F10 revisión 2026-12-23).
    """
    import hashlib
    if not isinstance(report, dict):
        return {'error': 'report must be a JSON object (an audit report), '
                         'got ' + type(report).__name__}
    src_hash = report.get('source_sha256')
    mismatch = bool(src_hash) and src_hash != hashlib.sha256(
        html_text.encode('utf-8', 'replace')).hexdigest()
    verified = bool(src_hash) and not mismatch

    findings = [h for h in report.get('findings', []) if isinstance(h, dict)]
    if mismatch:
        # la puerta del docstring: un informe de OTRO html jamás se inyecta
        return {'annotated_html': html_text, 'marks': [],
                'unplaced': [{'criterion': h.get('criterion'), 'signal': h.get('signal')}
                             for h in findings],
                'source_mismatch': True, 'origin_verified': False,
                'note': _NOTES.get(lang, _NOTES['en'])}

    try:
        loc = _Locator(html_text)
    except Exception:   # noqa: BLE001  — html hostil: sin marcas, sin caída
        return {'annotated_html': html_text, 'marks': [],
                'origin_verified': verified,
                'unplaced': [{'criterion': h.get('criterion'), 'signal': h.get('signal')}
                             for h in findings]}

    marks, unplaced = [], []
    legacy = None
    by_off = {}    # offset → id ya asignado: dos findings sobre el MISMO
                   # elemento comparten marca (dos data-a11y-id en el mismo
                   # offset serían HTML inválido — el DOM descarta el segundo)
    for h in findings:
        did_place = False
        for path in (h.get('paths') or []):
            off = loc.insertion_offset(path)
            source = loc
            # Older reports use a direct table>tr path for implicit tbody.
            if off is None and isinstance(path, str) and _DIRECT_TABLE_ROW.search(path):
                if legacy is None:
                    legacy = _Locator(html_text, implicit_tbody=False)
                off = legacy.insertion_offset(path)
                source = legacy
            if off is None:
                continue
            if off not in by_off:
                by_off[off] = f'm{len(by_off) + 1}'
            _mark = {'id': by_off[off], 'path': path,
                     'criterion': h.get('criterion'), 'severity': h.get('severity'),
                     'signal': h.get('signal')}
            # M-18: la posición del tag de apertura (línea 1-based, columna
            # 0-based del '<'), del MISMO locator que colocó la marca
            _pos = source.position_for(path)
            if _pos:
                _mark['line'] = _pos[0]
                _mark['column'] = _pos[1]
            marks.append(_mark)
            did_place = True
        if not did_place:
            unplaced.append({'criterion': h.get('criterion'), 'signal': h.get('signal')})

    parts = []
    start = 0
    for off, mid in sorted(by_off.items()):
        parts.extend((html_text[start:off], f' data-a11y-id="{mid}"'))
        start = off
    parts.append(html_text[start:])
    return {'annotated_html': ''.join(parts), 'marks': marks,
               'unplaced': unplaced, 'source_mismatch': mismatch,
               'origin_verified': verified}


def main(argv):
    ap = argparse.ArgumentParser(description='Annotate a copy of the HTML with '
                                             'per-element marks from an audit report')
    ap.add_argument('html_file', help='the ORIGINAL html the report audited')
    ap.add_argument('--report', required=True, help='audit report JSON (must carry paths)')
    ap.add_argument('-o', '--out', default='annotated.html')
    ap.add_argument('--marks', help='write the marks list here (JSON)')
    ap.add_argument('--lang', default='en', choices=['es', 'en', 'pt-BR'],
                    help='language of the mismatch note')
    a = ap.parse_args(argv)
    try:
        # newline='' (F10): el documento se lee TAL CUAL — el hash del informe
        # se calcula sobre el texto fiel en bytes y la copia marcada conserva
        # los CRLF originales en vez de normalizarlos a LF
        html_text = open(a.html_file, encoding='utf-8', errors='replace',
                         newline='').read()
    except OSError as e:
        print(json.dumps({'error': f'could not read {a.html_file}: {e}'}))
        return 1
    try:
        report = json.load(open(a.report, encoding='utf-8'))
    except OSError as e:
        print(json.dumps({'error': f'could not read {a.report}: {e}'}))
        return 1
    except json.JSONDecodeError as e:
        print(json.dumps({'error': f'invalid JSON in {a.report}: {e}'}))
        return 1
    if not isinstance(report, dict):   # F05: `[]` era AttributeError
        print(json.dumps({'error': f'{a.report}: expected a JSON object '
                                   '(an audit report), got ' + type(report).__name__}))
        return 1
    res = annotate(html_text, report, lang=a.lang)
    if res.get('error'):
        print(json.dumps(res, ensure_ascii=False))
        return 1
    try:
        with open(a.out, 'w', encoding='utf-8', newline='') as f:
            f.write(res['annotated_html'])
    except OSError as e:
        print(json.dumps({'error': f'could not write {a.out}: {e}'}))
        return 1
    if a.marks:
        try:
            with open(a.marks, 'w', encoding='utf-8') as f:
                json.dump(res['marks'], f, ensure_ascii=False, indent=1)
        except OSError as e:
            print(json.dumps({'error': f'could not write {a.marks}: {e}'}))
            return 1
    print(json.dumps({'out': a.out, 'marks': len(res['marks']),
                      'unplaced': len(res['unplaced']),
                      'source_mismatch': res['source_mismatch'],
                      'origin_verified': res.get('origin_verified', False)},
                     ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
