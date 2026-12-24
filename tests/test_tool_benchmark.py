#!/usr/bin/env python3
"""Regresión contra el fixture público de accessibility.build (30 defectos
sembrados, sellado por sha256). Protege la medición publicada: 29/30 con la
rúbrica del estudio, los 30 elementos marcados y su punto ciego de 5
«ninguna herramienta los vio» automatizado 5/5. F23 (id duplicada) queda
protegida como NOTA BAJA: la doctrina de la casa es que 4.1.1 no existe en
WCAG 2.2 y jamás debe volver a emitirse como violación.

Sin espejo local (/tmp/accessibility-build o A11Y_ABUILD_DIR) se omite con
aviso, como los tests del corpus ACT. La señal de exigencia es
A11Y_ABUILD_REQUIRED, JAMÁS A11Y_REQUIRED_BROWSER: esa variable es
contrato del MOTOR (a11ydom la lee como canal obligatorio) y de los
carriles matriz de Playwright, que no tienen espejo (lección del tag
v5.85.0: exportarla aquí cascaron los tres carriles y el gate). El espejo
se reproduce con las 2 peticiones únicas de
`bench/tool_benchmark.py --download`; los ficheros NO viajan en el repo
(el estudio no declara licencia para redistribuirlos).
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# salto declarado (o fallo exigido) antes de lanzar navegador
carpeta = os.environ.get('A11Y_ABUILD_DIR', '/tmp/accessibility-build')
espejo = os.path.exists(os.path.join(carpeta, 'fixture.html'))
if not espejo:
    if os.environ.get('A11Y_ABUILD_REQUIRED'):
        raise SystemExit('FALLO: carril del benchmark sin espejo del fixture')
    print('tool benchmark: OMITIDO (sin espejo local; '
          'python3 bench/tool_benchmark.py --download lo reproduce en 2 peticiones)')
    sys.exit(0)
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as _pw:
        _exe = _pw.chromium.executable_path
except Exception as _exc:  # noqa: BLE001 — policy, not measurement
    if os.environ.get('A11Y_ABUILD_REQUIRED'):
        raise
    print(f'tool benchmark: OMITIDO (sin navegador: {_exc.__class__.__name__})')
    sys.exit(0)
if not os.path.exists(_exe) and not os.environ.get('A11Y_ABUILD_REQUIRED'):
    print('tool benchmark: OMITIDO (chromium sin instalar)')
    sys.exit(0)

r = subprocess.run([sys.executable, os.path.join(ROOT, 'bench', 'tool_benchmark.py')],
                   capture_output=True, text=True, timeout=600, cwd=ROOT)
fallos = []
print(r.stdout[-600:])
if r.stderr.strip():
    # jamás evidencia escondida: el stderr del tool es parte del informe
    print('tool benchmark stderr:', r.stderr.strip()[-400:])

if r.returncode == 2:
    # digest del espejo local cambiado: jamás un verde silencioso
    fallos.append('espejo local no coincide con el sello pineado (rc=2)')
    print(r.stdout[:400])
else:
    if r.returncode != 0:
        fallos.append(f'regresión en la medición (rc={r.returncode})')
    try:
        linea = [l for l in r.stdout.splitlines() if '"found_rubric"' in l][0]
        hallados = json.loads(linea.split(':', 1)[1].rstrip(','))
    except Exception as exc:  # noqa: BLE001 — informe ilegible = rojo
        fallos.append(f'informe ilegible: {exc}')
        hallados = None
    if hallados != 29:
        fallos.append(f'hallados con la rúbrica = {hallados} (esperado 29)')
    # doctrina F23: severidad baja, jamás violación 2.2
    if '"F23": "flagged-low"' not in r.stdout and '"F23":"flagged-low"' not in r.stdout:
        fallos.append('F23 no llega como nota baja (doctrina 4.1.1-2.2 rota)')
    if '"blind_spot_automated": 5' not in r.stdout and '"blind_spot_automated":5' not in r.stdout:
        fallos.append('punto ciego del estudio por debajo de 5/5')

print('tool benchmark: 29/30 rúbrica + 30 marcados + ciego 5/5 + F23 nota baja '
      + ('PROTEGIDOS ✓' if not fallos else 'ROTO'))
if fallos:
    print('FALLOS:', fallos)
    sys.exit(1)
