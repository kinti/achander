"""Fingerprint all static findings and scores for the pinned ACT regression corpus."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11yaudit import audit_html

MANIFEST = '1f9310fad58e424486d87e8a256d0405291c6d2757682c9ca800cbe6851b325e'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(root):
    root = root.resolve()
    manifest = (root / 'content-assets/wcag-act-rules/testcases.json').read_bytes()
    if digest(manifest) != MANIFEST:
        raise ValueError('Unexpected ACT manifest')
    rows = {}
    for case in json.loads(manifest)['testcases']:
        url = case['url']
        file = (root / url.split('/WAI/', 1)[1]).resolve()
        file.relative_to(root)
        data = file.read_bytes()
        report = audit_html(data.decode('utf-8'), url, lang='en')
        if (report.get('error') or report.get('coverage_truncated') or report.get('mode') != 'static'
                or report.get('measurement_status') == 'unmeasured'):
            raise ValueError(f'Incomplete audit for {url}')
        evidence = json.dumps([report['findings'], report['score']], sort_keys=True).encode()
        key = case['ruleId'] + '/' + case['testcaseId']
        if key in rows:
            raise ValueError(f'Duplicate case {key}')
        rows[key] = [case['expected'], digest(data), digest(evidence)]
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('corpus', type=Path)
    try:
        results = run(parser.parse_args().corpus)
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    print(json.dumps(results, sort_keys=True, indent=2))
