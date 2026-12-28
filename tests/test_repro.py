#!/usr/bin/env python3
"""Idea 1 — del hallazgo a la prueba permanente.

`repro` convierte un hallazgo en un kit de reproducción: ejemplo mínimo
sintético (roto), variante corregida y una prueba que DISCRIMINA (el motor
acusa al roto y calla con el arreglado). El kit se deriva de la firma
estructural y la señal: NADA del contenido de la página original viaja (ni
textos, ni URLs, ni datos). Si el par generado no discrimina, no se emite
nada y el motivo queda registrado. Revisión, sin nota ni veredicto.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11yrepro                        # noqa: E402
from a11y_toolkit.a11yaudit import audit_html             # noqa: E402

DOC = ('<!doctype html><html lang="en"><head><title>S</title></head>'
       '<body><main><h1>S</h1>{}</main></body></html>')


def report(body):
    return audit_html(DOC.format(body), url='https://synthetic.test/', lang='en')


SOPORTADAS = {
    'ctrl_name': '<div><button></button></div>',
    'img_no_alt': '<div><img src="x.png" width="100" height="100"></div>',
    'input_img_alt': '<div><input type="image" src="x.png"></div>',
    'generic_link': '<nav><a href="/x">Read more</a></nav>',
}

# 1. Cada señal soportada genera un kit que discrimina de verdad
for signal, fixture in SOPORTADAS.items():
    with tempfile.TemporaryDirectory() as tmp:
        kits = a11yrepro.generate(report(fixture), out_dir=tmp)
        generados = [k for k in kits if k.get('generated')]
        assert len(generados) == 1 and generados[0]['signal'] == signal and \
               generados[0]['round_trip'], (signal, kits)
        base = Path(tmp) / f'{signal}-1'
        roto = (base / 'broken.html').read_text(encoding='utf-8')
        arreglado = (base / 'fixed.html').read_text(encoding='utf-8')
        assert signal in [f['signal'] for f in
                          audit_html(roto, url='https://synthetic.test/', lang='en')['findings']]
        assert signal not in [f['signal'] for f in
                              audit_html(arreglado, url='https://synthetic.test/', lang='en')['findings']]
        manifiesto = json.loads((base / 'manifest.json').read_text(encoding='utf-8'))
        assert manifiesto['review_only'] and manifiesto['signature']

# 2. La prueba GENERADA se ejecuta y pasa (bootstrap por A11Y_HOME)
import os
with tempfile.TemporaryDirectory() as tmp:
    a11yrepro.generate(report(SOPORTADAS['ctrl_name']), out_dir=tmp)
    prueba = next(Path(tmp).glob('*/test_repro.py'))
    resultado = subprocess.run(
        [sys.executable, str(prueba)], capture_output=True, text=True,
        cwd=Path(tmp), env={**os.environ, 'A11Y_HOME': str(Path(__file__).resolve().parents[1])})
    assert resultado.returncode == 0, resultado.stderr[-400:]

# 3. Señal sin plantilla: salto honesto con motivo, sin directorio
kits = a11yrepro.generate({'findings': [{'signal': 'heading_quality',
                                         'severity': 'low', 'examples': ['h1 "S"']}]},
                          out_dir=tempfile.mkdtemp())
assert kits == [{'signal': 'heading_quality', 'generated': False,
                 'reason': 'no template'}], kits

# 4. Tope de kits por llamada
with tempfile.TemporaryDirectory() as tmp:
    kits = a11yrepro.generate(report('<div><button></button></div>' * 6), out_dir=tmp)
    generados = [k for k in kits if k.get('generated')]
    assert len(generados) == 1  # una señal, un kit (agrupado en un hallazgo)

print('repro OK (kit sintético, discriminación real, prueba ejecutable, saltos honestos)')
