#!/usr/bin/env python3
"""Accessibility regression diff between builds — catch regressions before production.

Two commands:

  snapshot   Capture a URL: interactive elements (tag, role, accessible name,
             href) in DOM order + the REAL tab order + the computed
             accessibility tree. Requires Playwright.

  diff       Compare two snapshots: added/removed/renamed interactives,
             focus-order and accessibility-tree changes.

Usage:
  a11ydiff.py snapshot https://jquin.net --out before.json
  # …deploy…
  a11ydiff.py snapshot https://jquin.net --out after.json
  a11ydiff.py diff before.json after.json     # exit 0 ok / 1 incomplete / 2 regressions
"""

import argparse
import json
import sys
from datetime import datetime, timezone

from .a11ydom import _CHAIN, check_browser_launch

_SIGNATURE = r'''
  const sig = el => {
    const link = el.closest ? el.closest('a[href]') : null;
    let name = el.getAttribute('aria-label') || (el.innerText || '')
      .replace(/\s+/g,' ').trim() || el.getAttribute('title') ||
      (el.tagName==='INPUT' && ['submit','button','reset'].includes(el.type)
        ? el.value : '') || '';
    return el.id ? '#'+el.id : el.tagName.toLowerCase()+':'+name.slice(0,60).toLowerCase()+
      (link ? ':'+link.getAttribute('href') : '');
  };
'''

COLLECTOR = r'''() => {
  const sel = 'a[href], button, input, select, textarea, summary, [tabindex], ' +
              '[contenteditable], video[controls], audio[controls]';
  const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  /*__SIGNATURE__*/
  // Iterative, shadow-including preorder. The prefix disambiguates ids
  // local to separate open roots, just like the keyboard signature.
  const stack = [[document.documentElement, '']], nodes = [];
  while (stack.length) {
    const [el, prefix] = stack.pop();
    if (el.matches(sel) && visible(el)) nodes.push([el, prefix]);
    const pushChildren = (root, path) => {
      for (let c = root.lastElementChild; c; c = c.previousElementSibling)
        stack.push([c, path]);
    };
    pushChildren(el, prefix);
    if (el.shadowRoot) pushChildren(el.shadowRoot, prefix + sig(el) + '→');
  }
  return nodes.map(([el, prefix], i) => {
    let name = el.getAttribute('aria-label') || '';
    if (!name && el.labels && el.labels[0]) name = el.labels[0].innerText;
    if (!name) name = el.getAttribute('title') || '';
    if (!name && el.tagName === 'INPUT' && ['submit', 'button', 'reset'].includes(el.type))
      name = el.value || '';
    if (!name) name = (el.innerText || '').replace(/\s+/g, ' ').trim();
    if (!name) name = el.getAttribute('alt') || '';
    const link = el.closest('a[href]');
    return {
      key: prefix + (el.id ? '#' + el.id
                 : el.tagName.toLowerCase() + ':' + name.slice(0, 60).toLowerCase() +
                   (link ? ':' + link.getAttribute('href') : '')),
      tag: el.tagName.toLowerCase(),
      id: el.id || null,
      declared_role: el.getAttribute('role'),
      role: el.getAttribute('role') || el.tagName.toLowerCase(),
      name: name.trim().slice(0, 90),
      href: link ? link.getAttribute('href') : null,
      dom: i,
    };
  });
}'''.replace('/*__SIGNATURE__*/', _SIGNATURE)


# Exact channel selection is essential here. Falling back would compare
# Chromium against itself under different names.
_LAUNCHERS = dict(_CHAIN)


# firma estable del elemento enfocado — la MISMA doctrina de claves que el
# snapshot (#id o tag:nombre:href); compartida con a11ytrace.
# PRIVACIDAD (revisión externa 2026-11-22): JAMÁS el value de campos
# editables — input.value llevaba al JSON exportado (snapshot/trace/engines)
# lo que la persona hubiera tecleado, contraseñas incluidas. Solo inputs-botón
# (submit/button/reset), cuyo value es el rótulo estático de la página — la
# misma regla que ya seguía el COLLECTOR.
# FOCO PROFUNDO: document.activeElement es el HOST cuando el foco vive en un
# shadow root abierto — la firma baja por la cadena de shadowRoot.activeElement
# para nombrar la parada REAL (revisión externa 12-dic: dos botones internos
# quedaban como «#host» y el recorrido daba por cerrado el ciclo). Un id
# interno solo es único DENTRO de su raíz: la firma compuesta anfitrión→hijo
# no colisiona entre raíces.
FOCUS_KEY_JS = r'''() => {
  /*__SIGNATURE__*/
  let el = document.activeElement;
  if (!el || el === document.body) return null;
  const parts = [sig(el)];
  while (el.shadowRoot && el.shadowRoot.activeElement) {
    el = el.shadowRoot.activeElement;
    parts.push(sig(el));
  }
  return parts.length > 1 ? parts.join('→') : parts[0];
}'''.replace('/*__SIGNATURE__*/', _SIGNATURE)

# One browser handle owns the identity map. No page attributes to overwrite
# or clean up, and no editable values enter the exported signature.
_WALK_STEP_JS = r'''state => {
  const key = (/*__FOCUS_KEY__*/)();
  if (key === null) return null;
  let el = document.activeElement;
  while (el.shadowRoot && el.shadowRoot.activeElement) el = el.shadowRoot.activeElement;
  if (!state.ids.has(el)) state.ids.set(el, ++state.count);
  return [state.ids.get(el), key];
}'''.replace('/*__FOCUS_KEY__*/', FOCUS_KEY_JS)


def _walk_focus(page, cap):
    """Stop only at the document boundary, a verified wrap, or a declared limit."""
    state = page.evaluate_handle('() => ({ids: new WeakMap(), count: 0})')
    order = []
    first = previous = None
    ambiguous = False
    try:
        for _ in range(cap + 1):
            page.keyboard.press('Tab')
            step = page.evaluate(_WALK_STEP_JS, state)
            if step is None:
                break
            identity, key = step
            if identity == previous:
                # CSS scroll buttons can all expose the same origin node.
                ambiguous = True
                continue
            if identity == first:
                break
            if first is None:
                first = identity
            previous = identity
            if len(order) == cap:
                return order, 'identity-incomplete' if ambiguous else 'limit-incomplete'
            order.append(key)
        else:
            return order, 'identity-incomplete' if ambiguous else 'limit-incomplete'
    finally:
        state.dispose()
    return order, 'identity-incomplete' if ambiguous else 'complete'


def snapshot(url, output=None, auth_state=None, engine='chromium'):
    """Captura una URL. Con salida=None devuelve los datos sin escribir fichero.
    engine: chromium (default), firefox, webkit, chrome, msedge — la misma
    captura en otro motor es la materia prima de la matriz cross-engine."""
    if engine not in _LAUNCHERS:
        raise ValueError(f'unknown engine: {engine}')
    from playwright.sync_api import sync_playwright
    check_browser_launch()
    # The browser pool leaves its own loop as this thread's «running loop»
    # after a11y_audit_dom and friends; opened on top of it, this second sync
    # session died with «Playwright Sync API inside the asyncio loop».
    # Detach the pool loop first, re-attach it when this session is over.
    from .a11ydom import _OwnSyncSession
    with _OwnSyncSession(), sync_playwright() as p:
        nav = _LAUNCHERS[engine](p)
        version = nav.version
        ctx = nav.new_context(storage_state=auth_state) if auth_state else nav
        page = ctx.new_page() if auth_state else nav.new_page()
        from .a11ydom import _NavigationHTTPError, _load_page
        try:
            _load_page(page, url, timeout=45000, wait_until='networkidle')
        except _NavigationHTTPError as error:
            nav.close()
            return error.report()
        elements = page.evaluate(COLLECTOR)

        # Árbol de accesibilidad REAL (roles/nombres computados, lo que anuncia
        # un lector de pantalla). Playwright ≥1.49; si no está, se omite.
        tree = None
        try:
            tree = page.locator('body').aria_snapshot()
            if len(tree) > 60_000:
                tree = tree[:60_000] + '\n… (truncado)'
        except Exception:  # noqa: BLE001
            tree = None

        order, coverage = _walk_focus(page, min(10000, len(elements) * 2 + 10))
        nav.close()

    data = {'url': url, 'ts': datetime.now(timezone.utc).isoformat(),
             'browser': engine, 'browser_version': version,
             'elements': elements, 'focus_order': order,
             'focus_coverage': coverage}
    if tree is not None:
        data['accessibility_tree'] = tree
    if output:
        with open(output, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    return data


_NOTE = {
    'es': ('Elementos sin id se casan por tag+nombre+href: renombrar produce '
           'eliminado+añadido, no un diff fino. Usa ids estables para trazabilidad.'),
    'en': ('Elements without ids are matched by tag+name+href: renaming shows as '
           'removed+added, not a fine-grained diff. Use stable ids for traceability.'),
}


# ── diff semántico del árbol de accesibilidad ────────────────────────────────
# El aria_snapshot de Playwright serializa rol, nombre y estados con la
# indentación como profundidad. Compararlo por LÍNEAS crudas pierde cambios
# (el mismo nodo desplazado) y fabrica ruido (una línea distinta no dice QUÉ
# cambió). Aquí se destila a nodos y se compara semántica: pares emparejados
# por subsecuencia común (rol+profundidad, como el diferencial Ladybird)
# comparan nombre y estados; lo sin par es añadido o eliminado, jamás un
# acierto (doctrina del panel paired). Informe del fundador, 1-ene-2027.
import re as _re

_SNAP_LINE = _re.compile(r'^( *)- (\S+)(?: "((?:[^"\\]|\\.)*)")?(?: \[([^\]]*)\])?$')
_SNAP_TEXT = _re.compile(r'^( *)- text: (.+?)\s*$')


def _parse_aria_snapshot(text):
    """[{'role','name','states','depth'}] en orden de documento. Los nodos de
    texto de Playwright van sin comillas («- text: Hola») y su CONTENIDO es
    semántica: entra como nombre. Las líneas que no casan (marcador de
    recorte, formatos futuros) se saltan, no se adivinan."""
    out = []
    for line in text.splitlines():
        m = _SNAP_TEXT.match(line)
        if m:
            out.append({'role': 'text', 'name': m.group(2),
                        'states': (), 'depth': len(m.group(1)) // 2})
            continue
        m = _SNAP_LINE.match(line)
        if not m:
            continue
        indent, role, name, states = m.groups()
        out.append({'role': role, 'name': name or '',
                    'states': tuple(s.strip() for s in states.split(',') if s.strip())
                    if states else (), 'depth': len(indent) // 2})
    return out


def _semantic_tree_diff(text_a, text_b):
    """Clasifica los cambios semánticos entre dos aria_snapshots."""
    import difflib
    a = _parse_aria_snapshot(text_a)
    b = _parse_aria_snapshot(text_b)
    sm = difflib.SequenceMatcher(a=[(n['role'], n['depth']) for n in a],
                                 b=[(n['role'], n['depth']) for n in b],
                                 autojunk=False)
    changes, used_a, used_b = [], set(), set()
    for block in sm.get_matching_blocks():
        for k in range(block.size):
            i, j = block.a + k, block.b + k
            used_a.add(i)
            used_b.add(j)
            na, nb = a[i], b[j]
            if na['name'] != nb['name']:
                changes.append({'kind': 'renamed', 'role': na['role'],
                                'depth': na['depth'],
                                'before': na['name'], 'after': nb['name']})
            elif na['states'] != nb['states']:
                changes.append({'kind': 'state_changed', 'role': na['role'],
                                'name': na['name'], 'depth': na['depth'],
                                'before': ','.join(na['states']) or '(none)',
                                'after': ','.join(nb['states']) or '(none)'})
    for i, n in enumerate(a):
        if i not in used_a:
            changes.append({'kind': 'removed', 'role': n['role'],
                            'name': n['name'], 'depth': n['depth']})
    for j, n in enumerate(b):
        if j not in used_b:
            changes.append({'kind': 'added', 'role': n['role'],
                            'name': n['name'], 'depth': n['depth']})
    return {'changes': changes[:60],
            'counts': {k: sum(1 for c in changes if c['kind'] == k)
                       for k in ('added', 'removed', 'renamed', 'state_changed')}}


def snapshot_from_tree(tree, url='(tree)'):
    """Captura mínima a partir de un aria_snapshot: materia prima del diff
    cuando solo se tiene el árbol (tests, capturas archivadas)."""
    return {'url': url, 'ts': '', 'browser': 'chromium', 'browser_version': '',
            'elements': [], 'focus_order': [], 'focus_coverage': 'complete',
            'accessibility_tree': tree}


def transcript_diff(a, b):
    """Joya 3 (oro-extra 3): ¿un cambio de DOM alteró lo que se OYE? Difiere
    dos transcripts estructurados (los `steps` de sr_transcript) por secuencia:
    los pasos emparejados con nombre distinto son un cambio de anuncio, los no
    emparejados añadidos/eliminados de la lectura. Los End cierran contenedores
    y no se difieren por separado: su momento lo decide el Start que los abre."""
    import difflib
    from a11y_toolkit.a11ydom import sr_steps

    def norm(steps):
        # la firma del paso: qué oiría un lector y de qué tipo de parada va
        return [(s.get('type'), s.get('role', ''), s.get('name', s.get('text', '')))
                for s in steps if s.get('type') != 'End']

    sa = norm(a.get('steps') or sr_steps(a.get('arbol_raw', ''))['steps'])
    sb = norm(b.get('steps') or sr_steps(b.get('arbol_raw', ''))['steps'])
    changed, added, removed = [], [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
            a=sa, b=sb, autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        if (i2 - i1) == (j2 - j1) == 1:
            changed.append({'before': dict(zip(('type', 'role', 'name'), sa[i1])),
                            'after': dict(zip(('type', 'role', 'name'), sb[j1]))})
            continue
        removed += [dict(zip(('type', 'role', 'name'), s)) for s in sa[i1:i2]]
        added += [dict(zip(('type', 'role', 'name'), s)) for s in sb[j1:j2]]
    return {'heard_changed': bool(changed or added or removed),
            'changed': changed[:60], 'added': added[:60], 'removed': removed[:60],
            'counts': {'changed': len(changed), 'added': len(added),
                       'removed': len(removed)}}


def diff(a, b, lang='en'):
    for capture in (a, b):
        if 'error' in capture:
            return {**capture, 'ok': False}
    # multiset por firma: dos controles con el MISMO nombre (Edit por fila,
    # botones-icono sin name) son dos elementos — un dict por clave los
    # colapsaba y el diff decía «sin cambios» ante una duplicación
    from collections import Counter
    ca = Counter(x['key'] for x in a['elements'])
    cb = Counter(x['key'] for x in b['elements'])
    aniadidos = sorted((cb - ca).elements())
    removed = sorted((ca - cb).elements())
    ea = {x['key']: x for x in a['elements']}
    eb = {x['key']: x for x in b['elements']}
    renamed = []
    for k in set(ea) & set(eb):
        if ea[k]['name'] != eb[k]['name']:
            renamed.append({'key': k, 'before': ea[k]['name'], 'after': eb[k]['name']})

    # Compare observed role strings as multisets. These are not computed AX roles.
    def roles(items):
        groups = {}
        for item in items:
            role = item.get('role')
            if isinstance(role, str):
                groups.setdefault(item['key'], []).append(role.strip().lower())
        return groups

    left, right = roles(a['elements']), roles(b['elements'])
    role_changes = [{'key': key, 'before': sorted(left[key]), 'after': sorted(right[key])}
                    for key in sorted(left.keys() & right.keys())
                    if ca[key] == cb[key] and sorted(left[key]) != sorted(right[key])]
    oa, ob = a['focus_order'], b['focus_order']
    # conjuntos UNA vez (revisión externa 2026-11-22): rebuilds por parada
    # eran O(a·b) — 646 ms con 4.800 stops; ahora O(a+b) y el orden de las
    # listas resultantes se conserva igual (filtro sobre la lista original)
    sa, sb = set(oa), set(ob)
    common_a = [x for x in oa if x in sb]
    common_b = [x for x in ob if x in sa]
    focus_removed = [x for x in oa if x not in sb]   # perdió el Tab: regresión real
    focus_added = [x for x in ob if x not in sa]    # nuevo enfocable: cambio, no pérdida
    focus_changed = common_a != common_b
    first_divergence = next((i for i, (x, y) in enumerate(zip(common_a, common_b)) if x != y), None)

    # Árbol de accesibilidad: si ambos snapshots lo traen, detecta cambios en
    # roles/nombres/estados computados que la lista de interactivos no ve.
    # El veredicto lo da el diff SEMÁNTICO (pares emparejados por rol y
    # profundidad); las primeras líneas distintas se conservan como contexto
    # legible, pero ya no deciden nada (informe del fundador, 1-ene-2027).
    tree_changed = None
    tree_diff = None
    tree_semantic = None
    _ta = a.get('accessibility_tree', a.get('arbol_accesible'))   # clave vieja: compat
    _tb = b.get('accessibility_tree', b.get('arbol_accesible'))
    if _ta is not None and _tb is not None:
        la, lb = _ta.splitlines(), _tb.splitlines()
        tree_semantic = _semantic_tree_diff(_ta, _tb)
        tree_changed = bool(tree_semantic['changes'])
        if tree_changed:
            tree_diff = [f'- {la[i]}' for i in range(min(len(la), len(lb)))
                          if la[i] != lb[i]][:5]
            tree_diff += [f'+ {lb[i]}' for i in range(min(len(la), len(lb)))
                           if i < len(lb) and la[i] != lb[i]][:5]

    # perder un elemento del orden de foco ES la regresión que este diff
    # existe para cazar (p. ej. tabindex="-1" añadido al botón de pago):
    # el elemento sigue existiendo, pero ya no es alcanzable por teclado.
    ok = not (aniadidos or removed or renamed or role_changes or focus_changed
              or focus_removed or tree_changed)
    # captura con identidad de foco incompleta (controles generados por CSS
    # que comparten el elemento origen): las diferencias que SE ven siguen
    # siendo hallazgos, pero secuencias IGUALES no prueban igualdad real
    focus_inconclusive = any(c.get('focus_coverage', 'complete') != 'complete'
                             for c in (a, b))
    return {
        'ok': ok and not focus_inconclusive,
        **({'focus_inconclusive': True} if focus_inconclusive else {}),
        'summary': {
            'elements': {'before': len(a['elements']), 'after': len(b['elements'])},
            'added': len(aniadidos), 'removed': len(removed),
            'renamed': len(renamed),
            'focus_order_changed': focus_changed or bool(focus_removed),
        },
        'added': aniadidos, 'removed': removed, 'renamed': renamed, 'role_changes': role_changes,
        'focus': {'before': oa, 'after': ob, 'first_divergence': first_divergence,
                  'removed': focus_removed, 'added': focus_added,
                  'reordered': bool(focus_changed and not focus_removed and not focus_added)},
        'tree': {'changed': tree_changed, 'first_differences': tree_diff,
                 'semantic': tree_semantic},
        'note': _NOTE.get(lang, _NOTE['en']),
    }


def main(argv):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='cmd', required=True)
    s1 = sub.add_parser('snapshot')
    s1.add_argument('url')
    s1.add_argument('--out', default='snapshot.json')
    s2 = sub.add_parser('diff')
    s2.add_argument('a')
    s2.add_argument('b')
    a = p.parse_args(argv)

    if a.cmd == 'snapshot':
        try:
            d = snapshot(a.url, a.out)
        except ImportError:
            print(json.dumps({'error': 'Playwright not installed: pip install playwright && playwright install chromium'}))
            return 1
        if 'error' in d:
            print(json.dumps(d, ensure_ascii=False))
            return 1
        print(json.dumps({'url': d['url'], 'elements': len(d['elements']),
                          'focus_steps': len(d['focus_order']), 'focus_coverage': d['focus_coverage'],
                          'out': a.out},
                         ensure_ascii=False, indent=1))
        return 0
    def _load_snapshot(path, label):
        try:
            with open(path, encoding='utf-8') as f:
                return json.load(f)
        except OSError as e:
            print(json.dumps({'error': f'could not read {label}: {e}'}))
            return None
        except json.JSONDecodeError as e:
            print(json.dumps({'error': f'invalid JSON in {label}: {e}'}))
            return None

    ja = _load_snapshot(a.a, a.a)
    if ja is None:
        return 1
    jb = _load_snapshot(a.b, a.b)
    if jb is None:
        return 1
    verdict = diff(ja, jb)
    print(json.dumps(verdict, ensure_ascii=False, indent=1))
    if 'error' in verdict or verdict.get('focus_inconclusive'):
        return 1
    return 0 if verdict['ok'] else 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
