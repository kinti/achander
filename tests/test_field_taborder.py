#!/usr/bin/env python3
"""Campos de formulario fuera del orden de Tab (hueco del panel MS, 24-dic).

Condiciones reproducidas del panel de microsoft/a11y-llm-eval antes de tocar
código (el pase estático Y el renderizado salían silenciosos sobre el fixture
fail-not-focusable):
  1. campos visibles y habilitados con tabindex="-1": el paseo de Tab completo
     nunca cae en ellos — medium 2.1.1;
  2. pregunta sin nota: texto de ayuda inmediatamente después de un campo sin
     aria-describedby.
Controles negativos: campos sin tabindex, pestañas inactivas de un patrón
roving (role=tab), input file oculto de teclado, control decorativo
aria-hidden, y el mismo texto de ayuda CON aria-describedby.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import playwright  # noqa: F401
except ImportError:
    print('SKIP test_field_taborder: Playwright no instalado')
    sys.exit(0)

from a11y_toolkit.a11ydom import audit_dom_url  # noqa: E402

PAGE = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>t</title>'
        '</head><body>{body}</body></html>')

EXCLUDED = PAGE.format(body='''
<form>
  <label for="a">Full Name</label>
  <input type="text" id="a" tabindex="-1">
  <label for="b">Email</label>
  <input type="email" id="b" tabindex="-1">
  <label for="c">Phone</label>
  <input type="tel" id="c" tabindex="-1">
  <button type="submit">Submit</button>
</form>''')

CONTROL = EXCLUDED.replace(' tabindex="-1"', '')

ROVING = PAGE.format(body='''
<div role="tablist">
  <button role="tab" id="t1" aria-selected="true">One</button>
  <button role="tab" id="t2" aria-selected="false" tabindex="-1">Two</button>
  <button role="tab" id="t3" aria-selected="false" tabindex="-1">Three</button>
</div>''')

FILE_ONLY = PAGE.format(body='''
<form>
  <input type="file" id="f" tabindex="-1">
  <button type="button">Pick a file</button>
</form>''')

DECOR = PAGE.format(body='''
<form>
  <label for="a">Full Name</label>
  <input type="text" id="a">
  <button type="button" aria-hidden="true" tabindex="-1">Decorative</button>
</form>''')

ONLY_EXCLUDED = PAGE.format(body='''
<form>
  <label for="a">Full Name</label>
  <input type="text" id="a" tabindex="-1">
  <label for="b">Email</label>
  <input type="email" id="b" tabindex="-1">
</form>''')

HELPER = PAGE.format(body='''
<form>
  <div class="form-field">
    <label for="email">Email Address</label>
    <input type="email" id="email" autocomplete="email">
    <p class="hint">Format: name@example.com</p>
  </div>
</form>''')

HELPER_OK = HELPER.replace(
    '<input type="email" id="email" autocomplete="email">',
    '<input type="email" id="email" autocomplete="email" aria-describedby="h1">'
).replace('<p class="hint">', '<p class="hint" id="h1">')

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


with tempfile.TemporaryDirectory(prefix='a11y-ftab-') as work:
    def aud(body, name):
        p = os.path.join(work, name + '.html')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(body)
        return 'file://' + p

    def find(report, signal):
        return [f for f in report.get('findings', []) if f['signal'] == signal]

    # 1. campos excluidos del Tab: medium 2.1.1 con los tres campos
    r = audit_dom_url(aud(EXCLUDED, 'excluded'), timeout=30, lang='en')
    sig = find(r, 'field_taborder_excluded')
    check('tabindex=-1 en campos: field_taborder_excluded (medium), n=3',
          sig and sig[0]['severity'] == 'medium' and sig[0].get('count') == 3,
          json.dumps(sig, ensure_ascii=False)[:300])
    check('la cobertura del paseo queda registrada',
          any(c['selector'] == 'field tab walk' for c in r.get('coverage', [])),
          json.dumps(r.get('coverage', []))[:300])

    # 2. control: los mismos campos alcanzables → silencio
    r = audit_dom_url(aud(CONTROL, 'control'), timeout=30, lang='en')
    check('campos sin tabindex: sin acusación',
          not find(r, 'field_taborder_excluded'),
          json.dumps([f['signal'] for f in r.get('findings', [])]))

    # 3. roving tabindex: pestañas inactivas → silencio
    r = audit_dom_url(aud(ROVING, 'roving'), timeout=30, lang='en')
    check('pestañas inactivas (roving): sin acusación',
          not find(r, 'field_taborder_excluded'),
          json.dumps([f['signal'] for f in r.get('findings', [])]))

    # 4. input file con tabindex=-1 → silencio (patrón legítimo)
    r = audit_dom_url(aud(FILE_ONLY, 'file'), timeout=30, lang='en')
    check('input file: sin acusación',
          not find(r, 'field_taborder_excluded'),
          json.dumps([f['signal'] for f in r.get('findings', [])]))

    # 5. botón decorativo aria-hidden → silencio
    r = audit_dom_url(aud(DECOR, 'decor'), timeout=30, lang='en')
    check('control decorativo aria-hidden: sin acusación',
          not find(r, 'field_taborder_excluded'),
          json.dumps([f['signal'] for f in r.get('findings', [])]))

    # 6. SOLO campos excluidos: el paseo cicla por body y los acusa igual
    r = audit_dom_url(aud(ONLY_EXCLUDED, 'only'), timeout=30, lang='en')
    sig = find(r, 'field_taborder_excluded')
    check('página sin otros tabbables: los campos siguen acusados (n=2)',
          sig and sig[0].get('count') == 2,
          json.dumps(sig, ensure_ascii=False)[:300])

    # 7. pregunta del helper sin nota
    base = audit_dom_url(aud(HELPER_OK, 'helper-ok'), timeout=30, lang='en')
    r = audit_dom_url(aud(HELPER, 'helper'), timeout=30, lang='en')
    prompts = r.get('review_prompts') or []
    kind = [p for p in prompts if p['kind'] == 'field_helper']
    check('texto pegado al campo sin atar: pregunta field_helper',
          kind and kind[0].get('question') and r.get('review_prompt_count') == 1,
          json.dumps(prompts, ensure_ascii=False)[:300])
    check('la pregunta NO mueve score ni findings',
          r.get('score') == base.get('score') and r.get('summary') == base.get('summary'),
          'score %s vs %s; summary %s vs %s' % (r.get('score'), base.get('score'),
                                                r.get('summary'), base.get('summary')))

    # 8. el mismo texto CON aria-describedby → sin pregunta
    check('helper atado con aria-describedby: sin pregunta',
          not [p for p in (base.get('review_prompts') or []) if p['kind'] == 'field_helper'],
          json.dumps(base.get('review_prompts'), ensure_ascii=False)[:300])

print('\nOK test_field_taborder: %d checks' % 9 if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
