"""Ideas 3 y 6 — intérprete diferencial de accesibilidad.

Compara dos informes (antes y después de un cambio de código, o dos
corridas consecutivas) y responde: qué barreras se INTRODUCEN, cuáles se
RESUELVEN, qué empeora de severidad, qué queda INCIERTO (preguntas nuevas
de revisión) y qué pruebas conviene correr, elegidas de las herramientas
que ya existen (nada de inventar veredictos). El emparejamiento es señal +
tallo estructural sin nth-of-type: desplazar hermanos no esconde un cambio
real, y dos componentes con la misma firma se fusionan (match_basis lo
declara). Revisión y plan, sin nota ni veredicto WCAG. CLI + suite, no
herramienta (D17).

    a11ytoolkit predict antes.json despues.json
"""
import argparse
import json
import sys

from .a11ycluster import _stem

_SEVERITY_RANK = {'info': 0, 'low': 1, 'moderate': 2, 'high': 3}

# qué herramienta existente correr según la familia de la señal nueva
_RECOMMENDED = (
    (('contrast',), 'a11y_contrast_dom'),
    (('kbd', 'focus', 'tabindex', 'trap'), 'a11y_keyboard'),
    (('label', 'field', 'form'), 'a11y_forms'),
    (('link',), 'a11y_audit_dom'),
    (('heading', 'landmark', 'list', 'table', 'alt', 'img', 'svg', 'aria'), 'a11y_audit_dom'),
    (('vtt', 'caption', 'media'), 'a11y_vtt_check'),
    (('reflow', 'overflow', 'viewport'), 'a11y_reflow'),
    (('announce', 'live'), 'a11y_aria_live_snippet'),
)


def _indexed(report):
    """{(señal, tallo): severidad} del informe; sin rutas, no se empareja."""
    index = {}
    for finding in report.get('findings') or []:
        for path in (finding.get('paths') or [])[:4096]:
            stem = _stem(path)
            if stem:
                key = (finding.get('signal') or '?', stem)
                rank = _SEVERITY_RANK.get(finding.get('severity'), 0)
                if rank > _SEVERITY_RANK.get(index.get(key), 0):
                    index[key] = finding.get('severity')
    return index


def _recommended(signals):
    tools = set()
    for signal in signals:
        low = signal.lower()
        tools.add(next((tool for needles, tool in _RECOMMENDED
                        if any(n in low for n in needles)), 'a11y_audit_url'))
    return sorted(tools)


def compare(before, after):
    """(introducidas, resueltas, empeoradas, incierto, chequeos)."""
    b, a = _indexed(before), _indexed(after)
    introduced = sorted(
        ({'signal': s, 'signature': t, 'severity': v} for (s, t), v in a.items()
         if (s, t) not in b),
        key=lambda r: (-_SEVERITY_RANK.get(r['severity'], 0), r['signal'], r['signature']))
    solved = sorted(
        ({'signal': s, 'signature': t} for (s, t) in b if (s, t) not in a),
        key=lambda r: (r['signal'], r['signature']))
    worsened, persistent = [], 0
    for key, after_severity in a.items():
        if key in b:
            persistent += 1
            if _SEVERITY_RANK.get(after_severity, 0) > _SEVERITY_RANK.get(b[key], 0):
                worsened.append({'signal': key[0], 'signature': key[1],
                                 'from': b[key], 'to': after_severity})
    worsened.sort(key=lambda r: (r['signal'], r['signature']))
    questions_before = {q.get('signal') for q in before.get('questions') or []}
    new_questions = {}
    for question in after.get('questions') or []:
        if question.get('signal') not in questions_before:
            signal = question.get('signal') or '?'
            new_questions[signal] = new_questions.get(signal, 0) + 1
    return {'introduced': introduced,
            'solved': solved,
            'persistent': persistent,
            'worsened': worsened,
            'uncertain': {'new_questions': dict(sorted(new_questions.items())),
                          'total_after': len(after.get('questions') or [])},
            'recommended_checks': _recommended(
                {r['signal'] for r in introduced} | {r['signal'] for r in worsened}),
            'match_basis': ('signal + structural stem without nth-of-type indices; '
                            'sibling components with the same stem merge'),
            'review_only': True}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Compare two audit reports: new, solved, worsened, uncertain.')
    parser.add_argument('before', help='audit report JSON before the change')
    parser.add_argument('after', help='audit report JSON after the change')
    args = parser.parse_args(argv)
    try:
        before = json.loads(open(args.before, encoding='utf-8').read())
        after = json.loads(open(args.after, encoding='utf-8').read())
    except (OSError, ValueError) as exc:
        parser.error(f'cannot read reports: {exc}')
    json.dump(compare(before, after), sys.stdout, ensure_ascii=False, indent=2)
    print()
    return 0


if __name__ == '__main__':
    sys.exit(main())
