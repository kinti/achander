#!/usr/bin/env python3
"""M-07 de la auditoría 24-dic: el comando REPRODUCIBLE del corpus
funciona con el artefacto publicado.

El README documentaba `corpus evaluate --submission corpus/results/
reference.json`, pero reference.json es el INFORME de evaluación, no una
submission: el comando fallaba con el propio artefacto publicado. Ahora
se publica también `reference-submission.jsonl` (la submission real que
el motor generó, aditiva: la medida histórica reference.json no se
reescribe) y el comando documentado pasa. El texto sellado del README
se corrige en el GENERADOR (la próxima versión sellada del corpus lo
recoge; reescribir el README sellado rompería verify).
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CORPUS = os.path.join(ROOT, 'corpus')
SUB = os.path.join(CORPUS, 'results', 'reference-submission.jsonl')

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


# 1. el artefacto existe y es una submission de verdad (JSONL por caso)
check('reference-submission.jsonl publicado', os.path.exists(SUB), SUB)
if os.path.exists(SUB):
    lines = [l for l in open(SUB, encoding='utf-8') if l.strip()]
    ok_shape = bool(lines)
    for l in lines[:5]:
        obj = json.loads(l)
        if 'case_id' not in obj or 'criteria_found' not in obj:
            ok_shape = False
    check('la submission es JSONL {case_id, criteria_found}', ok_shape,
          lines[0][:120] if lines else '(vacío)')

# 2. el comando documentado funciona sobre el artefacto publicado
r = subprocess.run([sys.executable, '-m', 'a11y_toolkit.a11y', 'corpus', 'evaluate',
                    '--submission', SUB, CORPUS],
                   capture_output=True, text=True, cwd=ROOT,
                   env={**os.environ, 'PYTHONPATH': ROOT})
try:
    doc = json.loads(r.stdout)
except Exception:
    doc = {}
check('corpus evaluate sobre la submission: rc 0', r.returncode == 0,
      'rc=%r err=%r' % (r.returncode, r.stderr[-160:]))
check('kill_rate 1.0, sin incompleto, 0 falsos positivos',
      doc.get('kill_rate') == 1.0 and doc.get('incomplete') is False
      and doc.get('false_positives') == [],
      str({k: doc.get(k) for k in ('kill_rate', 'incomplete')})[:160])

# 3. el corpus sellado sigue verificando (el artefacto nuevo es aditivo)
v = subprocess.run([sys.executable, '-m', 'a11y_toolkit.a11y', 'corpus', 'verify', CORPUS],
                   capture_output=True, text=True, cwd=ROOT,
                   env={**os.environ, 'PYTHONPATH': ROOT})
check('corpus verify sigue verde con el artefacto nuevo',
      r'"ok": true' in v.stdout, v.stdout[:160])

# 4. el generador de textos ya no cita un sello inexistente
src = open(os.path.join(ROOT, 'a11y_toolkit', 'a11ycorpus.py'), encoding='utf-8').read()
check('el generador describe el sello real (sha256 del manifiesto)',
      'MANIFEST.json.sha256' not in src,
      'sigue citando MANIFEST.json.sha256')

print('\nOK test_corpus_reference' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
