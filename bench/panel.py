"""Recount the published criterion panel. Never interpret these as node matches."""
import csv
import hashlib
import io
import json
from pathlib import Path

PANEL = Path(__file__).resolve().parents[1] / 'docs/criterion-panel-2026-12-12.csv'
DIGEST = '17f9ba0f512604ec2be38b0dd39b21c3bcd064d29f0acd4226262d2e2e78e6b4'
ENGINES = ('achander', 'alfa', 'qualweb', 'accesslint', 'axe', 'ibm', 'htmlcs')


def read_panel(path=PANEL):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError('Historical panel changed. Register a separate revision.')
    return list(csv.DictReader(io.StringIO(data.decode('utf-8'))))


def summarize(rows):
    failures = [r for r in rows if r['expected'] == 'failed']
    controls = [r for r in rows if r['expected'] != 'failed']

    def hits(group, engine, code='D/'):
        return {r['example'] for r in group if r[engine].startswith(code)}

    if len({r['example'] for r in rows}) != len(rows):
        raise ValueError('duplicate example')
    detected = {k: hits(failures, k) for k in ENGINES}
    profiles = {}
    for k, cases in detected.items():
        others = set().union(*(v for name, v in detected.items() if name != k))
        profiles[k] = dict(explicit=len(cases), review_only=len(hits(failures, k, 'R/')),
                           controls=len(hits(controls, k)),
                           controls_review_only=len(hits(controls, k, 'R/')),
                           exclusive=sorted(cases - others),
                           added_over_axe=sorted(cases - detected['axe']),
                           missed_vs_axe=sorted(detected['axe'] - cases))
    return dict(failures=len(failures), controls=len(controls),
                distinct_html=len({r['sha256'] for r in rows}), profiles=profiles,
                missed_by_all=sorted({r['example'] for r in failures} -
                                     set().union(*detected.values())))


def gap_inventory(rows, docs=PANEL.parent):
    """Trace historical misses to review records without crediting fresh detections."""
    missing = set(summarize(rows)['missed_by_all'])
    records = {}
    for kind, filename in [('oracle', 'act-oracle-review-records.json'),
                           ('supplement', 'act-supplement-reviews.json')]:
        for record in json.loads((docs / filename).read_text(encoding='utf-8'))['records']:
            subject = record.get('subject', record)
            url = subject['url'] if kind == 'oracle' else subject['source']
            if url not in missing:
                continue
            if url in records:
                raise ValueError('ambiguous review: ' + url)
            records[url] = (kind, subject['source_sha256'] if kind == 'oracle' else subject['sha256'])
    inventory = []
    for row in rows:
        if row['example'] not in missing:
            continue
        kind, sha = records.get(row['example'], (None, None))
        if sha != row['sha256']:
            raise ValueError('missing or changed review source: ' + row['example'])
        inventory.append(dict(review=kind, **{k: row[k] for k in (
            'act_rule', 'criterion', 'example', 'status', 'sha256', 'achander')}))
    return inventory


if __name__ == '__main__':
    data = read_panel()
    print(json.dumps(dict(sha256=DIGEST, historical_gaps=gap_inventory(data),
                          all_examples=summarize(data),
                          approved_examples=summarize([r for r in data if r['status'] == 'approved'])),
                     indent=2))
