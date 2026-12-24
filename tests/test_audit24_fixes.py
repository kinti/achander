#!/usr/bin/env python3
"""Pequeños de la auditoría 24-dic: M-08 (precommit cp1252) y M-10
(prompt fix-contrast pide `aa_suggestion`, no `sugerencia_aa`).
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


# M-10: el prompt pide la clave real que devuelve a11y_contrast_pair
from a11y_toolkit import server  # noqa: E402
try:
    prompt = server._prompt('fix-contrast', {'language': 'en'})
    prompt_en = prompt['messages'][0]['content']['text']
except Exception as exc:  # noqa: BLE001
    prompt_en = ''
    print('  (aviso) _prompt falló:', exc)
check('prompt fix-contrast: pide aa_suggestion (no sugerencia_aa)',
      'aa_suggestion' in prompt_en and 'sugerencia_aa' not in prompt_en,
      prompt_en[:200])
try:
    prompt_es = server._prompt('fix-contrast', {'language': 'es'})['messages'][0]['content']['text']
except Exception:  # noqa: BLE001
    prompt_es = ''
check('prompt fix-contrast es: pide aa_suggestion',
      'aa_suggestion' in prompt_es and 'sugerencia_aa' not in prompt_es,
      prompt_es[:200])

# M-08: precommit sobrevive a cp1252 (caracteres → en hallazgos)
with tempfile.TemporaryDirectory(prefix='a11y-pc-') as work:
    page = os.path.join(work, 'skips.html')
    with open(page, 'w', encoding='utf-8') as f:
        f.write('<html><body><h1>T</h1><h3>Deep</h3><p>x</p></body></html>')
    r = subprocess.run([sys.executable, '-m', 'a11y_toolkit.precommit',
                        page, '--fail-severity', 'low'],
                       capture_output=True, text=True,
                       env={**os.environ, 'PYTHONIOENCODING': 'cp1252'},
                       cwd=ROOT)
    check('precommit bajo cp1252: sin UnicodeEncodeError',
          'UnicodeEncodeError' not in (r.stderr or '') and r.returncode in (0, 1),
          'rc=%r err=%r' % (r.returncode, (r.stderr or '')[-200:]))

# B-07 (resto): os.replace(tmp, spath) machaca el modo restrictivo de un
# settings.json previo (0600 → 0644). El install debe conservar el modo
# del fichero que actualiza.
import stat as _stat  # noqa: E402
with tempfile.TemporaryDirectory(prefix='a11y-init-') as work:
    sdir = os.path.join(work, '.claude')
    os.makedirs(sdir)
    spath = os.path.join(sdir, 'settings.json')
    with open(spath, 'w', encoding='utf-8') as f:
        f.write('{"hooks": {"PreToolUse": []}}')
    os.chmod(spath, 0o600)
    from a11y_toolkit import a11yinit  # noqa: E402
    res = a11yinit.install_gate(work)
    mode = _stat.S_IMODE(os.stat(spath).st_mode)
    check('init conserva el modo restrictivo del settings.json previo',
          res.get('gate') == 'installed' and mode == 0o600,
          f"gate={res.get('gate')} mode={oct(mode)}")

print('\nOK test_audit24_fixes' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
