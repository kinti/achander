#!/usr/bin/env python3
"""W3C Nu Html Checker integration — the W3C's own parser as a toolkit mode.

validar_url / validar_html call the public Nu validator
(https://validator.w3.org/nu/) REST API and map its messages to toolkit
findings. PRIVACY: validar_html POSTs the document content to the W3C
service; validar_url only shares the URL (same as a11y_audit_url).
Self-hosting (docker ghcr.io/validator/validator) is supported via
base_url for sensitive content.

CLI:
  a11yvalidate.py --url https://example.com
  a11yvalidate.py --file page.html
"""

import argparse
import json
import sys
import urllib.parse
import urllib.request

from .a11yaudit import compute_score

BASE = 'https://validator.w3.org/nu/'


def _ua():
    # lazy: server importa este módulo arriba; la versión vive en un solo
    # sitio (antes: UA hardcodeado dos majors atrás)
    from .server import VERSION
    return f'a11y-toolkit/{VERSION} (WCAG audit; github.com/kinti/achander)'


def _criterion_for(message):
    m = message.lower()
    if 'alt' in m and 'img' in m:
        return '1.1.1'
    if 'lang' in m and ('html' in m or 'language' in m):
        return '3.1.1'
    if 'role' in m and ('bad value' in m or 'must not' in m):
        return '4.1.2'
    return None


def _call(data=None, url=None, timeout=60, base_url=None):
    # P1-1 (auditoría 24-dic segunda): la MISMA frontera que _fetch —
    # urlopen directo ignoraba el esquema, el flag del operador y la
    # guardia de redirecciones, y el endpoint se podía apuntar a
    # loopback/red interna con A11Y_FORBID_PRIVATE_ORIGIN=1 activo.
    from urllib.parse import urlsplit
    from .a11yaudit import (_OPENER, _FetchError, _forbid_private,
                            _redirect_to_private)
    target = (base_url or BASE).rstrip('/') + '/'
    if url:
        target += '?' + urllib.parse.urlencode({'doc': url, 'out': 'json'})
        req = urllib.request.Request(target, headers={'User-Agent': _ua()})
    else:
        target += '?out=json'
        req = urllib.request.Request(target, data=data.encode('utf-8'),
                                     headers={'User-Agent': _ua(),
                                              'Content-Type': 'text/html; charset=utf-8'},
                                     method='POST')
    if urlsplit(target).scheme not in ('http', 'https'):
        raise _FetchError('err_scheme_blocked',
                          detail=f'{urlsplit(target).scheme or target[:24]!r} (http/https only)')
    if _forbid_private() and _redirect_to_private(target):
        raise _FetchError('err_origin_blocked', url=target[:96])
    # tope de respuesta (20 MB): el validador devuelve JSON, jamás un río
    with _OPENER.open(req, timeout=timeout) as r:
        return json.loads(r.read(20_000_000 + 1).decode('utf-8', errors='replace'))


def _process(resp, origin, lang='en'):
    findings = []
    for m in resp.get('messages', []):
        kind = m.get('type', 'info')
        if kind == 'info':
            continue
        crit = _criterion_for(m.get('message', ''))
        findings.append({
            'severity': 'medium' if kind == 'error' else 'low',
            'criterion': crit or 'HTML validity (W3C Nu)',
            'signal': 'html_invalid',
            'issue': (m.get('message', '') or '')[:220],
            # A-04: pt-BR ya no cae al español
            'remediation': ('Fix the HTML error reported by the W3C validator' if lang == 'en'
                            else 'Corrija o erro HTML relatado pelo validador W3C' if lang == 'pt-BR'
                            else 'Corrige el error HTML reportado por el validador W3C'),
            'line': m.get('lastLine'),
        })
    order = {'high': 0, 'medium': 1, 'low': 2}
    findings.sort(key=lambda h: order[h['severity']])
    from .server import VERSION as _version
    return {
        'url': origin,
        'mode': 'w3c-nu',
        'engine': 'achander',
        'engine_version': _version,
        'score': compute_score(findings),
        'summary': {s_: sum(1 for h in findings if h['severity'] == s_)
                    for s_ in ('high', 'medium', 'low')},
        'findings': findings,
        'notice': _NOTICE.get(lang, _NOTICE['en']),
    }


_NOTICE = {
    'es': ('Informe del validador Nu del W3C (validator.w3.org/nu). Complementa las '
           'auditorías del toolkit con la vista del parser del W3C: doctype, '
           'codificación, validez estructural. La validez HTML no es WCAG por sí '
           'misma; los criterios mapeados donde se solapan van etiquetados.'),
    'en': ('Report from the W3C Nu validator (validator.w3.org/nu). Complements the '
           'toolkit audits with the W3C parser view: doctype, encoding, structural '
           'validity. HTML validity is not WCAG by itself; mapped criteria where they '
           'overlap are labeled.'),
    'pt-BR': ('Relatório do validador Nu do W3C (validator.w3.org/nu). Complementa as '
              'auditorias do toolkit com a visão do parser do W3C: doctype, '
              'codificação, validade estrutural. Validade HTML não é WCAG por si '
              'só; os critérios mapeados onde se sobrepõem vêm etiquetados.'),
}


def validate_url(url, timeout=60, lang='en', base_url=None):
    from .a11yaudit import _FetchError
    try:
        resp = _call(url=url, timeout=timeout, base_url=base_url)
    except _FetchError as failure:
        # P1-1: la frontera habla el idioma del dominio, no una traza
        return {'error': failure.message(lang), 'mode': 'w3c-nu', 'url': url}
    return _process(resp, url, lang)


def validate_html(html_text, timeout=60, lang='en', base_url=None):
    from .a11yaudit import _FetchError
    try:
        resp = _call(data=html_text, timeout=timeout, base_url=base_url)
    except _FetchError as failure:
        return {'error': failure.message(lang), 'mode': 'w3c-nu', 'url': '(html posted)'}
    return _process(resp, '(html posted)', lang)


def main(argv):
    ap = argparse.ArgumentParser(description='W3C Nu validator integration')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--url')
    g.add_argument('--file')
    from .a11yi18n import available as _locales   # F06: los packs presentes,
    ap.add_argument('--lang', default='en', choices=_locales())  # no una lista fija
    ap.add_argument('--self-hosted', help='base URL of a self-hosted vnu instance')
    a = ap.parse_args(argv)
    try:
        if a.url:
            res = validate_url(a.url, lang=a.lang, base_url=a.self_hosted)
        else:
            with open(a.file, encoding='utf-8', errors='replace') as f:
                res = validate_html(f.read(), lang=a.lang, base_url=a.self_hosted)
    except Exception as e:  # noqa: BLE001
        print(json.dumps({'error': f'validator call failed: {e}'}))
        return 1
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
