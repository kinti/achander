# Benchmark: Achander vs axe-core (monthly, real pages)

Methodology: [`compara.py`](compara.py) runs the toolkit's static + rendered
audits and axe-core 4.10 on the same live pages, then compares criteria
found. Scheduled monthly via CI (first run: **2026-10-01**, run
[36874832232](https://github.com/kinti/achander/actions/runs/36874832232));
raw JSON in `results/` per month.

## October 2026

| Page | Toolkit static | Toolkit rendered | Toolkit criteria | axe node hits | axe criteria | Both | Only toolkit | Only axe |
|---|---|---|---|---|---|---|---|---|
| example.com | 88 | 86 | 3 | 9 | 2 | 2 | 1 | 0 |
| www.gov.uk | 98 | 74 | 5 | 2 | 1 | 0 | 5 | 1 |
| es.wikipedia.org/wiki/Wikipedia:Portada | 42 | 56 | 12 | 14 | 4 | 3 | 9 | 1 |
| www.jquin.net | 98 | 100 | 1 | 0 | 0 | 0 | 1 | 0 |

The table uses the historical mapping recorded in the October JSON.
That version mapped axe's `region` rule to 2.4.1. The current comparator
uses axe's numeric WCAG tags for criterion counts and keeps untagged
rules in the raw violations.

Live-page counts show agreement and suggest cases for manual review.
For example, the toolkit raised a 3.91:1 search button on GOV.UK for text
contrast review. The visible icon passed the 3:1 non-text threshold and
the label was visually hidden. The detector now checks those cases
separately. Precision and recall require independently labelled cases
and a declared scope.

## Validating a run

```bash
python3 bench/compara.py --check results.json --expect 4
python3 bench/compara.py --check results.json https://example.com https://www.gov.uk https://es.wikipedia.org/wiki/Wikipedia:Portada https://www.jquin.net
python3 bench/compara.py --paired https://www.gov.uk/browse/driving > paired.json
python3 bench/compara.py --paired --check paired.json --expect 1
```

In paired mode each URL loads once. The static audit reads the main
response. The rendered audit and both axe profiles share the DOM, frame
snapshots, viewport and focus state. A changed state aborts the row.
The explicit WCAG 2.2 A/AA profile includes rules such as 2.5.8 that may
be disabled in the default axe configuration. The paired gate refuses
partial rendered coverage and requires evidence of both profiles.
Node overlaps are samples of uniquely resolved selectors from the main
document. A finding without a comparable selector remains in the normal
report. Set `A11Y_AXE_JS` to an existing axe script to use a local copy.

CI uses the second form with the same page list for capture and
validation. Each declared URL must appear once and resolve to a distinct
final page. A valid row contains completed toolkit static, toolkit
rendered and axe passes, a successful axe page load and the same final
URL in all three passes. The suite expects at least four toolkit
criterion hits across the panel, with each criterion counted once per
page. Rows record `axe.http_status`, both rendered `url_final` values and
`toolkit.url_final_static`. Use current captures to exercise the gate.

Both comparison scripts borrow pages from the engine's browser pool
through `bench/browser.py`. Sharing the pool keeps Playwright's sync API
on one driver. The same scripts work with `A11Y_BROWSER_POOL=0`.

## Frozen corpus cross-check

On corpus `2026.11.0`, the toolkit detected 18 of 18 injected failures.
axe-core 4.10.3 detected the expected criterion on 9 of 18 pages. Both
covered all three placebo controls with zero flags. To reproduce the axe
submission, open each HTML file from `cases.jsonl` in Chromium (this run
used 147.0.7727.15). Use `axe_en_pagina` and `axe_a_criterios` from
`compara.py` to write one row of criterion codes per case and score it
with `corpus evaluate`. The static toolkit reference uses that same
scorer. [Corpus scoring guide](../docs/cookbook.md#12-score-any-engine-against-the-frozen-corpus)

The corpus derives from the toolkit's mutation operators. The measured
detection rate covers the expected criterion tags in these 18 cases.
An independent corpus with broader coverage would support a stronger
comparison.

## Regression flow (`pr-flow.py`)

Give it two snapshots of one page and it reports, per tool, which findings
appeared and which disappeared:

    python3 bench/pr-flow.py before.html after.html [--rendered] [--axe]

- Toolkit static always runs. `--rendered` adds the Playwright pass when
  Playwright is installed. `--axe` adds axe-core when a local copy exists
  (`bench/axe.min.js` or the user cache the monthly benchmark fills). An
  opt-in that cannot run is reported as `skipped` with the reason.
- Findings are compared instance by instance: by element route in the static
  pass, by example text in the rendered one, and in axe by failing node
  (rule plus target). A failure that moves from element A to element B is
  one new and one fixed.
- A finding that is not tied to an element (a missing `title`, a missing
  `lang`) counts as one page-level instance, reported with a `null` element:
  a page that loses its title reports one new finding.
- A finding aggregates many elements and carries only the first ones (5 in
  the static pass). At or past that number the report cannot back an
  element-level verdict, so the signal is listed under
  `insufficient_evidence` with the measured count delta (read from the
  message for older reports): a page
  going from 6 to 7 images without alt reports 1 new finding that cannot be
  located. `summary.inconclusive` names the affected tools and signals.
- Routes are positional: inserting an element shifts the routes of its later
  siblings, which then read as moved instances.
- Exit code 0 means every requested pass measured, new findings or not (the
  budget gate decides elsewhere). Exit code 1 means a pass failed to run.
  A failed measurement is never reported as zero findings.

`tests/test_bench_flow.py` pins all of the above against a local page, under
the default pool configuration.

## Local parser and annotation measurements

Both runs used CPython 3.12 on the same machine, with commit `d330539`
as the baseline. Inputs were synthetic HTML and reports.

| Operation | Input and measurement | Baseline | Parent-linked routes and one-pass annotation |
|---|---|---:|---:|
| `audit_html` | 3,200 nested `div` elements and one image without alt text, peak Python allocations via `tracemalloc` | 95.2 MiB | 2.6 MiB |
| `annotate` | 4,000 images with 230-character sources and one path per image, median of five elapsed times | 147 ms | 12 ms |

The first case checks that the emitted selector still includes all 3,200
ancestors. The second checks that every submitted path produces a mark.
These inputs isolate deep nesting and large mark counts. Times will vary
with the input, Python version and hardware.

In a separate CPython 3.12 run with 3,200 wrappers and 400 explicit
`listitem` roles, the parent-linked ARIA check reduced peak Python
allocations from 81.07 MiB to 2.58 MiB. A role after the first 400 is now
checked as well.

## Paired name challenge

Run from the checkout root with Python 3.9 or later.

```sh
python3 bench/challenge.py
python3 bench/challenge.py --axe --variants 4
python3 -m a11y_toolkit.a11y mutants --seed 572 --n 2160 --lang es
python3 -m a11y_toolkit.a11y mutants --seed 572 --n 18 --out /tmp/achander-exam
```

The first command scores one expected signal per page. Each family has 64
pairs across four languages, wrapper depths 0–7 and two markup patterns.
Reference order changes with the markup pattern. Other warnings are outside
the score. The cases deliberately stress known defects and share templates.
The 896 evaluations do not estimate accuracy on independent websites.

| Expected issue | Static signal | Optional axe-core rule |
| --- | --- | --- |
| Button with inert text, inherited hiding, a graphic or a reference | ctrl_name | button-name |
| Checkbox with nested text or a graphic | field_label | aria-toggle-field-name |
| Native input without a label | field_label | label |

On 2026-12-17 the local pre-change snapshot with F01–F34 gave 256 false
positives and 128 false negatives. After F35–F37 the same cases gave 448
true positives, 448 true negatives and zero unknowns. Each exception records
family, zero-based variant, expected defect boolean and reason. Recreate it
with `cases(64)` in `bench/challenge.py`. Exit 1 means missing evidence,
2 means measured disagreement and 0 means all requested checks matched.

The optional comparison requires Playwright, Chromium and a local axe-core
bundle available to `bench/browser.py` (for example via `A11Y_AXE_JS`).
It uses the same HTML and requires an explicit pass or violation on
`#target`. Inapplicable, incomplete and ambiguous results stay unknown.
Chromium could not start in this run. No comparative result was obtained.
Keyboard navigation, focus, shadow DOM and live form changes require the
separate rendered suites.

### Mutation protocol

Seed 572 exercised 18 operators across 13 criteria, 120 pairs per operator.
In each language run (en and es), 2,160 expected signals appeared only after
the edit, with zero baseline hits and zero findings on 360 extra controls.
That is 4,680 page evaluations per run. Both languages reuse the same pages.
Three original controls (176, 178, 288) repeated a description four times.
The generator now avoids those repetitions without drawing more random values.

Keep the generator revision with the seed. Export into an empty directory.
Use the before and after filenames in `answers.json` under `pairs` in the
same order as `sealed`. Keep that file away from the evaluator. The log
contains answers in plain text. Extra controls use filenames starting with p.
A paired hit requires the expected signal to be absent before and present
after. This is page-level matching, so inspect the target manually if another
element could trigger that signal. Review `false_positives` for generator
errors too. The mutants CLI exits 1 on incomplete measurement. For a strict
gate also require a positive pair count, zero misses and empty control hits.

## Static parser scale check

Run `python3 bench/scale_html.py` from the checkout. The elapsed time uses
an untraced audit. A separate audit measures peak Python allocations with
tracemalloc, excluding input construction and process memory. Each page ends
in an unnamed button. Missing that marker or reporting incomplete coverage
invalidates the timed run.

| Repeated spans | Initial seconds | Follow-up seconds | Peak bytes in both runs |
| ---: | ---: | ---: | ---: |
| 1,000 | 0.012 | 0.012 | 262,700 |
| 10,000 | 0.091 | 0.091 | 2,972,149 |
| 50,000 | 0.460 | 0.455 | 16,576,269 |

Local CPython 3.14.7 on macOS, one observation per size in each run. These
figures describe flat repeated markup. They do not measure browser latency,
deep nesting or application performance. The small timing difference does
not establish a speedup.

## Auditable comparisons

Run `python3 bench/panel.py` to reproduce the pinned criterion tables.
Use `python3 tests/test_validation.py` to check the scorers. See
[VALIDATION.md](../docs/VALIDATION.md) for the correction to historical axe
fixture counts and the separate reserved-panel protocol. No independent
holdout data or comparative accuracy estimate ships with the scorer.

## accessibility.build seeded fixture (external, pinned)

The [public tool benchmark](https://accessibility.build/research/accessibility-testing-tools-benchmark)
publishes a single page with 30 seeded WCAG defects and the raw per-tool
results (run of 2026-10-14, Chrome 155). Their rubric: "found" is a report
on the right element for the right reason; review is separate. Their table:
IBM Equal Access 4.0.34 found 19 (+3 review), axe-core 4.14.0 found 16
(+2), Lighthouse 13.5.0 found 15, HTML_CodeSniffer via Pa11y 10.0.0 found
12 with one wrong reason. Their blind spot: five defects no tool found
(F03, F06, F22, F25, F30).

Measured with Achander 5.84.1 (static + rendered union, Chromium
147.0.7727.15, [tool_benchmark.py](tool_benchmark.py)):

| Profile | Found (their rubric) | Flagged elements | Their blind spot |
| --- | ---: | ---: | ---: |
| Achander 5.84.1 | 29 of 30 | 30 of 30 | 5 of 5 automated |
| IBM + axe combined (their correction, 16 Nov) | 21 | - | 0 of 5 |

The duplicate-id defect (F23) is deliberately a low-severity note, not a
violation: WCAG 2.2 removed criterion 4.1.1 and their own grid cites
"4.1.1 (removed in 2.2)". F15, the layout table holding data, is flagged
by `table_no_th` on both tables; their grid credits IBM (the only one of
theirs) with the same reason.

Their files carry no license, so nothing is vendored: the tool pins their
sha256 digests, reads a local mirror and refuses a changed fixture (the
precision CI gate fetches the mirror with the same two unique requests
and reruns the regression; an unreachable site declares the skip).

Reproduce locally:

```bash
python3 bench/tool_benchmark.py --download   # the two unique GETs
python3 bench/tool_benchmark.py             # sealed mirror measurement
python3 tests/test_tool_benchmark.py        # regression: 29/30 + 5/5
```

Limits: one small seeded page; no clean controls, so this measures no
false positives; the other tools' versions are one step older than this
repo's bank; their run was a static pass in their runner while the
Achander profile is the static + rendered union. Regression evidence for
the collection, not an independent evaluation or a world ranking.
