"""F01 (external review 2026-12-23): report language vs document language.

Contract: `lang` (CLI --lang, MCP lang) is the language of applied/not_applied
messages and NEVER writes <html lang>. `page_lang` (CLI --page-lang, MCP
page_lang) is the document language, set only when provided, only when the
page lacks a real lang. The default decides nothing: a Spanish page without
lang stays without lang unless someone explicitly asks for a page language.
Patch-set compat: params carry page_lang only when provided; legacy sets
without it replay exactly as before."""

import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from a11y_toolkit.a11yfix import autofix
from a11y_toolkit.a11ypatches import build, apply_patches

PY = sys.executable
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ES_PAGE = '<html><head><title>Hola</title></head><body><p>Texto en español</p></body></html>'
results = []


def check(name, cond):
    results.append((name, bool(cond)))
    print(('ok  ' if cond else 'FAIL') + ' ' + name)


# function level
r = autofix(ES_PAGE, lang='es')
check('default: no <html lang> injected on a Spanish page',
      'lang=' not in r['fixed_html'].split('<head>')[0])
r = autofix(ES_PAGE, lang='es', page_lang='pt-BR')
check('explicit page_lang sets the document language',
      '<html lang="pt-BR">' in r['fixed_html'])
check('messages stay in the report language (es)',
      any('añadido' in a['fix'] for a in r['applied'] if a['signal'] == 'lang_missing'))
r_en = autofix(ES_PAGE, lang='en', page_lang='pt-BR')
check('messages stay in the report language (en, never es)',
      any('added' in a['fix'] and 'añadido' not in a['fix']
          for a in r_en['applied'] if a['signal'] == 'lang_missing'))
r_bad = autofix(ES_PAGE, page_lang='es" onclick="evil')
check('invalid page_lang is a visible error, not silence',
      'error' in r_bad and 'onclick' not in r_bad.get('fixed_html', ''))
check('lang_missing signal recorded once',
      sum(1 for a in r['applied'] if a['signal'] == 'lang_missing') == 1)

# CLI level (fix)
tmp = tempfile.mkdtemp()
f = os.path.join(tmp, 'es.html')
open(f, 'w', encoding='utf-8').write(ES_PAGE)
o1 = os.path.join(tmp, 'fixed1.html')
rc = subprocess.run([PY, '-m', 'a11y_toolkit.a11y', 'fix', '--file', f, '-o', o1],
                    capture_output=True, text=True, cwd=ROOT)
out = json.loads(rc.stdout)
fixed1 = open(o1, encoding='utf-8').read()
check('CLI fix without --page-lang injects nothing', 'lang=' not in fixed1.split('<head>')[0])
o2 = os.path.join(tmp, 'fixed2.html')
rc = subprocess.run([PY, '-m', 'a11y_toolkit.a11y', 'fix', '--file', f, '--page-lang', 'es',
                     '-o', o2], capture_output=True, text=True, cwd=ROOT)
assert rc.returncode == 0, rc.stderr[-300:]
fixed2 = open(o2, encoding='utf-8').read()
check('CLI fix --page-lang injects once', fixed2.count('<html lang="es">') == 1)

# patches: build seals page_lang only when provided; verify replays it
res = build(ES_PAGE, lang='es')
ps = res['patch_set']
check('build without page_lang seals the old params shape',
      set(ps['params']) == {'lang', 'title', 'form_errors'})
check('old-shape set verifies reproduced', apply_patches(ES_PAGE, ps)['status'] == 'reproduced')
res = build(ES_PAGE, lang='es', page_lang='es')
ps2 = res['patch_set']
check('build with page_lang seals it',
      ps2['params'].get('page_lang') == 'es')
v = apply_patches(ES_PAGE, ps2)
check('set with page_lang verifies reproduced', v['status'] == 'reproduced')
check('verified fixed_html carries the page language',
      '<html lang="es">' in v.get('fixed_html', ''))
check('a set built with page_lang cannot verify without it (engine drift is honest)',
      apply_patches(ES_PAGE, dict(ps2, params={k: val for k, val in ps2['params'].items()
                                               if k != 'page_lang'}))['status'] == 'mismatch')

import shutil
shutil.rmtree(tmp, ignore_errors=True)

fallos = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(fallos)}/{len(results)} checks")
if fallos:
    print('FALLOS:', fallos)
    sys.exit(1)
print('PAGE_LANG OK ✓ (el default no decide idiomas; page_lang explícito y sellado)')
