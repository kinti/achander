"""Re-audit the immutable historical examples with the local static engine only."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bench.panel import DIGEST, read_panel
from a11y_toolkit import __version__
from a11y_toolkit.a11yaudit import audit_html, explicit_finding


def measure(row, corpus):
    url = row['example']
    prefix = 'https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/'
    if not url.startswith(prefix):
        raise ValueError(f'Unexpected example URL: {url}')
    file = (corpus / url.split('/WAI/', 1)[1]).resolve()
    file.relative_to(corpus.resolve())
    data = file.read_bytes()
    if hashlib.sha256(data).hexdigest() != row['sha256']:
        raise ValueError(f'HTML digest mismatch: {url}')
    report = audit_html(data.decode('utf-8'), url, lang='en')
    if (report.get('error') or report.get('coverage_truncated') or
            report.get('measurement_status') == 'unmeasured' or report.get('mode') != 'static'):
        raise ValueError(f'Incomplete static audit: {url}')
    matches = [f for f in report['findings'] if f['criterion'].split()[0] == row['criterion']]
    if any(f['severity'] not in ('high', 'medium', 'low') for f in matches):
        raise ValueError(f'Unexpected severity: {url}')
    explicit = any(explicit_finding(f) for f in matches)
    result = {k: row[k] for k in ('example', 'sha256', 'criterion', 'act_rule', 'expected', 'status')}
    result.update(match='explicit' if explicit else 'review_only' if matches else 'neither',
                  signals=[f['signal'] for f in matches], score=report['score'])
    return result


def summarize(rows):
    counts = {}
    for key, failed in (('failures', True), ('controls', False)):
        group = [r for r in rows if (r['expected'] == 'failed') == failed]
        counts[key] = dict(total=len(group), **{
            label: sum(r['match'] == label for r in group)
            for label in ('explicit', 'review_only', 'neither')})
    return counts


def run(corpus):
    rows = [measure(r, corpus) for r in read_panel()]
    sources = {}
    for pattern in ('a11y_toolkit/*.py', 'a11y_toolkit/locales/*.json', 'bench/static_panel.py', 'bench/panel.py'):
        for file in sorted(ROOT.glob(pattern)):
            sources[file.relative_to(ROOT).as_posix()] = hashlib.sha256(file.read_bytes()).hexdigest()
    return dict(mode='static', engine_version=__version__, panel_sha256=DIGEST,
                source_digests=sources, all_examples=summarize(rows),
                approved_examples=summarize([r for r in rows if r['status'] == 'approved']), rows=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('corpus', type=Path, help='Local wcag-act-rules repository root')
    args = parser.parse_args()
    try:
        result = run(args.corpus)
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    print(json.dumps(result, indent=2, ensure_ascii=False))
