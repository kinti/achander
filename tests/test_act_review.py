"""Integrity and independence of supplementary review replay."""
import copy
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import act_review as review

bundle = json.loads((ROOT / 'docs/act-supplement-reviews.json').read_text(encoding='utf-8'))
commit = bundle['revision']
queue = {(row['rule'], row['source']): row for row in bundle['records']}
assert len(queue) == 430 and len({r for r, u in queue}) == 38
assert not {r for r, u in queue}.intersection(review.act_report.REGLA_SEÑALES)
assert len(review.replay(queue, bundle, commit)) == 430
for change in ('wrong hash', 'duplicate', 'missing', 'reference', 'missing observation', 'wrong revision'):
    bad = copy.deepcopy(bundle)
    row = bad['records'][0]
    if change == 'wrong hash':
        row['sha256'] = '0' * 64
    elif change == 'duplicate':
        bad['records'].append(row)
    elif change == 'missing':
        bad['records'].pop()
    elif change == 'reference':
        row['initial']['expected'] = 'passed'
    elif change == 'missing observation':
        row['initial']['observation'] = ' '
    else:
        bad['revision'] = 'other'
    try:
        review.replay(queue, bad, commit)
    except ValueError:
        continue
    raise AssertionError(change)


def target(name, checks, applicable=True):
    return dict(id=name, applicable=applicable, checks=checks, observation='Observed in the test document')


def exercise(spec):
    keys = list(spec['inputs'] or spec['expectations'])
    passed = dict.fromkeys(keys, 'passed')
    failed = dict.fromkeys(keys, 'failed')
    assert review.target_result(spec, target('a', {})) == 'cantTell'
    assert review.target_result(spec, target('a', {}, False)) == 'inapplicable'
    assert review.target_result(spec, target('a', {}, None)) == 'cantTell'
    assert review.target_result(spec, target('a', passed)) == 'passed'
    assert review.target_result(spec, target('a', failed)) == 'failed'
    if len(keys) > 1:
        decisive = 'passed' if spec['inputs'] else 'failed'
        assert review.target_result(spec, target('a', {keys[0]: decisive})) == decisive
        assert review.target_result(spec, target('a', {keys[0]: 'cantTell'})) == 'cantTell'


specs = {'a': dict(inputs=[], expectations=['first', 'second']), 'b': dict(inputs=['a', 'c'])}
for spec in specs.values():
    exercise(spec)
page = dict(rule='b', source='example.html', complete=True, targets=[])
assert review.evaluate(specs, page)['outcome'] == 'inapplicable'
page['targets'].append(target('one', {'a': 'passed'}))
assert review.evaluate(specs, page)['outcome'] == 'passed'
page['complete'] = False
assert review.evaluate(specs, page)['outcome'] == 'cantTell'
page['targets'].append(target('two', {'a': 'failed', 'c': 'inapplicable'}))
assert review.evaluate(specs, page)['outcome'] == 'failed'
for invalid in [target('one', {}), target('three', {'expected': 'passed'}),
                target('three', {'a': 'passed'}, False), target('three', {'a': 'maybe'})]:
    try:
        review.evaluate(specs, dict(page, targets=page['targets'] + [invalid]))
    except ValueError:
        continue
    raise AssertionError(invalid)

if os.environ.get('A11Y_ACT_REPO'):
    repo = Path(os.environ['A11Y_ACT_REPO'])
    cases = json.loads((repo / 'content-assets/wcag-act-rules/testcases.json').read_text(encoding='utf-8'))['testcases']
    if review.revision(repo) == commit:
        targets = review.build_queue(repo, cases)
        assert targets == review.build_queue(repo, [dict(c, expected='inapplicable') for c in cases])
        procedures = review.procedures(repo, targets)
        assert len(procedures) == 38
        assert sum(bool(s['inputs']) for s in procedures.values()) == 8
        assert len(procedures['36b590']['expectations']) == 3
        for spec in procedures.values():
            exercise(spec)
        # Missing evidence must never infer a pass from the reference label.
        pending = [dict(rule=r, source=u, complete=False, targets=[]) for r, u in targets]
        assert len(pending) == 430
        assert all(result['outcome'] == 'cantTell'
                   for result in review.evaluate_batch(procedures, pending))
        # Exercise all composite procedures with synthetic atomic checks.
        batch = []
        for rid, spec in procedures.items():
            checks = {} if spec['inputs'] else dict.fromkeys(spec['expectations'], 'passed')
            batch.append(dict(rule=rid, source='demo@1', complete=True,
                              targets=[target('#sample', checks)]))
        computed = review.evaluate_batch(procedures, batch)
        assert len(computed) == 38 and all(r['outcome'] == 'passed' for r in computed)
        assert sum(bool(r.get('reused')) for r in computed) == 8
        reviews = review.replay(targets, bundle, commit)
        rows = review.compare(cases, targets, reviews)
        assert len(rows) == 430
        assert sum(r['kind'] == 'composite' for r in rows) == 77
        assert all(t['inputs'] for t in targets.values() if t['kind'] == 'composite')
        assert sum(r['initial'] == r['reference'] for r in rows) == 418
        differences = [(r['rule'], r['reference'], r['reviewed']) for r in rows if r['reviewed'] != r['reference']]
        assert differences == [('80af7b', 'passed', 'failed')], differences
print('Supplementary ACT evidence verified')

# No page-level or cross-snapshot evidence can stand in for a target.
atomic = dict(rule='a', source='sample@1', complete=True, targets=[
    target('one', {'first': 'passed', 'second': 'passed'}),
    target('two', {'first': 'failed'}),
    target('three', {}, False),
])
composite = dict(rule='b', source='sample@1', complete=True, targets=[
    target('one', {}), target('two', {'c': 'failed'}),
    target('three', {'c': 'passed'}), target('four', {}),
])
original = copy.deepcopy(composite)
other = dict(composite, source='sample@2')
joined, separate, single = review.evaluate_batch(specs, [composite, other, atomic])
assert joined['targets'] == dict(one='passed', two='failed', three='passed', four='cantTell')
assert joined['outcome'] == single['outcome'] == 'failed'
assert joined['reused']['three'] == {'a': 'inapplicable'}
assert separate['reused'] == {} and separate['outcome'] == 'cantTell'
assert review.evaluate_batch(specs, [atomic, composite])[1] == joined
assert original == composite
for invalid in [[], [atomic, atomic], [None], [dict(atomic, rule='unknown')],
                [atomic, dict(composite, targets=[target('one', {'a': 'failed'})])]]:
    try:
        review.evaluate_batch(specs, invalid)
    except ValueError:
        continue
    raise AssertionError(invalid)
try:
    json.loads('{"a":"failed","a":"passed"}', object_pairs_hook=review._unique_fields)
except ValueError:
    pass
else:
    raise AssertionError('Duplicate evidence was accepted')
print('Target-level ACT evidence joins verified')
