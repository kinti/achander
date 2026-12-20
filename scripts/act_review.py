"""Build the supplementary ACT review queue and replay explicit observations.

The reference outcome is read only by compare(). A review never changes the
engine mapping, automatic report, audit score or detection lock.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import act_report  # noqa: E402

FORMAT = 'achander-act-review/1'
OUTCOMES = {'passed', 'failed', 'inapplicable', 'cantTell'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def revision(repo):
    return subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repo, text=True).strip()


def build_queue(repo, cases):
    """Select unmapped subjects. Inputs to composite reviews are explicit."""
    _, meta = act_report._tablas_w3c(str(repo))
    base = (repo / 'content-assets/wcag-act-rules').resolve()
    queue = {}
    for case in cases:
        rid = case['ruleId']
        if rid in act_report.REGLA_SEÑALES:
            continue
        key = rid, case['url']
        if key in queue:
            raise ValueError(f'Duplicate case {key}')
        path = (base / case['relativePath']).resolve()
        if not path.is_relative_to(base / 'testcases'):
            raise ValueError('Fixture outside corpus')
        spec = meta[rid]['frontmatter']
        queue[key] = dict(rule=rid, source=case['url'], sha256=digest(path.read_bytes()),
                          procedure=spec['name'], kind=spec['rule_type'],
                          inputs=spec.get('input_rules', []), question=spec['description'].strip(),
                          instructions=case['rulePage'], fixture=case['relativePath'])
    return queue


def validate(decision):
    if set(decision) != {'outcome', 'observation'} or decision['outcome'] not in OUTCOMES:
        raise ValueError('Expected an outcome and an observation only')
    note = decision['observation']
    if not isinstance(note, str) or not note.strip() or note.strip() in OUTCOMES:
        raise ValueError('Missing observation')


def replay(queue, bundle, commit):
    """Accept only a complete, source-bound review. Never infer a pass."""
    if bundle.get('format') != FORMAT or bundle.get('revision') != commit:
        raise ValueError('Wrong review format or revision')
    if not isinstance(bundle.get('reviewer'), str) or not bundle['reviewer'].strip():
        raise ValueError('Missing reviewer')
    result = {}
    for row in bundle['records']:
        key = row['rule'], row['source']
        if key not in queue or key in result or row['sha256'] != queue[key]['sha256']:
            raise ValueError(f'Unknown, duplicate or stale review {key}')
        if set(row) - {'rule', 'source', 'sha256', 'initial', 'revision'}:
            raise ValueError('Unexpected review field')
        validate(row['initial'])
        if 'revision' in row:
            validate(row['revision'])
        result[key] = row
    if result.keys() != queue.keys():
        raise ValueError('Incomplete review set')
    return result


def compare(cases, queue, reviews):
    rows = []
    for case in cases:
        key = case['ruleId'], case['url']
        if key not in queue:
            continue
        record = reviews[key]
        first = record['initial']
        final = record.get('revision', first)
        rows.append(dict(rule=key[0], source=key[1], kind=queue[key]['kind'],
                         reference=case['expected'], initial=first['outcome'],
                         reviewed=final['outcome'], observation=final['observation']))
    return rows


def procedures(repo, queue):
    """Read the actual applicability and expectation sections, never examples."""
    result = {}
    for entry in queue.values():
        rid = entry['rule']
        if rid in result:
            continue
        path = repo / 'content' / 'rules' / rid / 'proposed.md'
        sections = {}
        for section in path.read_text(encoding='utf-8').split('\n## ')[1:]:
            title, _, body = section.partition('\n')
            if title == 'Applicability' or title.startswith('Expectation'):
                sections[title] = body.strip()
        applicability = sections.pop('Applicability')
        inputs = entry['inputs']
        if not applicability or not sections or not all(sections.values()):
            raise ValueError(f'Incomplete procedure {rid}')
        if entry['kind'] == 'composite':
            if not inputs or 'at least one of the following rules' not in sections.get('Expectation', ''):
                raise ValueError(f'Unsupported composite {rid}')
        elif inputs or entry['kind'] != 'atomic':
            raise ValueError(f'Unsupported procedure {rid}')
        result[rid] = dict(instructions=entry['instructions'], applicability=applicability,
                           expectations=sections, inputs=inputs)
    return result


def target_result(spec, target):
    """Conjoin atomic expectations or disjoin input rules on ONE applicable target."""
    if not isinstance(target, dict) or set(target) != {'id', 'applicable', 'checks', 'observation'}:
        raise ValueError('Invalid target fields')
    for field in ('id', 'observation'):
        if not isinstance(target[field], str) or not target[field].strip():
            raise ValueError(f'Missing {field}')
    checks = target['checks']
    keys = spec['inputs'] or spec['expectations']
    if not isinstance(checks, dict) or set(checks).difference(keys):
        raise ValueError('Unexpected check')
    applicable = target['applicable']
    if applicable is not True:
        if checks or (applicable is not False and applicable is not None):
            raise ValueError('Invalid applicability or contradictory checks')
        return 'inapplicable' if applicable is False else 'cantTell'
    values = [checks.get(key, 'cantTell') for key in keys]
    allowed = OUTCOMES if spec['inputs'] else OUTCOMES - {'inapplicable'}
    if any(not isinstance(v, str) or v not in allowed for v in values):
        raise ValueError('Invalid check outcome')
    decisive, fallback = ('passed', 'failed') if spec['inputs'] else ('failed', 'passed')
    if decisive in values:
        return decisive
    return 'cantTell' if 'cantTell' in values else fallback


def evaluate(specs, page):
    if not isinstance(page, dict) or set(page) != {'rule', 'source', 'complete', 'targets'} or type(page['complete']) is not bool:
        raise ValueError('Invalid page fields')
    if not isinstance(page['rule'], str) or page['rule'] not in specs:
        raise ValueError('Unknown review rule')
    spec = specs[page['rule']]
    if not isinstance(page['source'], str) or not page['source'].strip() or not isinstance(page['targets'], list):
        raise ValueError('Invalid source or targets')
    results = {}
    for item in page['targets']:
        outcome = target_result(spec, item)
        if item['id'] in results:
            raise ValueError('Duplicate target')
        results[item['id']] = outcome
    values = results.values()
    if 'failed' in values:
        outcome = 'failed'
    elif not page['complete'] or 'cantTell' in values:
        outcome = 'cantTell'
    elif 'passed' in values:
        outcome = 'passed'
    else:
        outcome = 'inapplicable'
    return dict(rule=page['rule'], source=page['source'], outcome=outcome, targets=results)


def evaluate_batch(specs, pages):
    """Reuse atomic results only within one snapshot and one exact target."""
    if not isinstance(pages, list) or not pages:
        raise ValueError('Expected a nonempty evidence array')
    results = []
    atomic = {}
    seen = set()
    for page in pages:
        result = evaluate(specs, page)
        key = page['source'], page['rule']
        if key in seen:
            raise ValueError(f'Duplicate page and rule {key}')
        seen.add(key)
        if not specs[page['rule']]['inputs']:
            atomic[key] = result['targets']
        results.append(result)

    for index, page in enumerate(pages):
        inputs = specs[page['rule']]['inputs']
        if not inputs:
            continue
        targets = []
        reused = {}
        for target in page['targets']:
            checks = target['checks'].copy()
            if target['applicable'] is True:
                for rule in inputs:
                    outcome = atomic.get((page['source'], rule), {}).get(target['id'])
                    if outcome is None:
                        continue
                    if rule in checks and checks[rule] != outcome:
                        raise ValueError(f"Conflicting evidence for {rule} on {target['id']}")
                    checks[rule] = outcome
                    reused.setdefault(target['id'], {})[rule] = outcome
            targets.append(dict(target, checks=checks))
        results[index] = dict(evaluate(specs, dict(page, targets=targets)), reused=reused)
    return results


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate evidence field {key}')
        result[key] = value
    return result


def _observe(page, rule):
    """Sample evidence only. No observation here is an ACT verdict."""
    result = {'content_type': page.evaluate('document.contentType'),
              'tree': page.locator(':root').aria_snapshot(timeout=3000)}
    result['media'] = page.evaluate("""() => [...document.querySelectorAll('audio,video')].map(e => ({
        resource: e.currentSrc, duration: e.duration, paused: e.paused, muted: e.muted,
        autoplay: e.autoplay, controls: e.controls, tracks: [...e.textTracks].map(t => t.kind)
    }))""")
    if rule in ('80af7b', 'ebe86a'):
        traces = {}
        alternate = {}
        for direction in ('Tab', 'Shift+Tab'):
            page.reload(wait_until='load', timeout=8000)
            trace = []
            for key in [direction] * 7 + ['Escape', direction, direction, 'Control+m', direction]:
                page.keyboard.press(key)
                page.wait_for_timeout(100)
                trace.append([key, page.evaluate("""() => document.hasFocus()
                  ? [document.activeElement.localName, document.activeElement.id,
                     document.activeElement.innerText?.trim().slice(0, 60)] : null""")])
            traces[direction] = trace
            # A change in focus alone cannot prove that the user escaped.
            alternate[direction] = dict(before=trace[-3][1], after=trace[-2][1],
                                        next_stop=trace[-1][1])
        result['focus'] = traces
        result['control_m'] = alternate
    elif rule in ('7677a9', 'c249d5'):
        result['motion'] = page.evaluate("""() => {
            const values = () => [...document.querySelectorAll('input[type=range]')].map(e => e.value);
            const sample = () => {
                const before = values();
                window.dispatchEvent(new DeviceOrientationEvent('deviceorientation', {gamma:45}));
                const rotated = values();
                window.dispatchEvent(new DeviceMotionEvent('devicemotion', {rotationRate:{gamma:-45}}));
                return {before, rotated, moved:values()};
            };
            const initial = sample();
            const toggle = document.querySelector('input[type=checkbox]');
            if (toggle) toggle.click();
            return {initial, toggled:toggle ? sample() : null};
        }""")
    elif rule == 'efbfc7':
        samples = []
        for _ in range(3):
            samples.append(digest(page.locator('body').inner_text().encode()))
            page.wait_for_timeout(1100)
        result['text_samples'] = samples
    elif rule == 'ffbc54':
        keys = {}
        structural = {}
        # A shortcut may append an empty item or change a value without
        # changing innerText. Retain only change flags, never field values.
        snapshot = """() => ({
            nodes: document.body.getElementsByTagName('*').length,
            items: document.getElementsByTagName('li').length,
            lengths: Array.from(document.querySelectorAll('input,textarea'), el => el.value.length)
        })"""
        for key in ('+', 'a', 'Escape'):
            initial = page.evaluate(snapshot)
            before = page.locator('body').inner_text()
            page.keyboard.press(key)
            keys[key] = before != page.locator('body').inner_text()
            final = page.evaluate(snapshot)
            structural[key] = {field: initial[field] != final[field] for field in initial}
        result['text_changed'] = keys
        result['structure_changed'] = structural
    return result


def capture(repo, queue, destination):
    """Run trusted mirror fixtures only, in separate offline browser contexts."""
    from playwright.sync_api import sync_playwright
    server = act_report._ServidorClon(str(repo))
    errors = 0
    try:
        with sync_playwright() as pw, destination.open('w', encoding='utf-8') as stream:
            from a11y_toolkit.a11ydom import _guarded_launch
            browser = _guarded_launch(pw.chromium)
            for key, entry in sorted(queue.items()):
                page = browser.new_page(service_workers='block')
                page.route('**/*', lambda route: route.continue_()
                           if route.request.url.startswith(server.origen + '/') else route.abort())
                page.route_web_socket('**/*', lambda ws: ws.close())
                row = dict(rule=key[0], source=key[1], sha256=entry['sha256'], browser=browser.version)
                try:
                    response = page.goto(server.url(entry['fixture']), wait_until='load', timeout=8000)
                    if not response or not response.ok:
                        raise ValueError('Fixture did not load')
                    page.wait_for_timeout(150)
                    row.update(_observe(page, key[0]))
                except Exception as exc:
                    errors += 1
                    row['error'] = str(exc)
                finally:
                    page.close()
                stream.write(json.dumps(row, ensure_ascii=False) + '\n')
                stream.flush()
            browser.close()
    finally:
        server.cerrar()
    if errors:
        raise ValueError(f'{errors} incomplete captures, see {destination}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--reviews', type=Path)
    parser.add_argument('--capture', action='store_true', help='Render trusted local fixtures with Playwright')
    parser.add_argument('--evidence', type=Path, help='Assess one review or a JSON array of reviews with per-target evidence')
    args = parser.parse_args()
    base = args.repo / 'content-assets/wcag-act-rules'
    cases = json.loads((base / 'testcases.json').read_text(encoding='utf-8'))['testcases']
    commit = revision(args.repo)
    queue = build_queue(args.repo, cases)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    work = dict(revision=commit, cases=[queue[k] for k in sorted(queue)])
    (args.out_dir / 'review-queue.json').write_text(json.dumps(work, indent=2) + '\n', encoding='utf-8')
    print(f'{len(queue)} review targets across {len({k[0] for k in queue})} rules')
    specs = procedures(args.repo, queue)
    (args.out_dir / 'procedures.json').write_text(json.dumps(specs, indent=2) + '\n', encoding='utf-8')
    if args.evidence:
        page = json.loads(args.evidence.read_text(encoding='utf-8'), object_pairs_hook=_unique_fields)
        batch = isinstance(page, list)
        assessment = evaluate_batch(specs, page) if batch else evaluate(specs, page)
        (args.out_dir / 'assessment.json').write_text(json.dumps(assessment, indent=2) + '\n', encoding='utf-8')
        print('Assisted assessment', dict(Counter(r['outcome'] for r in assessment)) if batch else assessment['outcome'])
    if args.capture:
        capture(args.repo, queue, args.out_dir / 'observations.jsonl')
    if not args.reviews:
        return
    bundle = json.loads(args.reviews.read_text(encoding='utf-8'))
    reviewed = replay(queue, bundle, commit)
    rows = compare(cases, queue, reviewed)
    if not rows:
        raise ValueError('No review targets')
    with (args.out_dir / 'review.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for stage in ('initial', 'reviewed'):
        counts = Counter((r['reference'], r[stage]) for r in rows)
        print(stage, sum(n for (ref, value), n in counts.items() if ref == value), dict(counts))


if __name__ == '__main__':
    main()
