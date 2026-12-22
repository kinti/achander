"""Cluster-bootstrap intervals for the bench rates (VALIDATION.md).

The scorer in holdout.py returns point estimates. Before generalizing to
websites, the rates must travel with paired uncertainty intervals resampled
by independent site or template cluster. This module implements exactly that
resampling: clusters are drawn with replacement, every rate is recomputed per
replicate, and the 2.5/97.5 percentiles form the interval. A fixed seed is
mandatory (published numbers must be reproducible). Any unmeasured row keeps
suppressing all three rates — an interval over an incomplete panel would
fake precision the sample does not have.

Run: python3 bench/intervals.py manifest.json gold.json predictions.json
       --cluster site --seed 20261222 [--replicates 10000]
"""
import argparse
import json
import random
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bench.holdout import index, LABELS, OUTCOMES  # noqa: E402


def rates(counts):
    failures, controls = counts['failure'], counts['control']
    tp, fp = failures['alert'], controls['alert']
    return dict(alert_recall=tp / sum(failures.values()),
                control_alert_rate=fp / sum(controls.values()),
                alert_precision=tp / (tp + fp) if tp + fp else None)


def collect(cases, labels, results):
    """Per-cluster (verdict, alert?) observations plus the cluster of each."""
    rows, clusters = [], {}
    for key, case in cases.items():
        cluster = case.get('cluster', '').strip()
        if not cluster:
            raise ValueError('case %s has no cluster column: intervals refuse '
                             'to invent one (add site or template ids)' % key)
        clusters.setdefault(cluster, 0)
        clusters[cluster] += 1
        verdict = labels[key]['decision']
        outcome = results[key]['outcome']
        if outcome == 'unmeasured':
            raise ValueError('unmeasured row %s: intervals refuse an '
                             'incomplete panel (they would fake precision)' % key)
        alert = outcome == 'alert'
        rows.append((cluster, verdict, alert))
    return rows, clusters


def intervals(manifest, gold, predictions, cluster_field='cluster', seed=None,
              replicates=10000):
    identity = {'id', 'sha256', 'target', 'criterion', cluster_field}
    cases = index(manifest, identity)
    labels = index(gold, {'id', 'first', 'second', 'decision'})
    # predictions carry no cluster: the site/template id belongs to the panel,
    # never to the engine's own rows
    results = index(predictions, {'id', 'sha256', 'target', 'criterion', 'outcome'})
    if cases.keys() != labels.keys() or cases.keys() != results.keys():
        raise ValueError('case sets differ')
    rows, clusters = collect(cases, labels, results)
    if seed is None:
        raise ValueError('--seed is mandatory: published intervals must be reproducible')
    rng = random.Random(seed)
    names = sorted(clusters)
    if len(names) < 2:
        raise ValueError('need at least 2 clusters to resample (got %d)' % len(names))
    by_cluster = {}
    for cluster, verdict, alert in rows:
        by_cluster.setdefault(cluster, []).append((verdict, alert))

    def one_draw():
        counts = {label: dict.fromkeys(sorted(OUTCOMES), 0) for label in sorted(LABELS)}
        for name in rng.choices(names, k=len(names)):
            for verdict, alert in by_cluster[name]:
                counts[verdict]['alert' if alert else 'silent'] += 1
        # a draw may land on clusters with no failures or no controls: that
        # replicate has no rate (None, dropped), same as the scorer refuses
        try:
            return rates(counts)
        except ZeroDivisionError:
            return {k: None for k in ('alert_recall', 'control_alert_rate', 'alert_precision')}

    # point estimate over the OBSERVED clusters (no resampling):
    observed = {label: dict.fromkeys(sorted(OUTCOMES), 0) for label in sorted(LABELS)}
    for cluster, verdict, alert in rows:
        observed[verdict]['alert' if alert else 'silent'] += 1
    point_rates = rates(observed)
    draws = {k: [] for k in point_rates}
    for _ in range(replicates):
        for k, v in one_draw().items():
            if v is not None:
                draws[k].append(v)
    out = dict(clusters=len(names), observations=len(rows), seed=seed,
               replicates=replicates)
    for k, point_value in point_rates.items():
        sample = sorted(draws[k])
        if sample:
            out[k] = {'point': round(point_value, 4),
                      'ci95': [round(sample[int(.025 * (len(sample) - 1))], 4),
                               round(sample[int(.975 * (len(sample) - 1))], 4)]}
        else:
            out[k] = {'point': round(point_value, 4), 'ci95': None}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ('manifest', 'gold', 'predictions'):
        ap.add_argument(name)
    ap.add_argument('--cluster', default='cluster',
                    help='manifest column holding the site/template id')
    ap.add_argument('--seed', type=int, required=True,
                    help='mandatory: reproducible resampling')
    ap.add_argument('--replicates', type=int, default=10000)
    a = ap.parse_args()
    load = lambda p: json.load(open(p, encoding='utf-8'))  # noqa: E731
    print(json.dumps(intervals(load(a.manifest), load(a.gold), load(a.predictions),
                               cluster_field=a.cluster, seed=a.seed,
                               replicates=a.replicates),
                    ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
