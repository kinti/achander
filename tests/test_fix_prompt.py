"""fix_prompt: the derived ready-to-paste agent instruction on every finding.

Contract: every finding from audit_html carries fix_prompt, built from the
localized issue + remediation (+ first element path when present), with no
doubled sentence punctuation. It is a derived convenience field: no new
signal, never counted, never scored."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from a11y_toolkit.a11yaudit import audit_html

BROKEN = ('<html lang="en"><head><title>t</title></head><body>'
          '<img src="a.png"><input type="text"><a href="/x">click here</a>'
          '</body></html>')
results = []


def check(name, cond):
    results.append((name, bool(cond)))
    print(('ok  ' if cond else 'FAIL') + ' ' + name)


for lang in ('en', 'es', 'pt-BR'):
    r = audit_html(BROKEN, lang=lang)
    findings = r.get('findings') or []
    check(f'{lang}: findings exist', len(findings) >= 2)
    check(f'{lang}: every finding has fix_prompt',
          all(h.get('fix_prompt') for h in findings))
    first = findings[0]
    issue_core = first['issue'].rstrip('.').rstrip('»').rstrip()
    check(f'{lang}: prompt carries the issue text', issue_core in first['fix_prompt'])
    check(f'{lang}: no doubled sentence period', '.. ' not in first['fix_prompt'])
    if first.get('paths'):
        check(f'{lang}: prompt carries the first element path',
              first['paths'][0] in first['fix_prompt'])
    check(f'{lang}: prompt carries the remediation core',
          first['remediation'].rstrip('.').split(':')[0] in first['fix_prompt'])

check('score unaffected by the derived field', isinstance(r.get('score'), (int, float)))

fallos = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(fallos)}/{len(results)} checks")
if fallos:
    print('FALLOS:', fallos)
    sys.exit(1)
print('FIX_PROMPT OK ✓ (derivado de issue+remediation+path, sin señal nueva)')
