"""Paired, single-target accessible-name cases. No network or browser by default."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11yaudit import audit_html, completed_report_pages


def cases(variants):
    for i in range(variants):
        lang, text = [('es', 'Pagar'), ('en', 'Buy'), ('gl', 'Máis'), ('fr', 'Été')][i % 4]
        depth = (i // 4) % 8
        start, end = '<span>' * depth, '</span>' * depth
        if i >= 32:
            start, end = start + "<strong>", "</strong>" + end
        for bad in (False, True):
            def case(family, body, signal='ctrl_name', rule='button-name', *, lang=lang, i=i, bad=bad):
                html = (f'<!doctype html><html lang="{lang}"><title>Test</title>'
                        f'<main><h1>Test</h1>{body}</main></html>')
                return family, i, bad, html, signal, rule

            def button(content, start=start, end=end):
                return f'<button id="target">{start}{content}{end}</button>'

            graphic = f'<span role="img" aria-label="{text}"></span>'
            hidden = ' aria-hidden="true"' if bad else ''
            inert = ' inert' if bad else ''
            yield case('inert', button(f'<span{inert}>{text}</span>'))
            yield case('inherited', button(
                f'<span{hidden}><span aria-hidden="false">{text}</span></span>'))
            yield case('graphic', button(f'<span{hidden}>{graphic}</span>'))
            ref = f'<div id="ref">{start}<span{hidden}>{graphic}</span>{end}</div>'
            target = '<button id="target" aria-labelledby="ref"></button>'
            yield case('reference', target + ref if i // 32 % 2 else ref + target)
            for family, value in [('checkbox', text), ('checkbox-image', graphic)]:
                yield case(family, '<div role="checkbox" id="target" aria-checked="false" '
                           f'tabindex="0">{start}<span{hidden}>{value}</span>{end}</div>',
                           'field_label', 'aria-toggle-field-name')
            label = f'<label for="target">{start}{text}{end}</label>' if not bad else ''
            yield case('native', label + '<input id="target">', 'field_label', 'label')


def static(html, signal, rule):
    pages, error = completed_report_pages(audit_html(html))
    if error or len(pages) != 1:
        raise ValueError
    return any(item['signal'] == signal and item.get('status') != 'rejected'
               and item.get('disprover_status') != 'rejected' for item in pages[0]['findings'])


def score(variants, evaluate):
    counts, exceptions = {}, []
    for family, index, bad, html, signal, rule in cases(variants):
        row = counts.setdefault(family, dict(tp=0, tn=0, fp=0, fn=0, unknown=0))
        try:
            found = evaluate(html, signal, rule)
            result = ('tp' if bad else 'fp') if found else ('fn' if bad else 'tn')
            if type(found) is not bool:
                result = 'unknown'
            reason = result
        except Exception as exc:
            result, reason = 'unknown', type(exc).__name__
        row[result] += 1
        if result not in ('tp', 'tn'):
            exceptions.append([family, index, bad, reason])
    return {'families': counts, 'exceptions': exceptions}


def compare(variants):
    from bench.browser import borrow_page, load_axe
    source = load_axe(download=False)
    page, close = borrow_page()
    try:
        def evaluate(html, signal, rule):
            page.set_content(html)
            page.evaluate(source)
            return page.evaluate("""async rule => {
                const r = await axe.run(document, {runOnly: {type:'rule', values:[rule]}});
                const hit = key => r[key].some(item => item.id === rule &&
                    item.nodes.some(n => n.target.length === 1 && n.target[0] === '#target'));
                if (hit('incomplete') || hit('passes') === hit('violations')) return null;
                return hit('violations');
            }""", rule)
        return score(variants, evaluate)
    finally:
        close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--variants', type=int, default=64)
    parser.add_argument('--axe', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.variants <= 64:
        parser.error('choose 1 to 64 variants')
    reports = {'achander': score(args.variants, static)}
    if args.axe:
        try:
            reports['axe'] = compare(args.variants)
        except Exception as exc:
            reports['axe'] = {'error': type(exc).__name__}
    print(json.dumps(reports, indent=2))
    if any('error' in rep or any(row['unknown'] for row in rep['families'].values())
           for rep in reports.values()):
        sys.exit(1)
    sys.exit(2 if any(rep['exceptions'] for rep in reports.values()) else 0)
