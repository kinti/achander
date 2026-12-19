"""Replay the three approved semantic ACT rules from a trusted local ACT clone."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from a11y_toolkit.a11ysemantic import collect, RULES
from scripts import act_report as act

PIN = '1255390731136befaf5935642af5e53d778739df'


def replay(repo, ocr=False, compare=False):
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repo, text=True).strip()
    if revision != PIN or subprocess.check_output(
            ['git', 'status', '--porcelain', '--', 'content-assets/wcag-act-rules'], cwd=repo):
        raise ValueError('expected clean pinned corpus')
    base = repo / 'content-assets/wcag-act-rules'
    cases = json.loads((base / 'testcases.json').read_text(encoding='utf-8'))['testcases']
    records, invalid = act._cargar_respuestas(str(ROOT / 'docs/act-oracle-review-records.json'))
    if invalid:
        raise ValueError('invalid review archive')
    rows, counts, agreement = [], Counter(), Counter()
    for case in cases:
        rid = case['ruleId']
        if rid not in RULES:
            continue
        path = (base / case['relativePath']).resolve()
        path.relative_to(base.resolve())
        html = path.read_bytes().decode('utf-8')
        report = act.audit_html(html, url=case['url'], review_context=True)
        signals = act.REGLA_SEÑALES[rid]
        auto = act._outcome_preguntas(report, signals)[0]
        assets = {}
        if ocr or compare:
            for q in report['questions']:
                if q['rule'] != rid:
                    continue
                src = urlsplit(q.get('src', '')).path
                prefix = '/WAI/content-assets/wcag-act-rules/test-assets/'
                if src.startswith(prefix) and src.lower().endswith(('.jpg', '.jpeg', '.png')):
                    asset = (base / 'test-assets' / src[len(prefix):]).resolve()
                    asset.relative_to((base / 'test-assets').resolve())
                    assets[q['question_id']] = asset
        evidence = collect(report, assets, rules=(rid,), compare=compare)
        for item in evidence['evidence']:
            counts[item.get('ocr_status', 'title')] += 1
            if 'ocr_agreement' in item:
                agreement[item['ocr_agreement']] += 1
        record = act._current_record(records, report, signals)
        outcome = act._outcome_oraculo(record, signals, act._omitted_questions(report, signals))[0] if record else auto
        rows.append(dict(rule=rid, source=case['url'], automatic=auto, replay=outcome,
                         expected='earl:' + case['expected'], evidence=evidence))
    if Counter(r['rule'] for r in rows) != {'0va7u6': 15, 'qt1vmo': 16, 'c4a8a4': 7}:
        raise ValueError('unexpected corpus sizes')
    return dict(revision=revision, cases=len(rows), observations=counts, agreement=agreement,
                automatic=Counter(r['automatic'] for r in rows),
                replay_matches=sum(r['replay'] == r['expected'] for r in rows), rows=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', type=Path)
    parser.add_argument('--ocr', action='store_true')
    parser.add_argument('--compare-ocr', action='store_true')
    args = parser.parse_args()
    result = replay(args.repo, args.ocr, args.compare_ocr)
    print(json.dumps(result, indent=2))
    sys.exit(int(result['replay_matches'] != result['cases'] or result['observations']['unavailable'] > 0
                 or result['agreement']['incomplete'] > 0))
