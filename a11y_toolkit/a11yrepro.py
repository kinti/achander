"""Idea 1 — del hallazgo a la prueba permanente.

Convierte hallazgos de un informe en kits de reproducción: un ejemplo
mínimo sintético que el motor ACUSA, la variante corregida con la que
CALLA, y una prueba que se ejecuta y discrimina. El kit se deriva de la
firma estructural y la señal: nada del contenido de la página original
viaja (ni textos, ni URLs, ni datos personales). Puerta de calidad: si el
par generado no discrimina en ida y vuelta, no se emite nada y el motivo
queda registrado. Revisión, sin nota ni veredicto WCAG. CLI + suite, no
herramienta (D17).

    a11ytoolkit repro informe.json -o kit/
"""
import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .a11yaudit import audit_html
from .a11ycluster import _stem

SYNTHETIC_URL = 'https://synthetic.test/'

# (broken, fixed) por señal: contenido 100% sintético
_TEMPLATES = {
    'ctrl_name': ('<button></button>', '<button>Save</button>'),
    'img_no_alt': ('<img src="x.png" width="100" height="100">',
                   '<img src="x.png" alt="Charts" width="100" height="100">'),
    'input_img_alt': ('<input type="image" src="x.png">',
                      '<input type="image" src="x.png" alt="Search">'),
    'generic_link': ('<a href="/x">Read more</a>',
                     '<a href="/x">Full pricing table</a>'),
}

_TEST = '''#!/usr/bin/env python3
"""Kit de reproducción generado por achander {version}.

Se ejecuta donde el motor esté instalado (pip), con A11Y_HOME apuntando al
árbol del repositorio, o con el kit colocado bajo la raíz del repositorio.
El broken debe disparar la señal; el fixed, callar. Datos 100%
sintéticos: nada procede de una página real.
"""
import os
import sys
from pathlib import Path

try:
    from a11y_toolkit.a11yaudit import audit_html
except ImportError:
    for candidato in (os.environ.get('A11Y_HOME', ''),
                      str(Path(__file__).resolve().parents[2])):
        if candidato and (Path(candidato) / 'a11y_toolkit' / 'a11yaudit.py').is_file():
            sys.path.insert(0, candidato)
            break
    from a11y_toolkit.a11yaudit import audit_html

AQUI = Path(__file__).resolve().parent
URL = 'https://synthetic.test/'


def senales(html):
    informe = audit_html(html, url=URL, lang='en')
    return {f['signal'] for f in informe['findings']}


if __name__ == '__main__':
    broken = senales((AQUI / 'broken.html').read_text(encoding='utf-8'))
    fixed = senales((AQUI / 'fixed.html').read_text(encoding='utf-8'))
    assert '{signal}' in broken, f'el ejemplo broken ya no dispara {signal!r}'
    assert '{signal}' not in fixed, 'la variante corregida sigue acusando'
    print('kit {signal}: discrimina (broken acusa, fixed calla)')
'''


def _document_for(signature, fragment):
    """Envuelve el fragmento en los ANCESTROS del tallo (la hoja la pone la
    plantilla): main>div>button → <main><div>…fragment…</div></main>."""
    ancestors = signature.split('>')[:-1] if signature else []
    opening = ''.join(f'<{t}>' for t in ancestors)
    closing = ''.join(f'</{t}>' for t in reversed(ancestors))
    return ('<!doctype html><html lang="en"><head><title>Repro</title></head>'
            f'<body>{opening}{fragment}{closing}</body></html>')


def _fires(doc, signal):
    return signal in {f['signal'] for f in
                      audit_html(doc, url=SYNTHETIC_URL, lang='en')['findings']}


def generate(report, out_dir='repro-kit', limit=10):
    """Kits generados (o saltos con motivo) para los hallazgos con plantilla."""
    out = Path(out_dir)
    results, emitted, seen = [], 0, set()
    for finding in report.get('findings') or []:
        signal = finding.get('signal') or '?'
        if signal not in _TEMPLATES or signal in seen or emitted >= limit:
            continue
        signature = next((stem for stem in map(_stem, finding.get('paths') or [])
                          if stem), None)
        if not signature:
            continue
        seen.add(signal)
        broken_tpl, fixed_tpl = _TEMPLATES[signal]
        doc_broken = _document_for(signature, broken_tpl)
        doc_fixed = _document_for(signature, fixed_tpl)
        if not (_fires(doc_broken, signal) and not _fires(doc_fixed, signal)):
            results.append({'signal': signal, 'generated': False,
                            'reason': 'round trip failed'})
            continue
        emitted += 1
        base = out / f'{signal}-{emitted}'
        base.mkdir(parents=True, exist_ok=True)
        (base / 'broken.html').write_text(doc_broken, encoding='utf-8')
        (base / 'fixed.html').write_text(doc_fixed, encoding='utf-8')
        (base / 'test_repro.py').write_text(
            _TEST.replace('{version}', __version__).replace('{signal}', signal),
            encoding='utf-8')
        (base / 'manifest.json').write_text(json.dumps({
            'signal': signal, 'signature': signature,
            'source_severity': finding.get('severity'),
            'synthetic_only': True, 'review_only': True,
            'round_trip': True, 'generated_by': f'achander {__version__}',
        }, ensure_ascii=False, indent=2), encoding='utf-8')
        results.append({'signal': signal, 'generated': True,
                        'kit': str(base), 'round_trip': True})
    for finding in report.get('findings') or []:
        if (finding.get('signal') or '?') not in _TEMPLATES and \
                not any(r['signal'] == finding.get('signal') for r in results):
            results.append({'signal': finding.get('signal'), 'generated': False,
                            'reason': 'no template'})
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Turn report findings into synthetic repro kits '
                    '(broken + fixed + discriminating test).')
    parser.add_argument('report', nargs='?', help='audit report JSON (default: stdin)')
    parser.add_argument('-o', '--out', default='repro-kit', help='output directory')
    args = parser.parse_args(argv)
    try:
        data = json.loads(open(args.report, encoding='utf-8').read()
                          if args.report else sys.stdin.read())
    except (OSError, ValueError) as exc:
        parser.error(f'cannot read report: {exc}')
    json.dump(generate(data, out_dir=args.out), sys.stdout,
              ensure_ascii=False, indent=2)
    print()
    return 0


if __name__ == '__main__':
    sys.exit(main())
