"""Freeze a custodian sample into the reserved-evaluation file contract.

Implements the developer half of VALIDATION.md "Reserved evaluation
protocol v1": the INDEPENDENT CUSTODIAN decides the sample (sites,
components, failures and controls). This tool only freezes what the
custodian hands over, so no developer-side choice can shape the panel.

Input: a UTF-8 JSON array of custodian rows:
    [{"url": "https://…", "target": "css selector", "criterion": "1.4.3"},
     {"file": "snapshots/case.html", "target": "#x", "criterion": "2.4.7"}]
Output (never edited by hand afterwards):
    <out>/manifest.json   opaque id, sha256 of the frozen package, target,
                          criterion (the exact scorer keys)
    <out>/packages/<id>.json   the frozen bytes that were hashed: source
                          or fetched HTML plus freeze metadata
    <out>/reviewer-template.json    copy separately for each reviewer
    <out>/gold-template.json    legacy combined template
    <out>/predictions-template.json  same rows plus outcome for the
                          adapter run

Freeze metadata records when and how each package was captured so the
bytes can be re-verified, nothing more. Hashes do not establish
authorship or blindness; the custodian register does (VALIDATION.md).
"""
import argparse
import hashlib
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ID_PREFIX = 'case-'
CRITERION = re.compile(r'[1-4]\.\d+\.\d+')


def freeze(row):
    if set(row) - {'url', 'file', 'target', 'criterion'} or not row.get('target'):
        raise ValueError('row keys must be url|file, target, criterion')
    if not CRITERION.fullmatch(row['criterion']):
        raise ValueError('criterion must look like 1.4.3: ' + row['criterion'])
    if bool(row.get('url')) == bool(row.get('file')):
        raise ValueError('exactly one of url or file per row')
    if row.get('url'):
        request = urllib.request.Request(
            row['url'], headers={'User-Agent': 'achander-reserve/1.0 (validation freeze)'})
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read().decode('utf-8', errors='strict')
        origin = row['url']
    else:
        body = Path(row['file']).read_text(encoding='utf-8')
        origin = row['file']
    package = {
        'origin': origin,
        'captured_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'html': body,
    }
    blob = json.dumps(package, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(blob).hexdigest(), blob


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('sample', type=Path, help='custodian sample JSON array')
    parser.add_argument('out', type=Path, help='output directory (must not exist)')
    args = parser.parse_args()
    rows = json.loads(args.sample.read_text(encoding='utf-8'))
    if not isinstance(rows, list) or not rows:
        parser.error('sample must be a nonempty JSON array')
    if args.out.exists():
        parser.error('output directory already exists: freezing is one-shot')
    packages = args.out / 'packages'
    manifest, gold, predictions = [], [], []
    seen, captures, blobs = set(), {}, {}
    for row in rows:
        if not isinstance(row, dict) or set(row) not in (
                {'url', 'target', 'criterion'}, {'file', 'target', 'criterion'}
        ) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            parser.error('expected nonempty source, target and criterion strings')
        if not CRITERION.fullmatch(row['criterion']):
            parser.error('invalid criterion')
        source = ('url', row['url']) if 'url' in row else ('file', str(Path(row['file']).resolve()))
        if source not in captures:
            captures[source] = freeze(row)
        sha, blob = captures[source]
        unit = (sha, row['target'], row['criterion'])
        if unit in seen:
            parser.error('duplicate observation (same package, target, criterion)')
        seen.add(unit)
        cid = ID_PREFIX + hashlib.sha256(json.dumps(unit, separators=(',', ':')).encode()).hexdigest()[:24]
        if cid in blobs:
            parser.error('case identifier collision')
        blobs[cid] = blob
        manifest.append({'id': cid, 'sha256': sha,
                         'target': row['target'], 'criterion': row['criterion']})
        gold.append({'id': cid, 'first': '', 'second': '', 'decision': ''})
        predictions.append({'id': cid, 'sha256': sha, 'target': row['target'],
                            'criterion': row['criterion'], 'outcome': 'unmeasured'})
    args.out.mkdir(parents=True)
    packages.mkdir()
    for cid, blob in blobs.items():
        (packages / f'{cid}.json').write_bytes(blob)
    for name, data in (('manifest.json', manifest), ('gold-template.json', gold),
                       ('reviewer-template.json', [dict(id=r['id'], label='', observation='') for r in gold]),
                       ('predictions-template.json', predictions)):
        (args.out / name).write_text(
            json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    digest = hashlib.sha256(
        (args.out / 'manifest.json').read_bytes()).hexdigest()
    print(f'reserved {len(manifest)} cases in {args.out}')
    print(f'manifest sha256 (register with the third party): {digest}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
