#!/usr/bin/env python3
"""a11y_patches — the sealed record of an autofix run: what changed, on what
page, reproducible or stale.

The doctrine this serves: fixing the ORIGINAL web is the client's job (their
agent, their CI, their credentials). The engine never touches the real web;
what it hands over is a patch-set — a versioned, sha-keyed artifact listing
the deterministic fixes that were applied to a copy, so anyone can repeat
them upstream and PROVE they did the right thing.

The honesty rules, same as everywhere:
  - A patch-set is keyed by the source page's SHA-256. Hand it a different
    page and it declares itself `stale` — patches never blind-apply.
  - `verify` re-runs the deterministic autofix and cross-checks: same engine,
    same page → the same fixes must reproduce, patch for patch. Anything else
    is reported as a mismatch, never silently accepted.
  - Fixes that autofix declined to apply travel in the set too (`not_applied`),
    so the record matches the run.

New a11y-patches/2 records include fixed_sha256 for the exact UTF-8 output.
The source and output digests support comparison against a trusted record.
They do not authenticate the publisher. Legacy /1 records verify only the
fix list, using build defaults if params are absent.

CLI:
  a11ytoolkit patches --file page.html -o patches.json          # build
  a11ytoolkit patches --file page.html --verify patches.json    # verify
"""

import argparse
import datetime
import hashlib
import json
import sys

from .a11yfix import autofix as _autofix, _PAGE_LANG_RE
from . import a11yi18n

FORMAT = 'a11y-patches/2'
LEGACY_FORMAT = 'a11y-patches/1'

T = a11yi18n.pair('patches')


def _t(lang, key):
    return T.get(lang, T['en']).get(key, key)


def _sha(text):
    return hashlib.sha256(text.encode('utf-8', 'replace')).hexdigest()


def build(html_text, lang=None, title=None, form_errors=True, page_lang=None):
    """Run the deterministic autofix once; return its sealed patch-set and
    the fixed html. The record is a fact about this run, not a promise."""
    from .server import VERSION   # lazy: server importa este módulo arriba
    res = _autofix(html_text, lang=lang, title=title, form_errors=form_errors, page_lang=page_lang)
    if res.get('error'):
        # `not_applied` del registro sellado nace de la auditoría que falló:
        # sellar uno incompleto sería enunciar un hecho falso
        return {'error': res['error']}
    patch_set = {
        'format': FORMAT,
        'fixed_sha256': _sha(res['fixed_html']),
        'source_sha256': _sha(html_text),
        'engine_version': VERSION,
        'created_at': datetime.datetime.now(
            datetime.timezone.utc).isoformat(timespec='seconds'),
        # params sellados: verify repite el autofix CON ESTOS argumentos
        'params': {'lang': lang, 'title': title, 'form_errors': form_errors,
                   **({'page_lang': page_lang} if page_lang is not None else {})},
        'count': len(res['applied']),
        'fixes': res['applied'],
        'not_applied': res['not_applied'],
    }
    return {'patch_set': patch_set, 'fixed_html': res['fixed_html'],
            'result': res}


def apply_patches(html_text, patch_set, lang='en'):
    """Verify-and-repeat: the patch-set is reproduced on the SAME page.

    Returns {'status': 'reproduced'|'stale'|'mismatch', ...}. `stale` means
    the page is not the one the set was built from (sha mismatch) — the set
    invalidates itself rather than blind-applying. `mismatch` means the same
    page no longer produces the same fixes (engine drift or tampered set)."""
    if not isinstance(patch_set, dict) or patch_set.get('format') not in (FORMAT, LEGACY_FORMAT):
        return {'status': 'mismatch', 'note': _t(lang, 'pat_bad_format')}
    sha = _sha(html_text)
    if sha != patch_set.get('source_sha256'):
        return {'status': 'stale', 'source_sha256': sha,
                'expected_sha256': patch_set.get('source_sha256'),
                'note': _t(lang, 'pat_stale')}
    legacy = patch_set['format'] == LEGACY_FORMAT
    params = patch_set.get('params', {} if legacy else None)
    if (not isinstance(params, dict)
            or (not legacy and not {'lang', 'title', 'form_errors'} <= set(params)
                                       <= {'lang', 'title', 'form_errors', 'page_lang'})
            or (legacy and 'fixed_sha256' in patch_set)
            or any(params.get(k) is not None and not isinstance(params[k], str)
                   for k in ('lang', 'title', 'page_lang'))
            or type(params.get('form_errors', True)) is not bool):
        return {'status': 'mismatch', 'note': _t(lang, 'pat_bad_format')}
    res = _autofix(html_text,
                   lang=params.get('lang'),
                   title=params.get('title'),
                   form_errors=params.get('form_errors', True),
                   page_lang=params.get('page_lang'))
    if (res.get('error') or res['applied'] != patch_set.get('fixes')
            or type(patch_set.get('count')) is not int or patch_set['count'] != len(res['applied'])
            or (not legacy and (patch_set.get('fixed_sha256') != _sha(res['fixed_html'])
                                or patch_set.get('not_applied') != res['not_applied']))):
        return {'status': 'mismatch', 'source_sha256': sha,
                'reproduced': res['applied'],
                'recorded': patch_set.get('fixes'),
                'note': _t(lang, 'pat_mismatch')}
    return {'status': 'reproduced', 'source_sha256': sha,
            'count': len(res['applied']), 'fixed_html': res['fixed_html'],
            'verification_scope': 'fixes' if legacy else 'fixed_html',
            'note': _t(lang, 'pat_legacy' if legacy else 'pat_reproduced')}


def main(argv):
    ap = argparse.ArgumentParser(
        description='Build or verify a sealed patch-set of deterministic fixes')
    ap.add_argument('html_file', nargs='?', help='the HTML file')
    ap.add_argument('--file', dest='html_opt', help='the HTML file (alt form)')
    ap.add_argument('-o', '--out', help='write the patch-set JSON here (build)')
    ap.add_argument('--verify', metavar='PATCHSET',
                    help='verify this patch-set against the HTML instead')
    ap.add_argument('--fixed', dest='fixed_out',
                    help='write the fixed html here (build)')
    ap.add_argument('--lang', default='en', choices=['es', 'en', 'pt-BR'],
                    help='language for applied/not_applied messages (en default)')
    ap.add_argument('--page-lang', dest='page_lang',
                    help='document language to set on <html> when the page lacks one (3.1.1); only if provided')
    a = ap.parse_args(argv)
    if a.verify and a.page_lang is not None:
        # F14: en verify la opción es mentira — solo se construye en build
        ap.error('--page-lang applies to build mode only (it is sealed into the patch set)')
    if not a.verify and a.page_lang and not _PAGE_LANG_RE.fullmatch(a.page_lang.strip()):
        ap.error(f"--page-lang must be a BCP-47 style tag (es, pt-BR, gl-ES): {a.page_lang[:32]!r}")
    path = a.html_file or a.html_opt
    if not path:
        ap.error('an HTML file is required (positional or --file)')
    try:
        with open(path, encoding='utf-8', newline='') as source:
            html_text = source.read()
    except (OSError, UnicodeDecodeError) as e:
        print(json.dumps({'error': f'could not read {path}: {e}'}))
        return 1
    if a.verify:
        try:
            patch_set = json.load(open(a.verify, encoding='utf-8'))
        except (OSError, UnicodeDecodeError) as e:
            print(json.dumps({'error': f'could not read {a.verify}: {e}'}))
            return 1
        except json.JSONDecodeError as e:
            print(json.dumps({'error': f'invalid JSON in {a.verify}: {e}'}))
            return 1
        res = apply_patches(html_text, patch_set, lang=a.lang)
        # JSON SIEMPRE válido: el fixed_html completo no se imprime (una
        # salida cortada a [:2000] partía escapes y dejaba JSON roto) —
        # quien quiera la copia arreglada usa --fixed
        out = {k: v for k, v in res.items() if k != 'fixed_html'}
        print(json.dumps(out, ensure_ascii=False, indent=1))
        if a.fixed_out and res.get('status') == 'reproduced':
            with open(a.fixed_out, 'w', encoding='utf-8', newline='') as f:
                f.write(res['fixed_html'])
        return {'reproduced': 0, 'mismatch': 1, 'stale': 2}[res['status']]
    res = build(html_text, lang=a.lang, page_lang=a.page_lang)
    if res.get('error'):
        # la auditoría que alimenta `not_applied` falló: nada se sella
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 1
    payload = json.dumps(res['patch_set'], ensure_ascii=False, indent=1)
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write(payload)
        print(json.dumps({'out': a.out, 'count': res['patch_set']['count'],
                          'source_sha256': res['patch_set']['source_sha256']},
                         ensure_ascii=False))
    else:
        print(payload)
    if a.fixed_out:
        with open(a.fixed_out, 'w', encoding='utf-8', newline='') as f:
            f.write(res['fixed_html'])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
