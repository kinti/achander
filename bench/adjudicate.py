"""Combine independent labels without exposing engine predictions to reviewers."""
import argparse
from itertools import combinations
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bench.holdout import LABELS, digest, index


def combine(manifest, first, second, decisions):
    cases = index(manifest, {'id', 'target', 'sha256', 'criterion'})
    keys = {'id', 'label', 'observation'}
    left, right = index(first, keys), index(second, keys)
    if left.keys() != cases.keys() or right.keys() != cases.keys():
        raise ValueError('incomplete or unexpected reviewer assignments')
    conflicts = [key for key in cases if left[key]['label'] != right[key]['label']]
    third = {} if decisions == [] else index(decisions, keys)
    if any(row['label'] not in LABELS for group in (left, right, third) for row in group.values()):
        raise ValueError('invalid label')
    if set(third) - set(conflicts):
        raise ValueError('unexpected adjudication')
    if set(conflicts) != set(third):
        return None, [key for key in conflicts if key not in third]
    return [dict(id=key, first=left[key]['label'], second=right[key]['label'],
                 decision=third.get(key, left[key])['label']) for key in cases], []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('manifest', 'first', 'second'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--decisions', type=Path)
    parser.add_argument('--reviewers', nargs='+', required=True, help='Distinct pseudonyms in file order')
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    try:
        paths = {k: getattr(args, k) for k in ('manifest', 'first', 'second', 'decisions') if getattr(args, k)}
        forms = [v for k, v in paths.items() if k != 'manifest']
        reviewers = [name.strip().casefold() for name in args.reviewers]
        if len(reviewers) != len(forms) or not all(reviewers) or len(set(reviewers)) != len(forms):
            raise ValueError('one distinct reviewer pseudonym per submission required')
        if any(a.samefile(b) for a, b in combinations(forms, 2)):
            raise ValueError('separate reviewer files required')
        blobs = {k: v.read_bytes() for k, v in paths.items()}
        hashes = {k: digest(v) for k, v in blobs.items()}
        if hashes['manifest'] != args.manifest_sha256:
            raise ValueError('manifest differs from registration')
        records = {k: json.loads(v) for k, v in blobs.items()}
        records.setdefault('decisions', [])
        gold, pending = combine(**records)
        if gold is None:
            print(json.dumps({'pending_ids': pending, 'reviewers': reviewers, 'hashes': hashes}, indent=2))
            return 1
        data = (json.dumps(gold, indent=2) + '\n').encode()
        with args.out.open('xb') as stream:
            stream.write(data)
        print(json.dumps({'reviewers': reviewers, 'hashes': hashes, 'gold_sha256': digest(data), 'cases': len(gold)}, indent=2))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
