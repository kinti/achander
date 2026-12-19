"""Local review evidence for three ACT rules. Never produces an automatic verdict."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import unicodedata

from .a11yaudit import MAX_HTML, audit_html

RULES = ('0va7u6', 'qt1vmo', 'c4a8a4')
MAX_IMAGE = 8 * 1024 * 1024


def _tokens(text):
    return set(re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', text).casefold()))


# Literal cues only. A generic name or a logo claim needs contextual review.
_CUES = {
    'en': ({'home', 'untitled', 'page', 'document'}, {'logo', 'logotype'}, {'search', 'results'}),
    'es': ({'inicio', 'sin título', 'página', 'documento'}, {'logo', 'logotipo'}, {'búsqueda', 'resultados'}),
    'gl': ({'inicio', 'sen título', 'páxina', 'documento'}, {'logo', 'logotipo'}, {'busca', 'resultados'}),
}


def _context(row, report):
    context = report.get('review_context', {})
    lang = context.get('language', '').lower().split('-')[0]
    row['declared_language'] = lang
    cues = _CUES.get(lang)
    hints = []
    if row['rule'] == 'c4a8a4':
        title, heading = _tokens(row['title']), _tokens(row['h1'])
        row['heading_terms_missing_from_title'] = sorted(heading - title)[:25]
        if cues:
            if ' '.join(unicodedata.normalize('NFKC', row['title']).casefold().split()) in cues[0]:
                hints.append('generic_title')
            if heading & cues[2] and not title & cues[2]:
                hints.append('search_context_only_in_heading')
    else:
        details = context.get('images', {}).get(row['question_id'], {})
        roles = details.get('roles', [])
        row['ancestor_roles'] = roles
        if details.get('logo_property'):
            hints.append('author_logo_property')
        if cues and _tokens(row.get('accessible_name', '')) & cues[1]:
            hints.append('logo_term_in_name')
        if set(roles) & {'button', 'link'}:
            hints.append('check_control_purpose')
        if row.get('ocr_agreement') in ('different', 'incomplete', 'truncated'):
            hints.append('inspect_ocr_disagreement')
    row['review_hints'] = hints


STRATEGIES = {
    'block': ['--psm', '6'],
    'sparse': ['--psm', '11'],
    'sauvola': ['--psm', '6', '-c', 'thresholding_method=2'],
}


def read_image(path, language, compare=False):
    """Use only the reviewer-supplied local raster. No URL or HTML path resolution."""
    if not re.fullmatch(r'[a-z]{3}(?:\+[a-z]{3}){0,3}', language):
        raise ValueError('invalid_ocr_language')
    with Path(path).open('rb') as stream:
        raw = stream.read(MAX_IMAGE + 1)
    if len(raw) > MAX_IMAGE or not raw.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff')):
        raise ValueError('invalid_raster')
    evidence = {'image_sha256': hashlib.sha256(raw).hexdigest(), 'ocr_language': language}
    primary = _recognize(raw, language, 'block')
    evidence.update(primary)
    if compare:
        readings = {'block': primary}
        for strategy in ('sparse', 'sauvola'):
            readings[strategy] = _recognize(raw, language, strategy)
        evidence['readings'] = readings
        if any(r['ocr_status'] == 'unavailable' for r in readings.values()):
            agreement = 'incomplete'
        elif any(r['ocr_truncated'] for r in readings.values()):
            agreement = 'truncated'
        elif all(r['ocr_status'] == 'empty' for r in readings.values()):
            agreement = 'all_empty'
        elif len({r['ocr_text'] for r in readings.values()}) == 1:
            agreement = 'same_text'
        else:
            agreement = 'different'
        evidence['ocr_agreement'] = agreement
    return evidence


def _recognize(raw, language, strategy):
    evidence = {}
    try:
        run = subprocess.run(['tesseract', 'stdin', 'stdout', '-l', language,
                              *STRATEGIES[strategy], 'tsv'],
                             input=raw, capture_output=True, timeout=12, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        return dict(evidence, ocr_status='unavailable', reason=type(exc).__name__)
    lines = run.stdout.decode('utf-8', 'replace').splitlines()
    if not lines or not lines[0].endswith('conf\ttext'):
        return dict(evidence, ocr_status='unavailable', reason='invalid_tsv')
    words, confidence = [], []
    for line in lines[1:]:
        cols = line.split('\t', 11)
        if not cols or cols[0] != '5':
            continue
        try:
            value = float(cols[10])
            word = cols[11].strip()
        except (ValueError, IndexError):
            return dict(evidence, ocr_status='unavailable', reason='invalid_word')
        if word:
            words.append(word)
            if 0 <= value <= 100:
                confidence.append(value)
    text = ' '.join(words)
    return dict(evidence, ocr_status='text' if text else 'empty', ocr_text=text[:600],
                word_count=len(words), median_word_confidence=median(confidence) if confidence else None,
                ocr_truncated=len(text) > 600)


def collect(report, assets=None, language='eng', rules=RULES, *, compare=False):
    assets = assets or {}
    if report.get('error') or report.get('mode') != 'static':
        raise ValueError('static_audit_required')
    questions = [q for q in report['questions'] if q['rule'] in rules]
    allowed = {q['question_id'] for q in questions if q['rule'] != 'c4a8a4'}
    if set(assets) - allowed:
        raise ValueError('unknown_image_question')
    rows, cache = [], {}
    for q in questions:
        qid = q['question_id']
        row = dict(question_id=qid, rule=q['rule'], selector=q['selector'], result='cantTell')
        if q['rule'] == 'c4a8a4':
            excerpt = report.get('review_excerpt', '')
            row.update(title=q['title'], h1=q['h1'], excerpt=excerpt,
                       shared_tokens=sorted(_tokens(q['title']) & _tokens(excerpt)))
        else:
            row['ocr_status'] = 'not_supplied'
            if qid in assets:
                path = Path(assets[qid])
                if path not in cache:
                    cache[path] = read_image(path, language, compare)
                row.update(cache[path])
            if q['rule'] == 'qt1vmo':
                row.update(accessible_name=q['accessible_name'], name_source=q['name_source'])
                if row['ocr_status'] == 'text':
                    row['shared_tokens'] = sorted(_tokens(q['accessible_name']) & _tokens(row['ocr_text']))
        _context(row, report)
        rows.append(row)
    return dict(format='achander-review-evidence/1', engine_version=report['engine_version'],
                source_sha256=report['source_sha256'], evidence=rows,
                image_questions_omitted=report.get('questions_truncated', 0) if '0va7u6' in rules else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('html', type=Path)
    parser.add_argument('--rule', choices=RULES, action='append')
    parser.add_argument('--image', action='append', default=[], metavar='QUESTION_ID=PATH')
    parser.add_argument('--compare-ocr', action='store_true')
    parser.add_argument('--ocr-lang', default='eng')
    args = parser.parse_args()
    try:
        assets = {}
        for pair in args.image:
            key, value = pair.split('=', 1)
            if not value or key in assets:
                raise ValueError('invalid_image_mapping')
            assets[key] = value
        with args.html.open(encoding='utf-8', newline='') as stream:
            report = audit_html(stream.read(MAX_HTML + 1), review_context=True)
        result = collect(report, assets, args.ocr_lang, args.rule or RULES, compare=args.compare_ocr)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return int(any(row.get('ocr_status') == 'unavailable' or row.get('ocr_agreement') == 'incomplete'
                   for row in result['evidence']))


if __name__ == '__main__':
    raise SystemExit(main())
