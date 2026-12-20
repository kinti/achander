# Playwright validation on three engines

The CI workflow runs the discovered Python suites on Ubuntu 24.04 with
Python 3.12 and Playwright 1.59.0 in three independent jobs. Each runner
installs Chromium, Firefox and WebKit because some tests explicitly exercise
a particular engine, compare engines or switch between them. The job name
identifies the required **automatic** browser. It does not imply that
every line of every suite runs exclusively in that browser.

## Local preflight

The ACT zoom, APG, generated content and shadow name fixtures use
`tests/browser_preflight.py`. Check host policy before importing Playwright.
A local policy block or missing package skips the browser section only.
A required browser, an incomplete dependency installation or a test failure
must still fail the run. The CLI tests check the blocked response for both
`dom` and `hover` (exit 1, `browser_launch_blocked`, `unmeasured`, no score).
A successful local run with skips is not a three-engine validation.

## Reproduce

Use a normal host where Playwright can register its browser processes.
On a restricted Mac use the [existing-tab checks](BROWSER-SMOKE.md) for a
limited smoke test. They cannot replace this matrix.

```sh
python3 -m pip install pillow playwright==1.59.0
python3 -m playwright install chromium firefox webkit
for engine in chromium firefox webkit; do
  A11Y_REQUIRED_BROWSER="$engine" make test || exit 1
done
```

The CI install helper also installs OS dependencies on GitHub Ubuntu runners.
The ordinary Python 3.9, 3.10, 3.12 and 3.14 jobs check compatibility
with Chromium and build the wheel. The independent build checks packaging
and the editor extension.

## Acceptance criteria

- The selected engine must launch. Print the actual engine and version.
  Explicitly required automatic launches have no fallback. A warm browser
  of another type must be retired before the next automatic request.
- Explicit browser requests retain the public API's existing semantics.
  Tests with a specific engine requirement must check the observed type.
- Run every discovered test script even if one fails. Return a failing job
  for any failed script. Keep the README and llms generation checks.
- Inspect skips. The normal matrix does not set A11Y_ACT_REPO. The separate
  precision workflow uses the pinned W3C checkout and locked outcomes.
  It also checks upstream drift. A clean matrix alone does not establish
  ACT precision. Optional beta channels are outside the three stable lanes.
- Keep a link to the exact run and verify the head SHA before release.
  No quality claim should be transferred to a later revision without retesting.

## Regression record

The [initial run](https://github.com/kinti/achander/actions/runs/50640554741)
exposed two portability issues.

- Firefox omitted the values of attr(data-alt) and attr(data-alt2) from
  a CSS generated alternative in the computed name. The parser now handles
  unresolved attribute tokens and treats quoted slash and attr text literally.
  The expected accessible name is unchanged.
- The active button in the AAA contrast fixture depended on the default
  browser background. WebKit produced three groups instead of four.
  Both buttons now use the same explicit #efefef background and no native
  appearance. The expected 4.70 ratio, four groups and disabled exclusion
  remain unchanged.

The browser-specific pixel regression requires a half-alpha text sample at
3.95 to 1 and opaque black at 21 to 1 on white, both using actual glyph
differences. An empty rectangle must use region sampling. A hypothetical
foreground measured against the region cannot establish visible text.

The [second run](https://github.com/kinti/achander/actions/runs/50640802080)
continued past failing scripts to identify cross-engine differences.

- Firefox can tab straight from the last focusable node to the first.
  On Firefox only, the walk inserts a temporary end stop in the test page.
  Reaching it after the settling delay indicates an exit. The probe excludes
  that stop from targets and removes it before the other keyboard checks.
  This changes the DOM temporarily and pages observing mutations or using
  last-child styles can react to it. Keep the known-good disclosure,
  delayed refocus, single-button, reverse and Escape fixtures together.
- Explicit sizes prevent missing image resources from collapsing into
  invisible zero-size boxes. The HTTP fixture recognizes all three browser
  user agents and returns a body with its 404. The spacing fixture uses
  explicit font metrics. The shadow-only button has no native decoration.
- The pinned Chromium lane provides ariaNotify, reading-flow, forced-colors
  emulation and customizable select feature checks. Those specific probes
  request Chromium explicitly, including their negative controls. Generic
  DOM and keyboard runs continue to select the matrix engine.
- Strict launches go through the same detection function and cleanup paths
  as ordinary launches. The generic mock ownership test isolates its fake
  Chromium driver from the lane variable. A separate test checks strict
  replacement of a pooled browser and failure without fallback.
- An incomplete source audit retains findings and refuses remeasurement.
  The English reason again contains the established “did not complete”
  wording. No score threshold or case lock changed.

The [third run](https://github.com/kinti/achander/actions/runs/50642749290)
verified the real screenshot checks in all three engines. Chromium sampled
756 half-alpha glyph pixels. Firefox and WebKit sampled 956 each. All
measured 3.95 to 1, opaque text at 21 to 1 and 600 region samples for
the empty control. Rasterization counts are observations, not assertions.

Three additional changes followed this run. The temporary Firefox boundary
moves to the beginning for reverse probes and back to the end for forward
probes. The HTTP comparison fixture serves concurrent connections so a
speculative socket cannot block a navigation. A rejected incomplete source
report keeps every finding intact, including its original fields. The
refusal belongs to the report-level disprover object. An offline regression
also checks that this case performs no new fetch.

## First green revision and follow-up checks

[CI on 62b517d](https://github.com/kinti/achander/actions/runs/50644713054)
passed all eight jobs. The three Playwright jobs each discovered 103 scripts.
All 16 known-good TetraLogical pages per engine scored 100 on keyboard
navigation with no horizontal scrolling at 320 pixels. The three keyboard
jobs passed the reverse, Escape and unresolved-cycle assertions.

| Engine | Version reported | Half-alpha glyph samples | Opaque glyph samples | Blank region samples |
| --- | --- | ---: | ---: | ---: |
| Chromium | 147.0.7727.15 | 756 | 844 | 600 |
| Firefox | 148.0.2 | 956 | 1009 | 600 |
| WebKit | 26.4 | 956 | 1009 | 600 |

The first green run did not load a real axe bundle. The matrix now installs
the version declared in bench/browser.py into runner temporary storage with
npm lifecycle scripts disabled and requires a nonempty bundle before testing.
The separate precision workflow explicitly runs the ACT review and oracle
suites with A11Y_ACT_REPO set alongside the semantic replay and precision gate.
The [precision run for 62b517d](https://github.com/kinti/achander/actions/runs/50675666522)
is separate from these follow-up changes. Use the job logs for each revision.

## Verified follow-up, 2026-12-20

Both [CI](https://github.com/kinti/achander/actions/runs/50675821643)
and [ACT precision](https://github.com/kinti/achander/actions/runs/50675824656)
completed successfully on `062bd7a623a79df414548283d6e84088a4f55a14`.
All eight CI jobs passed. The three engine jobs ran 103 test scripts each
with the versions and pixel results shown above, including the real axe-core
4.14.1 comparison and per-node move regression. Each engine passed all
16 known-good keyboard and reflow controls. The 1,211 static ACT fingerprints
matched the prior baseline, including 818 passed or inapplicable examples.

The separate precision job covered the matrix's corpus-dependent omissions
and Chrome Beta. It verified 50 official assisted-rule examples, 44 with
answered questions, with identical outcomes after reversing the expected
labels. The gate evaluated 781 pairs, retained two pre-existing layout
exclusions (0ssw9k and afw4f7), reported 238 automatic detections and replayed
15 assisted failures separately. The upstream watch found two additions,
no removals and no modifications. The additions are outside the pinned
measurement. These checks do not establish a general false-positive rate.

This post-run record is local documentation appended after the verified commit.
