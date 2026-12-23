#!/usr/bin/env python3
"""a11y_mutants — the engine's sealed exam (WCAG mutation testing).

Each operator injects one edit and specifies a signal and criterion.
A detection counts only when the expected signal appears after the edit
and was absent before it. Reproduce the same exam with the same version
and seed. Review control hits for generator defects as well as audit errors.
The answer log is separate from the pages, without cryptographic sealing.

This is a self-exam, not a tool (D17): the engine that publishes its own
kill rate is an engine that can be measured. CLI:

  a11ymutants.py --seed 7 --n 12 [--out exam-dir]
"""

import argparse
import json
import os
import random
import re
import sys

from .a11yaudit import audit_html, completed_report_pages, normalize_signal

# ── página limpia regenerable ──────────────────────────────────────────────
# La estructura es siempre accesible; el contenido varía por semilla (títulos,
# nº de imágenes, textos). El test clava los placebos a CERO hallazgos: si
# alguien rompe una plantilla limpia, la suite se tiñe.
_WORDS = {
    'title': ['Quarterly accessibility report', 'Service dashboard guide',
              'Inclusion handbook for editors', 'Regional transit study',
              'Public library annual review', 'Water quality summary'],
    'h1': ['Accessibility report', 'Service overview', 'Editorial handbook',
           'Transit study', 'Annual review', 'Water quality summary'],
    'h2': ['Key findings', 'Methodology', 'Recommendations', 'Data summary',
           'Next steps', 'Background', 'Annexes'],
    'alt': ['Bar chart comparing audit scores by quarter',
            'Map of stations audited this year',
            'Team reviewing a document together',
            'Cover of the printed handbook',
            'Flow diagram of the review process',
            'Photo of the reading room'],
    'nav': ['Findings', 'Method', 'Data', 'Contact', 'About', 'Archive'],
    'btn': ['Download the full report', 'Start the survey', 'Show details',
            'Print this page', 'Export as CSV'],
    'field': [('Report title', 'report'), ('Your reference', 'reference'),
              ('Notes', 'notes'), ('Keywords', 'keywords'),
              ('Project code', 'project')],
    'li': ['Plain language summaries for every finding',
           'Keyboard-only walkthrough of the checkout flow',
           'Contrast measurements with the exact ratios',
           'Captions reviewed against the audio track',
           'Focus order verified on every dialog',
           'Forms submitted empty to judge the error messages'],
    'iframe': ['Monthly satisfaction chart', 'Station occupancy map',
               'Feedback form summary', 'Reading room calendar'],
    'para': ['This report summarizes the quarterly review and lists the '
             'corrective actions already shipped by each team.',
             'Every number in this page was measured twice and cross-checked '
             'against the raw data set before publication.',
             'The review followed the published methodology and was verified '
             'by a second reader before the editor approved it.'],
}

# el input de email es el objetivo del operador autocomplete_removed: su name
# ("email") es dato personal a ojos del motor y su autocomplete lo mantiene
# limpio mientras no se lo quiten
_EMAIL_FIELD = ('<label for="field-b">Work email</label>\n'
                '<input id="field-b" name="email" type="email" autocomplete="email">')


def base_page(rng):
    """Página limpia (cero hallazgos) con ranuras donde operan los mutantes."""
    n_imgs = rng.randint(3, 5)
    n_btns = rng.randint(2, 4)
    n_links = rng.randint(3, 5)
    n_lis = rng.randint(3, 5)
    f1, n1 = rng.choice(_WORDS['field'])
    f2, n2 = rng.choice(_WORDS['field'])
    nav = '\n'.join(f'<li><a href="/{w.lower()}">{w}</a></li>'
                    for w in rng.sample(_WORDS['nav'], n_links))
    # Keep the random stream stable while avoiding the repeated-alt review rule.
    alts = [rng.choice(_WORDS['alt']) for _ in range(n_imgs)]
    for index, alt in enumerate(alts):
        if alts[:index].count(alt) >= 3:
            alts[index] = next(value for value in _WORDS['alt'] if value not in alts)
    imgs = '\n'.join(f'<img src="figure-{i}.png" alt="{alt}">'
                     for i, alt in enumerate(alts, 1))
    btns = '\n'.join(f'<button type="button" id="act-{i}">{rng.choice(_WORDS["btn"])}'
                     f'</button>' for i in range(1, n_btns + 1))
    lis = '\n'.join(f'<li>{rng.choice(_WORDS["li"])}</li>' for _ in range(n_lis))
    h2s = rng.sample(_WORDS['h2'], 3)
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{rng.choice(_WORDS['title'])}</title>
</head>
<body>
<a href="#main" class="skip">Skip to content</a>
<header>
<nav aria-label="Primary">
<ul>
{nav}
</ul>
</nav>
</header>
<main id="main">
<h1>{rng.choice(_WORDS['h1'])}</h1>
<p>{rng.choice(_WORDS['para'])}</p>
<h2>{h2s[0]}</h2>
{imgs}
<h2>{h2s[1]}</h2>
<p>{rng.choice(_WORDS['para'])}</p>
<ul>
{lis}
</ul>
<h2>{h2s[2]}</h2>
{btns}
<label for="field-a">{f1}</label>
<input id="field-a" name="{n1}" type="text">
{_EMAIL_FIELD}
<label for="field-c">{f2}</label>
<input id="field-c" name="{n2}" type="text">
<iframe src="panel-1.html" title="{rng.choice(_WORDS['iframe'])}"></iframe>
</main>
</body>
</html>'''


# ── utilidades de cirugía ──────────────────────────────────────────────────
def _pick(pattern, html, rng):
    """El k-ésimo match (k al azar): el mismo operador cae en objetivo distinto."""
    ms = list(re.finditer(pattern, html))
    if not ms:
        return None
    return ms[rng.randrange(len(ms))]


def _splice(html, m, new):
    return html[:m.start()] + new + html[m.end():]


def _src(tag_str):
    s = re.search(r'src="([^"]*)"', tag_str)
    return s.group(1) if s else '?'


# ── operadores: cada uno inyecta UNA violación con respuesta sellada ───────
# Señal y criterio salen del mapa del propio motor (test de integridad).
OPERATORS = []


def _op(name, signal, criterion, apply):
    OPERATORS.append({'op': name, 'signal': signal, 'criterion': criterion,
                      'apply': apply})


def _img_alt_removed(html, rng):
    m = _pick(r'<img\b[^>]*>', html, rng)
    return _splice(html, m, re.sub(r'\s+alt="[^"]*"', '', m.group(0), count=1)), \
        f'alt removed from <img src="{_src(m.group(0))}">'


def _button_name_removed(html, rng):
    m = _pick(r'<button type="button"[^>]*>[^<]*</button>', html, rng)
    return _splice(html, m, re.sub(r'>[^<]*</button>', '></button>',
                                    m.group(0), count=1)), 'text removed from a button'


def _field_label_removed(html, rng):
    m = _pick(r'<label for="field-[ac]">[^<]*</label>\s*', html, rng)
    target = m.group(0).split('"')[1]   # field-a / field-c
    return html[:m.start()] + html[m.end():], f'label removed from input {target}'


def _lang_missing(html, rng):
    return html.replace('<html lang="en">', '<html>', 1), 'lang attribute removed'


def _lang_invalid(html, rng):
    return html.replace('<html lang="en">', '<html lang="xyz">', 1), 'lang="xyz"'


def _title_emptied(html, rng):
    m = re.search(r'<title>[^<]*</title>', html)
    return _splice(html, m, '<title></title>'), 'title emptied'


def _zoom_locked(html, rng):
    return html.replace('<meta charset="utf-8">',
                        '<meta charset="utf-8">\n'
                        '<meta name="viewport" content="width=device-width, '
                        'user-scalable=no">', 1), 'viewport user-scalable=no'


def _refresh_injected(html, rng):
    secs = rng.randint(2, 30)
    return html.replace('<meta charset="utf-8">',
                        f'<meta charset="utf-8">\n'
                        f'<meta http-equiv="refresh" content="{secs}">', 1), \
        f'meta refresh {secs}s'


def _tabindex_positive(html, rng):
    m = _pick(r'<a href="/[^"]*">', html, rng)
    return _splice(html, m, m.group(0)[:-1] + f' tabindex="{rng.randint(2, 9)}">'), \
        'positive tabindex on a nav link'


def _iframe_title_removed(html, rng):
    m = _pick(r'<iframe\b[^>]*>', html, rng)
    return _splice(html, m, re.sub(r'\s+title="[^"]*"', '', m.group(0), count=1)), \
        f'title removed from <iframe src="{_src(m.group(0))}">'


def _video_no_track(html, rng):
    k = rng.randint(1, 9)
    return html.replace('</main>',
                        f'<video controls width="480" height="270" '
                        f'src="clip-{k}.mp4"></video>\n</main>', 1), \
        f'<video src="clip-{k}.mp4"> without captions track'


def _div_onclick(html, rng):
    return html.replace('</main>',
                        '<div onclick="togglePanel()">Show the interactive '
                        'panel</div>\n</main>', 1), 'onclick on a non-focusable div'


def _blank_unwarned(html, rng):
    k = rng.randint(1, 9)
    return html.replace('</main>',
                        f'<p>See the <a href="https://example.org/data/{k}" '
                        f'target="_blank">open data set</a> behind these '
                        f'numbers.</p>\n</main>', 1), \
        'target=_blank link without new-window warning'


def _autocomplete_removed(html, rng):
    return html.replace(' autocomplete="email"', '', 1), \
        'autocomplete="email" removed from the email input'


def _heading_skip(html, rng):
    m = _pick(r'<h2>[^<]*</h2>', html, rng)
    return _splice(html, m, m.group(0).replace('<h2>', '<h4>', 1)
                   .replace('</h2>', '</h4>', 1)), \
        f'{m.group(0)[:44]}… demoted to h4'


def _id_duplicated(html, rng):
    # el 2º botón roba el id del 1º (n_btns ≥ 2 garantizado en base_page)
    return html.replace('id="act-2"', 'id="act-1"', 1), \
        'button id act-2 duplicated as act-1'


def _aria_ref_broken(html, rng):
    m = _pick(r'<button type="button" id="act-\d+">', html, rng)
    return _splice(html, m, m.group(0)[:-1] + ' aria-labelledby="missing-ref">'), \
        'aria-labelledby points to a non-existent id'


def _list_item_div(html, rng):
    # solo los <li> de TEXTO (los del nav llevan <a>): div como hijo directo
    # de <ul> rompe la estructura de lista
    m = _pick(r'<li>(?=[A-Z])[^<]*</li>', html, rng)
    return _splice(html, m, m.group(0).replace('<li>', '<div>', 1)
                   .replace('</li>', '</div>', 1)), \
        f'{m.group(0)[:44]}… became a div inside the ul'


_op('img_alt_removed', 'img_no_alt', '1.1.1', _img_alt_removed)
_op('button_name_removed', 'ctrl_name', '4.1.2', _button_name_removed)
_op('field_label_removed', 'field_label', '3.3.2', _field_label_removed)
_op('lang_missing', 'lang_missing', '3.1.1', _lang_missing)
_op('lang_invalid', 'lang_invalid', '3.1.1', _lang_invalid)
_op('title_emptied', 'title_missing', '2.4.2', _title_emptied)
_op('zoom_locked', 'zoom_no', '1.4.4', _zoom_locked)
_op('refresh_injected', 'meta_refresh', '2.2.1', _refresh_injected)
_op('tabindex_positive', 'tabindex_pos', '2.4.3', _tabindex_positive)
_op('iframe_title_removed', 'iframe_title', '4.1.2', _iframe_title_removed)
_op('video_no_track', 'video_captions', '1.2.2', _video_no_track)
_op('div_onclick', 'click_nonfocusable', '2.1.1', _div_onclick)
_op('blank_unwarned', 'blank_no_warning', '3.2.5', _blank_unwarned)
_op('autocomplete_removed', 'autocomplete', '1.3.5', _autocomplete_removed)
_op('heading_skip', 'heading_skips', '1.3.1', _heading_skip)
_op('id_duplicated', 'dup_id_referenced', '4.1.2', _id_duplicated)
_op('aria_ref_broken', 'aria_ref_missing', '4.1.2', _aria_ref_broken)
_op('list_item_div', 'list_structure', '1.3.1', _list_item_div)


# ── examen ─────────────────────────────────────────────────────────────────
_NOTE_EXAM = {
    'es': ('Cada par compara la señal prevista antes y después del cambio. '
           'Los errores de medición anulan las tasas globales. Los controles '
           'son sintéticos y no estiman la precisión en webs reales.'),
    'en': ('Each pair compares the expected signal before and after the edit. '
           'Measurement failures suppress overall rates. Synthetic controls '
           'do not estimate precision on real websites.'),
}


def _source(seed, index):
    rng = random.Random(seed * 1000003 + 7 * index + 13)
    return base_page(rng), rng


def generate(seed=7, n=12):
    """Examen determinista: n mutantes (operadores al azar sobre páginas
    distintas por semilla) + placebos de control."""
    rng = random.Random(seed)
    ops = list(OPERATORS)
    if n <= len(ops):
        chosen = rng.sample(ops, max(n, 0))
    else:
        chosen = []
        while len(chosen) < n:
            shuffled = ops[:]
            rng.shuffle(shuffled)
            chosen += shuffled
        chosen = chosen[:n]
    # semillas hijas por ENTEROS (no str): estables entre procesos y versiones
    mutants = []
    for i, op in enumerate(chosen):
        html, prng = _source(seed, i)
        html2, detail = op['apply'](html, prng)
        mutants.append({'id': f'm{seed}-{i}', 'html': html2,
                        'sealed': {'operator': op['op'], 'signal': op['signal'],
                                   'criterion': op['criterion'], 'detail': detail}})
    # placebos de control: páginas limpias del mismo generador
    controls = []
    for j in range(max(1, n // 6)):
        prng = random.Random(seed * 999331 + 101 * j + 7)
        controls.append({'id': f'p{seed}-{j}', 'html': base_page(prng),
                         'sealed': {'operator': 'placebo', 'signal': None,
                                    'criterion': None,
                                    'detail': 'no violation injected'}})
    return {'seed': seed, 'n': n, 'mutants': mutants, 'control_pages': controls}


def run_exam(seed=7, n=12, engine=None, lang='en'):
    """Compare each mutation to its own unmodified source, plus held-out controls."""
    import inspect
    eng = audit_html if engine is None else engine
    takes_lang = 'lang' in inspect.signature(eng).parameters
    failures = []

    def measure(html, case_id):
        try:
            report = eng(html, lang=lang) if takes_lang else eng(html)
            pages, error = completed_report_pages(report)
            if error or len(pages) != 1:
                raise ValueError
            signals = set()
            for item in pages[0]['findings']:
                if not isinstance(item, dict) or not isinstance(item.get('signal'), str) or not item['signal'].strip():
                    raise ValueError
                if item.get('status') != 'rejected' and item.get('disprover_status') != 'rejected':
                    signals.add(normalize_signal(item['signal']))
            return signals
        except Exception as exc:
            failures.append({'id': case_id, 'reason': type(exc).__name__})
            return None

    exam = generate(seed, n)
    killed, missed, fps, per_op = 0, [], [], {}
    conflicts = []
    for index, mutant in enumerate(exam['mutants']):
        key, answer = mutant['id'], mutant['sealed']
        signal = answer['signal']
        stats = per_op.setdefault(answer['operator'], {
            'total': 0, 'measured': 0, 'killed': 0, 'missed': 0,
            'control_hits': 0, 'failed_pairs': 0})
        stats['total'] += 1
        source, _ = _source(seed, index)
        before = measure(source, key + '-before')
        after = measure(mutant['html'], key)
        if before is None or after is None:
            stats['failed_pairs'] += 1
            continue
        stats['measured'] += 1
        if signal in before:
            stats['control_hits'] += 1
            conflicts.append({'id': key, 'signal': signal})
        if signal in after and signal not in before:
            killed += 1
            stats['killed'] += 1
        else:
            stats['missed'] += 1
            missed.append({'id': key, **answer, 'found_instead': sorted(after),
                           'present_before': signal in before})
    controls_measured = 0
    for page in exam['control_pages']:
        signals = measure(page['html'], page['id'])
        if signals is not None:
            controls_measured += 1
            fps.extend({'control_page': page['id'], 'signal': signal} for signal in sorted(signals))
    total = len(exam['mutants'])
    return {
        'mode': 'mutant-exam', 'seed': seed, 'mutants': total,
        'control_pages': len(exam['control_pages']), 'controls_measured': controls_measured,
        'pairs_measured': killed + len(missed), 'baseline_hits': conflicts,
        'incomplete': bool(failures), 'measurement_errors': failures,
        'killed': killed, 'missed': len(missed), 'missed_detail': missed,
        'kill_rate': round(killed / total, 4) if total and not failures else None,
        'false_positives': fps, 'per_operator': per_op,
        'note': _NOTE_EXAM['es' if lang == 'es' else 'en'],
    }


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--seed', type=int, default=7, help='exam id (same seed, same exam)')
    ap.add_argument('--n', type=int, default=12, help='number of mutants')
    from .a11yi18n import available as _locales   # F06: los packs presentes,
    ap.add_argument('--lang', default='en', choices=_locales())  # no una lista fija
    ap.add_argument('--out', help='directory: writes each page + answers.json '
                                  '(sealed log) for external examiners')
    a = ap.parse_args(argv)
    if a.n < 1:
        ap.error('--n must be a positive integer (0 mutants is not an exam)')
    report = run_exam(a.seed, a.n, lang=a.lang)
    if a.out:
        exam = generate(a.seed, a.n)
        os.makedirs(a.out, exist_ok=True)
        for item in exam['mutants'] + exam['control_pages']:
            with open(os.path.join(a.out, item['id'] + '.html'), 'w',
                      encoding='utf-8') as f:
                f.write(item['html'])
        pairs = []
        for index, item in enumerate(exam['mutants']):
            before = item['id'] + '-before.html'
            with open(os.path.join(a.out, before), 'w', encoding='utf-8') as f:
                f.write(_source(a.seed, index)[0])
            pairs.append({'before': before, 'after': item['id'] + '.html'})
        with open(os.path.join(a.out, 'answers.json'), 'w', encoding='utf-8') as f:
            json.dump({'seed': a.seed, 'pairs': pairs,
                       'sealed': [dict(i['sealed'], id=i['id'])
                                  for i in exam['mutants']]}, f, indent=1)
        report['out'] = a.out
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 1 if report['incomplete'] else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
