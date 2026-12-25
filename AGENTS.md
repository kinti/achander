# AGENTS.md — working on Achander

Rules for coding agents (and humans) contributing to this repository.

## What this codebase is

A zero-dependency (stdlib-only) WCAG 2.2 accessibility engine + MCP server
(34 tools) + CLI. Python 3.9+. The engine runs as an MCP server, a CLI
(`a11ytoolkit`), and is vendored by achander.com (production; repo
`a11y.es`). Zero telemetry is a product promise — never add phone-home code.

## The constellation (who consumes this engine)

This is the PUBLIC layer of a 4-repo system (canonical map lives in the
private `a11y-toolkit-pro/ARCHITECTURE.md`):

- **a11y-toolkit-pro** (private) — the consulting playbook (508 GSA tree,
  tender annexes, WCAG-EM sampling, remediation planning), extracted from
  this repo on 2026-11-04 by founder decision. Depends on this engine,
  never the reverse. Nothing from those modules comes back here.
- **achander.com** (private product; repo `a11y.es`) — vendors this engine
  into its Docker image; changes here ship to production via their sync
  ritual. The public home of the project is https://achander.com.
- **Lince/cpa11y** (private product) — pins this engine by commit.

Implications for ANY change here: keep the engine runnable with the pro
package absent; the conformance deliverable builders (`a11yevidence`,
`a11yvpat`, `a11yopenacr`, `a11ystatement`) LEFT this repo in 5.81.0 and
live on the commercial platform now: never reintroduce them or new
conformance capability here — the SaaS owns the signing workflow. Severities/messages are calibrated
against expert review — a change that moves a score is a public behavior
change and needs its regression test in the same commit.

## Non-negotiable invariants (all pinned by tests — `make test` runs them)

- `python3 tests/test_solido.py` — es/en message catalogs key-identical, every
  finding has `_rem` remediation, version files aligned, tool/prompt counts
  consistent across every surface, hostile-HTML fuzz never crashes.
- `python3 tests/test_naming.py` — the public surface and the code are
  English-only: tool params, enums, dict keys, identifiers, string-key READS,
  phrase-table/JS placeholder consistency. Spanish lives ONLY in `lang=es`
  output content and comments.
- `python3 tests/test_contract.py` — tool schema ↔ dispatcher ↔ function
  signature must agree mechanically.
- Signal→criterion map and Understanding-URL coverage are pinned in test_solido.

## Conventions

- Release flow: `make release V=X.Y.Z` (atomic bump, full-suite gate — every
  `tests/test_*.py` by discovery, single
  v-prefixed commit, tag, push — PyPI publishes the tag). No intermediate work
  commits; the working tree is picked up whole. The bump REFUSES an empty or
  missing `## main — pendiente` (the VITAL rule made mechanical: the
  publication rides in the same commit or the release does not start). The
  push also ENSURES the GitHub Release for the tag (notes from this
  CHANGELOG, `--latest`; the Releases page does not come from a push — it
  once sat at v5.81.2 through fifteen tags).
- Internal/strategy material NEVER goes in this repo (pre-commit guard blocks
  it; drafts live outside). Public docs are English; CHANGELOG keeps history.
- Bilingual output: every user-facing message exists in es AND en catalogs.
- Finding emission: `add(severity, 'X.Y.Z', 'signal_name')` — a new signal
  automatically joins the signal→criterion map (test re-derives it); a new
  message key needs its `_rem` twin in both languages.

## After changing anything

```bash
make test   # all suites; red means the invariant you touched is load-bearing
```

The accessibility rule applies to this repo too: it must audit clean.

## VITAL: publish every change (founder rule, 2026-11-01)

**Any change to public capabilities MUST ship with its publication in the
SAME commit** — no exceptions, no "later":

1. **CHANGELOG.md** — entry in the `pendiente` section at the top (what
   it is, which pattern it comes from, what it does NOT do).
2. **README.md AND README.es.md** — both, always: if the change adds or
   alters a user-facing capability, it goes in the command examples
   block; if it changes numbers or coverage claims, those lines update
   too. The Spanish README is a full sibling, never a stale translation.
3. If it alters architecture: **docs/ARCHITECTURE.md** (the module map is
   pinned by test_solido).
4. If it touches deployment of the SaaS: **deploy/README.md** the same
   day (the tunnel-era lesson: a runbook describing a dead architecture
   cost an hour of diagnosis).

Red means the publication invariant you touched is load-bearing.

## Static audit, autofix and regression comparison

Read [docs/ENGINE_PRECISION.md](docs/ENGINE_PRECISION.md) before changing
label associations, referenced names, protected HTML, form owners or instance
identity. It maps F01–F66 to implementation and counterexamples. Run
`python3 tests/test_engine_precision.py` for focused feedback, then `make test`.
Run `python3 tests/test_precision_dynamic.py -v` for F40–F47. A Node check
uses simulated DOM objects. The Chromium test must run separately before
claiming rendered behavior. Keep the form snapshot in the original document
and do not submit real customer forms for verification.
Record skipped browser or local HTTP coverage separately from passing checks.


## Local browsers on macOS

Before using Playwright, run `python3 -c "from a11y_toolkit.a11ydom import check_browser_launch; check_browser_launch()"`
with the intended interpreter. This only checks launch policy. If blocked,
set `A11Y_BROWSER_LAUNCH=0` for local checks and leave real browser coverage
to a permitted runner. Avoid ad hoc launches, retries with other channels,
and changes to macOS crash reporting. Use `_guarded_launch` in all Python
paths including async fixtures. Test with `python3 tests/test_browser_ownership.py`
and a fake driver. A blocked browser suite cannot count as passing.
Keep snapshots on exact channels. Never substitute Chromium for a missing
drift channel. Check `complete` before using pair results as a release gate.

## CI runners (GitHub): a cancelled lane is not a code regression

The `playwright (firefox)` lane hangs on a slow GitHub runner from time
to time (killed at the timeout, run shows `cancelled` with a red X on
main). Same sha, same workflow: the tag run passed in ~17 min while the
main run died at the timeout. Playbook, in order:

1. Compare the tag run and the main run for the SAME sha before
   touching code. If one is green, it is a hung runner, not a bug.
2. Rerun only the dead job: `gh run rerun <run-id> --failed`, then
   watch. Do not re-release for this.
3. The lane timeout lives in ci.yml (50 min as of 2026-12-24; normal
   is ~17). If a lane dies at 50 TOO, stop calling it a slow runner:
   reproduce locally on that channel and find the hung suite by name.
4. Publication is never affected by a cancelled main run: the release
   gate queries CI with `branch=$TAG`, so it polls the tag's own run
   exactly and never confuses it with a main push sharing the same SHA.
   A red tag CI blocks every store; a cancelled main run blocks nothing.
5. Machine-dependent budgets (wall-clock performance tests) enforce on
   the LOCAL release gate and DECLARE the skip on CI (`CI=true`): a
   fixed wall-clock threshold is not reproducible across runners. A
   declared skip carries its measurement and reason — never a disguised
   green. And every suite file keeps the `sys.path` bootstrap to the
   repo tree: without it the import resolves against the INSTALLED
   package on the author's machine (stale) and crashes with
   ModuleNotFoundError on CI, where nothing is installed (the v5.89.0
   to v5.89.2 tags went red on exactly that — three blocked releases
   for one missing bootstrap line).

## Comparative validation

Read [VALIDATION.md](docs/VALIDATION.md) before reporting engine comparisons.
Run `python3 tests/test_validation.py` and `python3 bench/panel.py`.
Never replace the historical CSV or train on a reserved evaluation panel.
Keep contributor reports, W3C listings and independent adjudication separate.


Run `python3 tests/test_act_gaps.py` for F52–F56. The 37 historical
criterion misses are distinct from the 37 approved rules. Treat a new
question as review coverage only. Check the browser lane and the pinned
ACT gate before reporting a change in automatic consistency.


For F63–F66 run `python3 tests/test_static_metamorphic.py`. Never cap candidate processing silently.

For F57–F62 see [semantic evidence](docs/SEMANTIC.md). Run
`A11Y_ACT_REPO=/path/to/act-pin python3 tests/test_semantic.py`.
Do not convert OCR text, token overlap or a previously answered example
into an automatic decision. Never pass the replay output to a blind reviewer.


## December audit regression contracts

Read [A01–A14](docs/AUDIT-2026-12.md) before changing guard, evidence,
scope, channel selection, reviewer intake or release handling.
Run `python3 tests/test_audit_closure.py` with local browser launch disabled.
Never treat this offline suite as a replacement for rendered CI.
