# Comparing accessibility engines

See the [three-engine Playwright matrix](PLAYWRIGHT-CI.md) for reproduction and coverage limits.

## Evidence register

The maintainer reports that an ACT implementation listing has been requested.
Check the [W3C implementation index](https://www.w3.org/WAI/standards-guidelines/act/implementations/)
before describing its publication status. A submission, a public listing and
an independent accuracy evaluation are three different events. Translation
work does not enter any score.

| Record | Unit | Valid use |
| --- | --- | --- |
| [ACT summary](act-report-summary.md) | Rule and example, configured browser | Consistency on the pinned corpus for the named build |
| [Historical panel](criterion-panel-2026-12-12.csv) | Example and selected criterion | Recount of seven known profiles |
| [TetraLogical](../bench/tetra-acl/README.md) | Known component example | Regression check for unwanted findings |
| [accessibility.build fixture](../bench/README.md#accessibilitybuild-seeded-fixture-external-pinned) | Seeded defect on their pinned external page (sha256, never vendored) | Regression check against the study's public rubric; not an independent evaluation and no false-positive measurement (the page has no clean controls) |
| [axe fixture history](PRECISION.md#12-detection-against-the-axe-core-rule-fixtures-11-december-2026) | Related nodes under the old method | Historical leads only |
| Reserved evaluation | Snapshot, target and criterion | Proposed protocol below. No independent results yet |

### Historical browser-only results

The 12 December 2026 browser totals for Achander 5.64.0+dev are 44/105
explicit failure matches and 1/104 control alerts (PRECISION §23).
The CSV preserves only its union. Do not infer browser-only reviews,
overlaps or approved-subset counts by subtraction. AccessLint exported
violations only. Unavailable outcomes must stay distinct from zero.

For a matched rerun, use the same HTML hashes, isolated fresh contexts,
browser build, viewport sequence, resource policy and loading conditions
for all engines. Pin versions and document enabled checks. Record each
engine's browser output separately per pair, including unavailable results,
capture errors and exclusions. Report static checks in a separate table.
If a profile requires extra conditions, report those separately.

### Historical recount of the combined profile

Run `python3 bench/panel.py > panel.json`. The script reads only the pinned
file, checks its byte digest and reports all examples and the subset whose
**example** status is approved. A single ACT rule can have examples of both
statuses. Do not select every example of a rule merely because the rule is
approved. The code counts explicit D/ and review-only R/ separately. It
preserves the original mapping and returns example URLs for the differences.

The 209 rows contain 203 different HTML hashes. The 105 expected failures
include 62 explicit criterion alerts for the combined Achander development
profile based on 5.64.0, versus 51 for axe-core 4.14.1. Of these, 49 overlap,
13 appear only on the Achander side of that pair, and two only on the axe
side. Across seven profiles, 37 have no explicit match. On 104 controls,
Achander has four matching alerts and axe two. The four include silent
autoplay, a video alternative to text, an invalid ARIA value and an ambiguous
language example. A matching criterion may refer to another problem entirely.
The approved subset has 50 failures and 44 controls. Achander and Alfa each
flag 42 and one respectively. AccessLint flags 43 and two. See
[section 23](PRECISION.md#23-criterion-panel-and-visibility-regressions)
for the profiles and exclusions. These are known data, not a fresh run.

For a separate static calibration, run from the checkout root:

```sh
python3 - <<'PY'
import collections, runpy
module = runpy.run_path('bench/tetra-acl/sweep.py')
pages = module['HERE'] / 'pages'
print(len(list(pages.glob('*/examples/*.html'))))
print(collections.Counter(row['signal'] for row in module['static_pass'](pages)))
PY
```

The working tree based on 750b03a produced 12 no_headings and one no_h1
across 16 examples. These are document-level alerts. This run measured no
keyboard, layout or browser behavior.

## Axe fixture replay

The v5.58.0 code accepted hits whose relation was ancestor or descendant.
It also reduced some selectors to an ID prefix and attached marker attributes
to expected nodes before static analysis. Retire the same-element claim
for the 334 and 231 historical counts and the enlarged-cap variants.
The size and direction of the correction require a new measurement.

Use a trusted local checkout of axe-core with integration fixtures and rule
metadata. Record its exact commit, the Achander commit, browser build,
viewport, environment and command. Run the normal limits first.

```sh
python3 scripts/axe_fixtures.py --repo "$A11Y_AXE_REPO" --output public.json
python3 scripts/axe_fixtures.py --repo "$A11Y_AXE_REPO" --raised-caps --output diagnostic.json
```

In exact-node/2 a unique selector must resolve to the identical DOM object
in the replay. The static snapshot is unmarked. Primary paths have priority
over stable paths and examples. A criterion match additionally needs a
numeric WCAG tag. Counts include findings of any severity. Do not interpret
them as confirmed violations. Findings with no selector remain unlocatable.
Selectors in frames cannot be compared safely without frame identity.
The harness marks them unresolved. Invalid or ambiguous selectors, partial
reports and changed replay HTML block a complete comparison. Read the exit
status and complete flag before using totals. Errors can stop a run before
a report is written. Use fresh output filenames. Even a complete replay
uses separate loads and cannot prove identical runtime state. No current
exact-node total is published here (the historical exact-node figures
463/731 and 405/731 quoted in the README belong to their dated
measurements; this document reports the live protocol, not those runs).

## Ladybird corpus differential

`tests/fixtures/ladybird` vendors Ladybird's own accessibility corpus
(BSD 2-Clause, sealed by MANIFEST.sha256): 67 fixtures with the EXPECTED
accessibility-tree dump (role token + accessible name per node, document
order). `scripts/ladybird_diff.py` serves each fixture, injects the
engine's own naming primitives (the same `_JS_NAMEOF`/`_JS_ROLEOF` that
measure the WPT AccName corpus), walks the DOM mirroring Ladybird's
documented exclusion rules, and aligns both trees by longest common
subsequence on (token, depth). Names are compared ONLY on aligned pairs:
an unpaired node is structural divergence, never a claimed hit (the paired
panel doctrine).

```sh
python3 scripts/ladybird_diff.py --json /tmp/a11y-audit/ladybird-diff.json
```

First measurement (engine 5.93.24-tree, 2027-01-01): 67 fixtures,
638 measurable names, 635 agree (99.53%), 379 agreement-of-absence,
22 row-name exposure conventions (Ladybird concatenates cell content as
the row name; Chromium and this engine leave rows unnamed), 44+86
unpaired nodes on either side. The 3 remaining name divergences are all
one fixture (shadow-dom): the heading inside a CLOSED shadow root.
Ladybird is the browser and includes closed-root content in its tree;
the engine's primitives run in the page, where `.shadowRoot` is null for
closed roots. That is a visibility limit of in-page measurement, not a
naming disagreement. The differential surfaced one real gap, fixed in
5.93.24: `<optgroup label>` now names the group (HTML-AAM; Chromium and
Ladybird both expose `group name="…"`, confirmed on the native tree).

What this is NOT: not a WCAG conformance test of Ladybird, not a
replacement for the WPT AccName corpus, and not a live Ladybird
measurement (the corpus carries Ladybird's authors' expectations, not a
running build). Agreements mean two independent implementations coincide;
disagreements flag review zones. The corpus is sealed: fixture or
expectation edits to win a comparison are forbidden (MANIFEST.sha256).
The differential result does not enter the historical CSV or the
reserved panel.

## Reserved evaluation protocol v1

This is a design and offline scorer. A test of the scorer is not a study.
An independent custodian must reserve the real cases before evaluation.

1. State the question, WCAG version, success criteria, units and exclusions
   before access to engine results. Sample by site and component family.
   Include controls and failures. Keep shared templates, repaired twins,
   translations and all states from a site in the same split. Exclude all
   development fixtures and public benchmark examples from reserved data.
2. Freeze the rendered state, resources, browser version, interaction sequence,
   viewport and language. Include that information in the snapshot package
   whose bytes are hashed. Verify each package against the manifest before
   running. Use opaque IDs and stable unique target selectors. Register
   the manifest digest, protocol revision, engine builds, mappings and
   stopping rule with a third party before scoring. Hashes alone cannot
   establish date, authorship, independence or blindness.
3. Two reviewers evaluate the same target and issue independently without
   engine names or predictions. Store evidence and rationales separately.
   Mark the control only when the target is applicable and the specified
   defect is absent. Record inapplicable and unresolved cases in an exclusion
   log before locking the binary panel. A third reviewer resolves every
   disagreement with a recorded reason. Freeze and hash the final gold file.
4. Isolate engine adapters from the labels. Run identical states and record
   options, timing and raw output. Keep static, rendered and combined
   profiles separate. Map an explicit issue on the correct target and
   criterion to alert. Related nodes, another problem under the same
   criterion and text-only guesses require adjudication. Send findings
   marked requires_media_review to review unless independently resolved
   by the registered automatic procedure. Manual confirmation belongs
   in a separate assisted profile. Report review-only cases separately.
   Record crashes, untested states, unsupported targets, missing evidence
   or truncated scans as unmeasured. Use silent only after a completed
   check. The scorer cannot verify the honesty of an adapter.
5. Freeze each prediction file before releasing labels. Publish raw counts,
   exclusions, disagreement records, environment and digests. Share
   sanitized examples when authorized. Never tune and rescore on the same
   reserved set as evidence of generalization. Move exposed failures to
   the regression bank and use a new reserve for the next release.

### Freezing harness (developer half)

`bench/reserve.py` freezes a custodian sample into this contract. The
custodian writes the sample (url or file, target selector, criterion per
row); the tool captures, hashes and emits `manifest.json`, per-case
`packages/`, and reviewer/adapter templates — one-shot into a directory
that must not exist. It makes no sampling choice of its own: blindness
lives with the custodian register, not with these hashes. Verified end to
end against the scorer with a synthetic two-case sample before shipping.

The freezer captures each identical URL or resolved local path once per
invocation. Separate target/criterion pairs share that package digest and
have distinct IDs derived from the JSON tuple of digest, target and criterion.
The package includes the capture time, so rerunning the freezer can change
IDs. Keep the original artifacts. Existing manifests retain their original
IDs. Do not mix files from different runs. Duplicate units fail before the
output directory is created. The freezer captures HTML only. The custodian
still needs to archive dependencies, interaction state and browser settings.

### File contract

Three UTF-8 JSON arrays. Every property below is a nonempty string.
The case ID joins the files. Each snapshot hash is 64 lowercase hex
characters. One observation per snapshot, target and numeric criterion.
If two issues share that triple, isolate them in distinct snapshots.

| File | Exact keys | Values |
| --- | --- | --- |
| manifest.json | id, sha256, target, criterion | Snapshot hash, unique selector, numeric code such as 1.2.2 |
| gold.json | id, first, second, decision | Each label is failure or control. Unanimous labels cannot be reversed. |
| predictions.json | id, sha256, target, criterion, outcome | Repeat the manifest identity. Use alert, silent, review or unmeasured. |

```sh
python3 bench/holdout.py manifest.json gold.json predictions.json \
  --manifest-sha256 "$REGISTERED_DIGEST" --profile "$ENGINE_BUILD_AND_OPTIONS" > result.json
```

Exit 2 indicates invalid data or registration. Exit 1 means incomplete
measurement. Exit 0 means the supplied panel was measured, irrespective
of accuracy. No score threshold is implied. Reject duplicate or missing
rows, changed targets and sets lacking either class. The result hashes
all three inputs. Keep exception IDs private while the reserve is live.

| Metric | Definition |
| --- | --- |
| Agreement | Matching original reviewer labels divided by all observations |
| Cohen's kappa | Observed agreement minus chance agreement, divided by one minus chance agreement, using original reviewer marginals |
| Alert recall | Alerts on adjudicated failures divided by all failures, including review-only failures |
| Control alert rate | Alerts on adjudicated controls divided by all controls |
| Alert precision | Alerts on failures divided by all explicit alerts. Undefined when no alerts were issued. |
| Intervals (all three rates) | Paired cluster-bootstrap 95% intervals, clusters resampled with replacement, fixed mandatory seed, percentile bounds. Computed by `bench/intervals.py`; see below. |

Any unmeasured row suppresses all three engine rates. It also suppresses
their intervals: an interval over an incomplete panel would fake precision
the sample does not have. Review is a separate
outcome. It cannot earn a detection or a clean determination. Precision
depends on the selected prevalence. The scorer returns point estimates.
Before generalizing to websites, publish paired uncertainty intervals
resampled by independent site or template cluster, with cluster counts,
sampling seed and exclusions. The current historical panel lacks that
sampling design. Do not publish a universal ranking from it.

### Interval machinery (developer half)

```sh
python3 bench/intervals.py manifest.json gold.json predictions.json \
    --seed 20261222 [--replicates 10000]
```

Exit 1 on a missing cluster column, a single cluster, an unmeasured row or
an absent seed — every refusal is a honesty guard, not an inconvenience:
published intervals must state their cluster count, seed and replicate
count, and none of those can be invented after the fact. The manifest's
cluster column holds the independent site or template id; prediction rows
carry no cluster (the engine does not know it).


## Traceability of the 37 historical misses

`python3 bench/panel.py` emits `historical_gaps` with ACT rule, criterion,
example status, source URL, digest, archived Achander cell and review source.
The tool rejects missing, ambiguous or changed review references. Matching
the archived digest checks traceability, not the reviewer's judgment.

| Source | Approved examples | Proposed examples |
| --- | ---: | ---: |
| Oracle records | 6 | 2 |
| Supplementary records | 0 | 29 |

These 37 observations cover 36 HTML digests, 22 ACT rules and 18 WCAG
criteria. The six approved examples are two each for 0va7u6, c4a8a4 and
qt1vmo. The archive is known to developers. It cannot establish current
detection rates, satisfy the independent reserve or change the denominator
of the separate ACT implementation report.

## Independent reviewer intake

The freezer also emits `reviewer-template.json`. Give each reviewer a
separate copy and the authorized snapshots. Keep predictions, prior
labels, filenames that reveal answers and engine hints out of their view.
Keep reviewer identities, roles, dates and conflicts of interest with the
custodian. Each reviewer returns one object per assignment with exactly
id, label (failure or control) and a nonempty observation. Describe the
target, the relevant requirement and observed behavior. Do not guess if
evidence is incomplete. Return such cases to the custodian for the
registered exclusion procedure before locking the manifest.

```sh
python3 bench/adjudicate.py manifest.json first.json second.json \
  --manifest-sha256 "$REGISTERED_DIGEST" --reviewers R01 R02 --out gold.json
```

Exit 1 returns pending_ids without writing gold. Obtain observations for
those IDs independently from a third reviewer, in the same format. Repeat
the command with `--decisions third.json` and replace the reviewer list with `--reviewers R01 R02 R03`.
Use distinct pseudonyms in file order. Reusing the same file, including via a hard link, is rejected. Archive the emitted pseudonyms and input hashes with the custodian. Unanimous cases cannot be
overridden. Exit 2 reports invalid inputs or an existing output file.
Exit 0 writes the gold array for holdout.py and prints input and output
digests. Archive the original observations separately. The score file
contains only IDs and labels. Files and hashes cannot prove independence.
The two-case synthetic round trip covered one disagreement, documented
resolution, refusal to overwrite and subsequent holdout scoring. No
independent human results have been collected through this workflow yet.

### Reproduce a static-only run

See the [59 baseline examples and follow-up decisions](STATIC-PANEL-REVIEW.md).

Use an existing local checkout of w3c/wcag-act-rules at
`1255390731136befaf5935642af5e53d778739df`. From this repository's root,
set `A11Y_ACT_REPO` to that checkout and run the following commands.

```sh
python3 tests/test_static_panel.py
python3 bench/static_panel.py "$A11Y_ACT_REPO" > static-panel.json
```

Check the exit status before consuming the JSON. The script verifies the
archived CSV digest and each HTML hash, reads only local files and stops on
missing or changed examples and incomplete audits. It uses no browser and
does not reuse archived engine results. The source digests distinguish
local development changes from the package version printed in the output.

Each pair contributes once at the selected WCAG criterion. High or medium
takes precedence over low. Questions are excluded. Controls combine passed
and inapplicable cases. A different element can trigger the criterion.
The overall and approved-example counts use separate denominators. Page
scores belong to the examples and do not measure engine accuracy. This
known panel is for regression analysis, not independent evaluation.
