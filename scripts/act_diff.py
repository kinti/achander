#!/usr/bin/env python3
"""Compare ACT manifests without changing the published report or its lock."""
import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

MANIFEST = 'content-assets/wcag-act-rules/testcases.json'
PIN = json.loads((Path(__file__).resolve().parents[1] / 'tests/act_failures_locked.json')
                 .read_text(encoding='utf-8'))['corpus_commit']


def read(source):
    path = Path(source)
    if path.is_dir():
        return (path / MANIFEST).read_bytes()
    if path.is_file():
        return path.read_bytes()
    if len(source) != 40 or any(c not in '0123456789abcdef' for c in source):
        raise ValueError('Expected a local manifest, checkout or full Git commit')
    url = f'https://raw.githubusercontent.com/w3c/wcag-act-rules/{source}/{MANIFEST}'
    with urllib.request.urlopen(url, timeout=40) as response:
        return response.read()


def index(data):
    cases = {}
    for case in json.loads(data)['testcases']:
        key = case['ruleId'], case['url']
        if key in cases:
            raise ValueError(f'Duplicate ACT case: {key!r}')
        cases[key] = case
    if not cases:
        raise ValueError('Empty ACT manifest')
    return cases


# Only the watch step can acknowledge this exact pair of manifests.
# The measurement, EARL export and case lock still use PIN.
REVIEWED = (
    '1f9310fad58e424486d87e8a256d0405291c6d2757682c9ca800cbe6851b325e',
    '4f318823979da744d32bbe61d039925a9406e6f6ed5fe1f98e9747ff6144a924',
)
EXTRA = {
    '7dd9f45c0bcd592473aa23d12cc47f4413ef20ac.html': 'failed',
    'b1eaa7fd41517bbc520bbf516dd0b0451152f416.html': 'passed',
}


def reviewed_additions(old, new, hashes):
    if hashes != REVIEWED or len(new) != len(old) + 2:
        return False
    if any(new.get(key) != case for key, case in old.items()):
        return False
    if __package__:
        from .act_report import REGLA_SEÑALES as mapped
    else:
        from act_report import REGLA_SEÑALES as mapped
    prefix = 'https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/5effbb/'
    extra = {key: new[key]['expected'] for key in new.keys() - old.keys()}
    return '5effbb' not in mapped and extra == {
        ('5effbb', prefix + name): expected for name, expected in EXTRA.items()}


def compare(before, after, watch=False):
    old, new = index(before), index(after)
    for label, data in [('Pinned', before), ('Candidate', after)]:
        print(label, hashlib.sha256(data).hexdigest())
    if before == after:
        return 0
    added = new.keys() - old.keys()
    removed = old.keys() - new.keys()
    changed = {k for k in old.keys() & new.keys() if old[k] != new[k]}
    print(f'Added {len(added)}, removed {len(removed)}, modified {len(changed)}')
    for key in sorted(added | removed | changed):
        a, b = old.get(key, {}), new.get(key, {})
        fields = sorted(f for f in a.keys() | b.keys() if a.get(f) != b.get(f) or (f in a) != (f in b))
        print(json.dumps([*key, a.get('expected'), b.get('expected'), fields], ensure_ascii=True))
    if watch and reviewed_additions(old, new, tuple(
            hashlib.sha256(data).hexdigest() for data in (before, after))):
        print('::warning::Two unmapped 5effbb cases await supplementary review. See docs/ACT-COVERAGE.md.')
        return 0
    print('Manifest drift. Review the diff and rerun ACT before updating the report and lock.')
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', nargs='?', default='23a5763dabf173219e14447635e7f7b66641671c',
                        help='Checkout, JSON file or W3C commit (default: run 49643473169)')
    parser.add_argument('--before', default=PIN)
    parser.add_argument('--watch', action='store_true',
                        help='Allow only the documented unmapped 5effbb additions')
    args = parser.parse_args()
    try:
        return compare(read(args.before), read(args.candidate), watch=args.watch)
    except (OSError, ValueError, KeyError, TypeError) as err:
        print('Cannot compare ACT manifests:', err, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
