"""Idea 2 — causa común: hallazgos agrupados por firma de componente.

La evidencia de nombres ya entrega hasta 4096 rutas por hallazgo, agrupadas
por señal. Este módulo las reagrupa por FIRMA estructural: el tallo del
camino sin los índices nth-of-type. La pregunta que responde es la de la
revisión de producto: si 8000 botones salen del mismo componente, ¿cuántas
barreras desaparecen al corregir esa firma? Es una firma ESTRUCTURAL, no
semántica: el camino estático no lleva clases, atributos data- ni
plantillas, y el resultado lo declara en `signature_basis` para que nadie
lea «componente» donde solo hay «estructura compartida». Revisión y
estimación, sin nota ni veredicto WCAG. CLI + suite, no herramienta (D17).

    a11ytoolkit cluster informe.json     # o por stdin
"""
import argparse
import json
import re
import sys

MAX_CLUSTERS = 50
MAX_PATHS = 4096
_TAG = re.compile(r'[a-zA-Z][a-zA-Z0-9-]*')


def _stem(path):
    """`html>…>div:nth-of-type(4)>button:nth-of-type(1)` → `…>div>button`:
    sin html/body y sin índices, para que hermanos y repeticiones del mismo
    molde caigan en la misma firma."""
    segments = []
    for segment in str(path or '').split('>'):
        tag = segment.partition(':')[0].partition('[')[0].strip()
        if not tag or tag.lower() in ('html', 'body'):
            continue
        if not _TAG.fullmatch(tag):    # un segmento raro corta la firma entera
            return None
        segments.append(tag.lower())
    return '>'.join(segments) if segments else None


def clusters(report):
    """(clusters ordenados por instancias, totales, hallazgos sin rutas)."""
    rows, unclustered = [], 0
    for finding in report.get('findings') or []:
        paths = finding.get('paths')
        if not paths:
            if finding.get('examples'):
                unclustered += 1
            continue
        for path in paths[:MAX_PATHS]:
            stem = _stem(path)
            if stem:
                rows.append((stem, finding.get('signal') or '?'))
    aggregate = {}
    for stem, signal in rows:
        entry = aggregate.setdefault(
            stem, {'signature': stem, 'instances': 0, 'signals': {}})
        entry['instances'] += 1
        entry['signals'][signal] = entry['signals'].get(signal, 0) + 1
    total = len(rows)
    out = []
    for entry in sorted(aggregate.values(),
                        key=lambda e: (-e['instances'], e['signature']))[:MAX_CLUSTERS]:
        entry = dict(entry, share=round(entry['instances'] / total, 4) if total else 0)
        entry['signals'] = dict(sorted(entry['signals'].items()))
        out.append(entry)
    return {'clusters': out,
            'total_instances': total,
            'unclustered_findings': unclustered,
            'signature_basis': ('structural path stem without nth-of-type indices; '
                                'not a semantic component id'),
            'review_only': True}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Group report findings by structural component signature.')
    parser.add_argument('report', nargs='?', help='audit report JSON (default: stdin)')
    args = parser.parse_args(argv)
    try:
        data = json.loads(open(args.report, encoding='utf-8').read()
                          if args.report else sys.stdin.read())
    except (OSError, ValueError) as exc:
        parser.error(f'cannot read report: {exc}')
    json.dump(clusters(data), sys.stdout, ensure_ascii=False, indent=2)
    print()
    return 0


if __name__ == '__main__':
    sys.exit(main())
