"""Score a frozen, externally labelled target panel. See docs/VALIDATION.md."""
import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

LABELS = {'failure', 'control'}
OUTCOMES = {'alert', 'silent', 'review', 'unmeasured'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def index(rows, keys):
    if not isinstance(rows, list) or not rows:
        raise ValueError('expected a nonempty array')
    result = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != keys or not all(
                isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('invalid record')
        if row['id'] in result:
            raise ValueError('duplicate id')
        result[row['id']] = row
    return result


def score(manifest, gold, predictions):
    identity = {'id', 'sha256', 'target', 'criterion'}
    cases = index(manifest, identity)
    labels = index(gold, {'id', 'first', 'second', 'decision'})
    results = index(predictions, identity | {'outcome'})
    if cases.keys() != labels.keys() or cases.keys() != results.keys():
        raise ValueError('case sets differ')
    seen = set()
    counts = {label: dict.fromkeys(sorted(OUTCOMES), 0) for label in sorted(LABELS)}
    first, second = Counter(), Counter()
    disagreements, exceptions = [], []
    for key, case in cases.items():
        unit = (case['sha256'], case['target'], case['criterion'])
        if (unit in seen or not re.fullmatch('[a-f0-9]{64}', unit[0])
                or not re.fullmatch(r'[1-4]\.\d+\.\d+', unit[2])):
            raise ValueError('invalid or duplicate observation: ' + key)
        seen.add(unit)
        row, result = labels[key], results[key]
        a, b, verdict = row['first'], row['second'], row['decision']
        if not {a, b, verdict} <= LABELS or (a == b and a != verdict):
            raise ValueError('invalid adjudication: ' + key)
        first[a] += 1
        second[b] += 1
        if a != b:
            disagreements.append(key)
        outcome = result['outcome']
        if outcome not in OUTCOMES or any(case[k] != result[k] for k in identity):
            raise ValueError('invalid prediction or changed target: ' + key)
        counts[verdict][outcome] += 1
        if outcome != ('alert' if verdict == 'failure' else 'silent'):
            exceptions.append(key)
    n = len(cases)
    agreement = (n - len(disagreements)) / n
    chance = sum(first[k] * second[k] for k in LABELS) / n**2
    failures, controls = counts['failure'], counts['control']
    if not sum(failures.values()) or not sum(controls.values()):
        raise ValueError('both failures and controls required')
    missing = failures['unmeasured'] + controls['unmeasured']
    tp, fp = failures['alert'], controls['alert']
    return dict(observations=n, counts=counts, disagreements=disagreements, exceptions=exceptions,
                agreement=agreement, kappa=(agreement - chance) / (1 - chance) if chance < 1 else None,
                complete=not missing,
                alert_recall=tp / sum(failures.values()) if not missing else None,
                control_alert_rate=fp / sum(controls.values()) if not missing else None,
                alert_precision=tp / (tp + fp) if not missing and tp + fp else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('manifest', 'gold', 'predictions'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--profile', required=True, help='engine, build and configuration')
    args = parser.parse_args()
    try:
        blobs = {k: getattr(args, k).read_bytes() for k in ('manifest', 'gold', 'predictions')}
        if digest(blobs['manifest']) != args.manifest_sha256:
            raise ValueError('manifest differs from registration')
        report = score(**{k: json.loads(v) for k, v in blobs.items()})
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    report.update(profile=args.profile, hashes={k: digest(v) for k, v in blobs.items()})
    print(json.dumps(report, indent=2))
    return 0 if report['complete'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
