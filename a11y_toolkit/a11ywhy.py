"""a11ywhy — the accessibility inspector: WHY does this element end up with
these name and role? The auditor selects an element and the module rebuilds
the decision chain that produces its accessible name (the accname branch
order exactly as the engine's static pass computes it: which reference
won, which visible text got ignored, what would name it if the author
branch were removed) plus its role provenance (author vs implicit).

Honesty rules of the house, enforced here:
  - one resolver, not two: this module reuses the audit parser (_Auditor)
    and its own maps (_id_texts, native_label, image_alt, implicit roles),
    so the story it tells IS the computation that emits the finding.
  - cross-implementation agreement gate: the final name must also be found
    by a11ylocate (an independent matcher). When the two disagree, the
    output says so instead of hiding it.
  - review-only: no verdict, no score change; the human decides whether
    the name describes the action.
  - CSS-generated text (::before/::after) is only visible to the rendered
    pass; the static inspector says so in its basis.

CLI:
  achander why --file cart.html --query "Más información"
  achander why --file cart.html --id submit-btn
"""
import argparse
import json
import sys

from .a11yaudit import _Auditor, _explicit_role, _implicit_role, _stable_anchor

_NAME_NONE = 'none'


def _norm(t):
    return ' '.join((t or '').split()).casefold()


def _parse(html_text):
    p = _Auditor()
    p.feed(html_text)
    p.close()
    p.resolve_id_texts()
    return p


def _labelledby_steps(a, p):
    refs = []
    for i in (a.get('aria-labelledby') or '').split():
        refs.append({'id': i, 'text': (p._id_texts.get(i, '') or '').strip()})
    return refs


def _name_chain(kind, a, text, img_attrs, p):
    """Branches in the exact winner order of the static pass
    (_control_name / image / field), each with its value."""
    def lb():
        parts = [(p._id_texts.get(i, '') or '').strip()
                 for i in (a.get('aria-labelledby') or '').split()]
        return ' '.join(x for x in parts if x).strip()

    def img_names():
        out = []
        for ia in img_attrs:
            if (ia.get('aria-hidden') or '').strip().lower() == 'true':
                out.append('')
                continue
            ilb = ' '.join((p._id_texts.get(i, '') or '').strip()
                           for i in (ia.get('aria-labelledby') or '').split()).strip()
            out.append(ilb or (ia.get('aria-label') or '').strip()
                       or (p.image_alt(ia) or '').strip()
                       or (ia.get('title') or '').strip())
        return out

    if kind.startswith('input:'):
        chain = [
            ('aria-labelledby', lb()),
            ('aria-label', (a.get('aria-label') or '').strip()),
            ('native-label', p.native_label(a)),
            ('value', (a.get('value') or '').strip()),
        ]
        if kind != 'input:button' and 'value' not in a:
            chain.append(('default', 'default' if kind != 'input:button' else ''))
        chain.append(('title', (a.get('title') or '').strip()))
    elif kind == 'img':
        chain = [
            ('aria-labelledby', lb()),
            ('aria-label', (a.get('aria-label') or '').strip()),
            ('alt', (p.image_alt(a) or '').strip()),
            ('title', (a.get('title') or '').strip()),
        ]
    elif kind in ('field',):
        chain = [
            ('aria-labelledby', lb()),
            ('aria-label', (a.get('aria-label') or '').strip()),
            ('native-label', p.native_label(a)),
            ('title', (a.get('title') or '').strip()),
        ]
    else:
        parts = [text.strip()] + img_names()
        content = ' '.join(x for x in parts if x).strip()
        chain = [
            ('aria-labelledby', lb()),
            ('aria-label', (a.get('aria-label') or '').strip()),
            ('native-label', p.native_label(a) if kind == 'button' else ''),
            ('content', content),
            ('alt', (a.get('alt') or '').strip() if kind == 'area' else ''),
            ('title', (a.get('title') or '').strip()),
        ]
    return chain


def _role_of(kind, a):
    explicit = _explicit_role(a)
    if explicit:
        return {'value': explicit, 'source': 'author'}
    tag = kind.split(':')[0] if not kind.startswith('role:') else ''
    implicit = _implicit_role(tag, a) if tag else None
    if not implicit and kind.startswith('role:'):
        implicit = kind.split(':', 1)[1]
        return {'value': implicit, 'source': 'author'}
    if implicit:
        return {'value': implicit, 'source': 'implicit'}
    return {'value': 'generic', 'source': 'none'}


def _candidates(p):
    """Every inspectable element: controls, fields, images, headings."""
    out = []
    for kind, a, text, imgs, hidden in p.controls_raw:
        if hidden:
            continue
        out.append((kind, a, text, imgs, 'control'))
    for tag, kind, a, _in_label, hidden in getattr(p, 'fields_raw', []):
        if hidden:
            continue
        out.append(('field', a, '', [], 'field'))
    for a, hidden in getattr(p, 'imgs_all', []):
        if hidden:
            continue
        out.append(('img', a, '', [], 'img'))
    for _level, a, text, hidden in getattr(p, 'headings_raw', []):
        if hidden:
            continue
        out.append(('h', a, text, [], 'heading'))
    return out


def explain(html_text, ident=None, by_id=False, path=None):
    """Why does the element end up with these name and role? `ident` is an
    accessible-name/text/id substring (--query / --id at the CLI). Ambiguous
    matches are returned as candidates instead of guessing."""
    p = _parse(html_text)
    cands = []
    for kind, a, text, imgs, family in _candidates(p):
        if path is not None:
            full = p.element_path(a)
            # el informe lleva la ruta de MUESTRA (un sufijo de la completa):
            # casa exacto o por sufijo; si el sufijo casa con varios, la
            # ambigüedad ya se declara abajo en vez de adivinar
            if full != path and not full.endswith('>' + path):
                continue
        chain = _name_chain(kind, a, text, imgs, p)
        winner = next((b for b in chain if b[1]), (_NAME_NONE, ''))
        hay = {_norm(winner[1]), _norm(text)}
        if by_id:
            hay.add(_norm(a.get('id') or ''))
        else:
            hay |= {_norm(v) for _b, v in chain}
        hay.discard('')
        if path is not None or (ident and _norm(ident)
                                 and any(ident.casefold() in h for h in hay)):
            cands.append((kind, a, text, imgs, family, chain, winner))
    if not cands:
        return {'format': 'a11y-why/1', 'found': False,
                'note': ('no visible element matches; hidden elements are '
                         'not inspected and paths refer to the audited '
                         'snapshot, which may have changed since'),
                'review_only': True}
    if len(cands) > 1:
        return {'format': 'a11y-why/1', 'found': False, 'ambiguous': True,
                'candidates': [{'anchor': _stable_anchor(a), 'role': _role_of(k, a)['value']}
                               for k, a, _t, _i, _f, _c, _w in cands[:10]],
                'note': 'refine the query or use --id',
                'review_only': True}
    kind, a, text, imgs, family, chain, winner = cands[0]
    win_source = winner[0] if winner[1] else _NAME_NONE
    ignored = [{'branch': b, 'value': v} for b, v in chain
               if v and b != win_source]
    # la simulación nombra la rama REAL siguiente en la cadena, no la de
    # content por defecto: sin la ganadora, el nombre pasa a la primera
    # fuente no vacía que quede (aria-label antes que content)
    rest = [(b, v) for b, v in chain if v and b != win_source]
    sim_branch, sim_name = rest[0] if rest else (_NAME_NONE, '')
    role = _role_of(kind, a)
    name_value = winner[1]
    agreement = None
    if name_value:
        from . import a11ylocate
        try:
            loc = a11ylocate.locate(html_text, name_value)
            agreement = bool(loc.get('matches'))
        except Exception:  # noqa: BLE001
            agreement = None
    return {
        'format': 'a11y-why/1',
        'found': True,
        'element': {'tag': (kind.split(':')[0] if not kind.startswith('role:') else ''),
                    'path': p.element_path(a),
                    'kind': kind, 'family': family, 'id': a.get('id') or None,
                    'anchor': _stable_anchor(a)},
        'role': role,
        'name': {
            'value': name_value,
            'source': win_source,
            'steps': [{'branch': b,
                       'value': v,
                       'refs': _labelledby_steps(a, p) if b == 'aria-labelledby' and v else []}
                      for b, v in chain if v or b == win_source],
            'ignored': ignored,
            'simulated_without_winner': {
                'source': sim_branch,
                'value': sim_name,
                'note': ('what would name the element if the winning author '
                         'branch were removed; empty means nothing else names it'),
            },
        },
        'agreement': {'locate_match': agreement},
        'review_only': True,
        'basis': ('accname branch order exactly as the static pass computes '
                  'it; CSS-generated text is only visible to the rendered pass'),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description='Accessibility inspector: why this name and role?')
    ap.add_argument('--file', required=True, help='HTML file to inspect')
    ap.add_argument('--query', help='accessible name / visible text / id substring')
    ap.add_argument('--id', dest='elem_id', help='match by the element id attribute')
    ap.add_argument('--path', help='match by the engine path of the finding')
    a = ap.parse_args(argv)
    if not (a.elem_id or a.query or a.path):
        ap.error('use --query, --id or --path')
    out = explain(open(a.file, encoding='utf-8', errors='replace').read(),
                  ident=(a.elem_id or a.query), by_id=bool(a.elem_id), path=a.path)
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    print()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
