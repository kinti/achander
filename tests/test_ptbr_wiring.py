#!/usr/bin/env python3
"""A-04 de la auditoría 24-dic: el pt-BR prometido, cableado de verdad.

Los nombres de criterio son los OFICIALES de la traducción AUTORIZADA del
W3C (WCAG22-pt-BR, Ceweb.br) — copiados exactos, sin normalización a
mano. Los packs que ya existían (audit, patterns, oraclerec) se consultan
con el idioma pedido; el fallback de idioma desconocido es INGLÉS, que es
lo que docs/i18n.md siempre prometió (antes: español en silencio).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from a11y_toolkit.a11yaudit import audit_html  # noqa: E402
from a11y_toolkit.a11ycrit import criterion  # noqa: E402

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


# 1. auditoría estática: criterio oficial pt-BR + issue del pack
f = audit_html('<img src="x.png">', lang='pt-BR')['findings'][0]
check('criterio oficial pt-BR (W3C autorizada)',
      f['criterion'] == '1.1.1 Conteúdo Não Textual', f['criterion'])
check('issue en portugués (pack existente consultado)',
      'imagem sem nome acessível' in f['issue'] and 'Em imagens' in f['remediation'], f['issue'][:80])

# 2. idioma desconocido: fallback INGLÉS documentado, no español
g = audit_html('<img src="x.png">', lang='xx')['findings'][0]
check('idioma desconocido → inglés', g['criterion'] == '1.1.1 Non-text Content',
      g['criterion'])

# 3. a11y_criterion en pt-BR: título oficial + cuerpo coherente (nunca
#    cuerpo español + nota inglesa)
r = criterion('2.4.11', lang='pt-BR')
check('a11y_criterion pt-BR: título oficial',
      r['criterion'] == '2.4.11 Foco não Obscurecido (Mínimo)', r['criterion'])
check('a11y_criterion pt-BR: cuerpo SIN español',
      'ocultado' not in str(r.get('requires', '')) + str(r.get('how_to_check', '')),
      str(r.get('requires'))[:90])

# 4. patterns: el pack pt-BR (30 claves) se consulta con el idioma pedido
from a11y_toolkit.a11ypatterns import _finding, _P  # noqa: E402
check('pack patterns pt-BR disponible', len(_P.get('pt-BR') or {}) >= 25,
      str(len(_P.get('pt-BR') or {})))
_finding(findings := [], 'pt-BR', 'medium', '2.1.1 Teclado',
         'pattern_dialog_esc_no_close')
check('pattern issue en portugués',
      bool(findings) and 'não fecha' in findings[0]['issue'],
      findings[0]['issue'][:90] if findings else '(sin hallazgo)')

# 5. oracle: la nota de error llega del pack pt-BR, no en inglés
from a11y_toolkit.a11yoracle import oracle, _OR  # noqa: E402
check('pack oraclerec pt-BR disponible', len(_OR.get('pt-BR') or {}) >= 10,
      str(len(_OR.get('pt-BR') or {})))
no_q = oracle({'sin': 'preguntas'}, [], lang='pt-BR')
_note_txt = str(no_q.get('note') or no_q.get('error') or '')
check('oracle pt-BR: nota del pack (no en inglés)',
      bool(_note_txt) and 'questions' not in _note_txt.lower(), _note_txt[:90])

# 6. validate: la remediación pt-BR ya no cae al español
from a11y_toolkit.a11yvalidate import _process  # noqa: E402
_find = _process({'messages': [{'type': 'error', 'message': 'Element “img”…',
                                'lastLine': 3}]},
                 '(test)', lang='pt-BR')
_rem = str(_find.get('findings'))
check('validate pt-BR: remediación en portugués', 'validador W3C' in _rem, _rem[:120])
check('validate pt-BR: sin español', 'Corrige el error' not in _rem, _rem[:120])

# P3-2 (auditoría 24-dic segunda): el notice también es pt-BR (antes caía al
# inglés porque _NOTICE solo tenía es/en) y el informe lleva procedencia
import inspect as _insp  # noqa: E402
from a11y_toolkit import a11yvalidate as _val  # noqa: E402
check('validate _NOTICE tiene pt-BR', 'pt-BR' in _val._NOTICE and 'Relatório' in _val._NOTICE['pt-BR'])
check('validate _process estampa engine + engine_version',
      "'engine': 'achander'" in _insp.getsource(_val._process))

print('\nOK test_ptbr_wiring' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
