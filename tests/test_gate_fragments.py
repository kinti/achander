#!/usr/bin/env python3
"""A-02 de la auditoría 24-dic: el gate de escritura no trata fragmentos
como documentos completos.

Un `styles.css` nuevo NO se audita como HTML (no hay lang_missing ni
title_missing posibles), y un componente `.tsx`/`.jsx`/`.vue` nuevo se
audita en modo FRAGMENTO: las señales de documento completo (lang_missing,
title_missing, no_bypass, no_headings, no_h1, multi_h1, meta_refresh,
h1_not_first) no aplican; las señales de elemento sí (img_no_alt, etc.).
Coherente con `audit_changed` (CI), que nunca auditará esos ficheros.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from a11y_toolkit.a11ygate import verdict  # noqa: E402

DOC_SIGNALS = {'lang_missing', 'title_missing', 'no_bypass', 'no_headings',
               'no_h1', 'multi_h1', 'h1_not_first', 'meta_refresh'}

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


def signals(res):
    return [b.get('signal') for b in (res.get('blocked') or [])]

# 1. CSS nuevo: sin señales de documento, sin bloqueo
res = verdict(None, '.button { color: #777; background: #fff; }', '/tmp/styles.css')
check('css nuevo: sin señales de documento',
      not (set(signals(res)) & DOC_SIGNALS), str(signals(res)))
check('css nuevo: el guard permite guardar', res.get('decision') == 'allow',
      str(res.get('decision')))

# 2. TSX nuevo: modo fragmento — sin señales de documento
res = verdict(None, 'export const Card = () => <div className="card">hi</div>;',
              '/tmp/Card.tsx')
check('tsx nuevo: sin lang_missing/title_missing',
      not (set(signals(res)) & {'lang_missing', 'title_missing'}), str(signals(res)))
check('tsx nuevo: sin no_bypass/no_headings',
      not (set(signals(res)) & {'no_bypass', 'no_headings'}), str(signals(res)))

# 3. TSX con un problema de ELEMENTO sí se ve (img_no_alt es high → blocked)
res = verdict(None, 'export const A = () => <img src="x.png" />;', '/tmp/A.tsx')
check('tsx con img sin alt: la señal de elemento sigue viva',
      'img_no_alt' in signals(res), str(signals(res)))

# 4. control: un documento HTML nuevo SIN lang sigue bloqueándose
res = verdict(None, '<html><body><p>hi</p></body></html>', '/tmp/page.html')
check('html nuevo sin lang: sigue bloqueando (contrato intacto)',
      res.get('decision') == 'block' and 'lang_missing' in signals(res),
      str(res.get('decision')) + str(signals(res)))

print('\nOK test_gate_fragments' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
