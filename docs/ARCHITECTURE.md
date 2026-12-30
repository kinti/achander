# ARCHITECTURE — the map

One file, the whole system. If you touch this project and read nothing else,
read this. Every claim here that can be pinned by a test IS pinned by
`tests/test_solido.py` — this document drifts, the tests fail.

## What this is

Achander is the machine half of WCAG 2.2 conformance work: an MCP server
(34 tools + 4 prompts) and a CLI (`achander`, also available as `a11ytoolkit`)
that audit, fix, document,
watch and hand off accessibility findings. The remaining human review is grouped by effort class. Zero dependencies at the core; Playwright/Pillow optional behind
import guards. Output es/en; wire keys English (`a11y-evidence-pack/3`).

## Browser launch policy

All Python Playwright launches route through `a11ydom._guarded_launch`.
The guard runs before the browser process is created. A Playwright driver
may already exist. On macOS, a read-only sandbox policy query checks the
Chromium Mach registration used during startup. A denial conservatively
blocks all local channels. This is a proxy for host restrictions, not a
per-engine capability test. If the private macOS query is unavailable, the
guard blocks in a marked Codex sandbox and otherwise delegates to Playwright.
A reported Mach registration denial also stops the fallback chain.
Automatic selection excludes drift channels. Explicit channel requests remain
available under normal policy. `A11Y_BROWSER_LAUNCH=0` prevents new launches
without closing an existing browser. No crash reporter settings are changed.

### Exact channels and incomplete comparisons

The interactive browser pool may fall back to another stable engine. Snapshots
and `achander engines` instead look up the exact requested launcher in the
shared channel registry. Unknown names fail before any driver starts.
Snapshots record `browser` and `browser_version` from the exact launch request
and the Playwright browser object respectively. The channel name is not an
independent verification of the binary. In particular, historical comparisons
with drift channels before this fix need repeating. Check the original
environment before drawing conclusions from them.

The matrix tries each distinct name once. Host denial ends further launches.
Pair results remain available for the captured channels. Exit 1 indicates
incomplete evidence (including a missing requested channel, fewer than two
distinct captures or uncertain focus). Exit 2 indicates measured divergence
in a complete matrix. Exit 0 requires a complete matrix with no divergence.
Inspect `engines_failed` even with `--out`. A launch policy error carries
`error_code=browser_launch_blocked` and `measurement_status=unmeasured`.
Missing Playwright remains a separate dependency error. The offline checks in
`tests/test_browser_ownership.py` validate routing and denial, not rendering.

## Static engine contracts

[Precision contracts F01–F66](ENGINE_PRECISION.md) connect each behavior to a regression test.
`_FindingSample.total` counts detections independently of retained paths and examples. Name candidate budgets report `coverage_truncated` and `omitted_candidates`.
`a11yaudit` records first ID targets and form owners while parsing, then resolves
forward references. The innermost open ARIA field accumulates visible descendant
text and image alternatives by element identity. Only roles that accept content
names consume this buffer. An inert ancestor or inherited aria-hidden excludes
button text. The paired exam rebuilds each source from its child seed and checks
both reports with completed_report_pages before scoring the transition.
See the [challenge protocol](../bench/README.md#paired-name-challenge).
Graphic attributes remain in native label and role buffers until the first
ID index is ready. Both lookup and auditing call `resolve_id_texts` before
reading names, including mandatory-field indicators.

The forms probe passes a Playwright JSHandle through snapshot, fill, observation
and blur within a single document. WeakMaps bind pre-submit data to DOM nodes.
The touched set tracks original field identity and form ownership. Disconnected
or reassigned fields count as missing. Samples contain source categories and
indices. They omit message text and entered values. Review the
[measurement contract](ENGINE_PRECISION.md#form-evidence-and-release-checks)
before changing these stages.

Language owners follow open frames, so text lookup
does not scan ancestors. `a11ydom` shares `_zoom_restrictions` with the static
auditor. `a11yfix` indexes protected ranges and verifies proposed viewport
edits by auditing the candidate before accepting the change.
`a11ygate` imports the page index and instance comparison from `a11ybudget`.
The guard compares against HEAD, while a budget uses an accepted report.
Neither creates stable identity when the HTML lacks one.

## Module map

| Module | One line |
|---|---|
| `server.py` | MCP stdio server: 34 tools, 4 prompts, routing/annotations dicts. `VERSION` lives in `__init__.py`; modules import it from the package, never from server (cycle-free). |
| `a11y.py` | CLI dispatcher (`SUBCOMANDOS` dict → module mains). |
| `a11yaudit.py` | Static auditor: 50+ signals, `CRIT` name maps, weighted 0-100 score, per-table header validation, description-list structure (`dl_structure`: dt/dd groups, div wrappers, stray items), sitemap and recursive link discovery (`audit_site` / `evaluate_site`), and `questions` for the oracle (what the engine cannot judge: never findings, never in the score). `incomplete_measurement` is shared by evidence packs and `completed_report_pages`. Both check the container and each page. The crawler tracks attempted requests separately from measured destinations, preserves path slashes and records discovery errors by source. `audit_conditions` and `audit_conditions_match` identify comparable rendered captures for budgets and ledgers. Static findings carry `stable_paths`. Failed URLs do not spend the crawl quota; the crawl stops at twice the quota in failures and reports `failed_pages_capped`. |
| `a11ydom.py` | Rendered auditor (Playwright): shadow DOM, state contrast, label in name, pointer target size (inline geometry and WCAG circle spacing), native scroller focus, focus occlusion, description-list structure, keyboard, forms, hover and screen-reader transcript. Browser pool, auto-detection and the `_TD` catalog. The rendered ACT checks share computed roles and a bounded model of parent relationships through slots, open shadow roots and same-root `aria-owns`. They check context roles, owned roles, prohibited ARIA properties and regular table header associations. Field name checks reuse the computed role and exposed tree. The keyboard audit observes delayed focus changes and tests reverse navigation before Escape and both directions afterwards. Its ACT measurement reports unresolved walks separately from observed stops. A bounded CSSOM scan gates the root rotation probe, which swaps the viewport, varies each dimension separately and restores the original size. Selected rules expose `act_targets` counts separately from findings and `act_skipped` for unresolved structures. The collector records per-selector `coverage` and aggregates rule totals separately from example samples. `frame_coverage` records frame discovery, successful scans, budget skips and unavailable documents. Frame and focus probe gaps propagate to `coverage_truncated`. The mask check holds node handles per frame and compares focused pixels against the corresponding background with and without the clip. Forced colors pairs the same nodes across emulation states. Both browser modes share driver cleanup and register context cleanup before page creation. The paired benchmark can observe the loaded page immediately before the collector runs. Shared navigation rejects HTTP errors. A load timeout on an available DOM returns `page_errors` and an explicitly partial report. |
| `a11yscroll.py` | Infinite-scroll audit (focus survival, announcements, feed end). |
| `a11ycrit.py` | Knowledge catalog: `_C` (86 criteria A/AA/AAA, es/en), `_EFFORT` (55 A/AA effort classes), `effort()`. |
| `a11yfingerprints.py` | Multi-hash template fingerprints (twin-page detection): three independent views per region (structure / classes / attributes, text always excluded, id-referencing volatile attrs excluded by design), template = the structure view, localized divergence {page, region, view} against the representative, one-representative-per-template sample suggestion (WCAG-EM Step 3 helper) — deterministic hashlib-only, CLI + suite, not a tool. |
| `a11ycorpus.py` | Versioned audit corpus (VK-LSVD translation): freezes a mutant-bank exam as a dataset release — pages + cases.jsonl (sealed ground truth keyed by WCAG criterion, engine-neutral) + hash-sealed MANIFEST + published reference baseline from this engine; `evaluate` scores any third-party submission (kill rate, placebo false positives, per-criterion confusion); a published version is never edited (D12 applied to data). CLI-only infrastructure, not a tool. |
| `a11yi18n.py` | Locale-pack loader: community `locales/<lang>.json` catalogs, English fallback, CLDR plurals, product overlays. |
| `a11yinit.py` | `achander init` — installs the AGENTS.md agent hook in user projects. |
| `a11yact.py` | ACT Rules interop: curated signal → ACT rule map, EARL 1.0 JSON-LD assertions from complete audit inputs. Proposed rules use their W3C proposal URLs. Rendered supplements for e086e5 and b33eff participate in EARL exports while the implementation report retains its static procedures for those rules. The separate implementation harness in `scripts/act_report.py` combines findings with static or rendered target selection. The precision gate replays sealed evidence against current questions separately from the automatic run. The precision gate and detection lock both require exactly one automatic assertion for every mapped rule and fixture URL. |
| `a11yroute.py` | The router — goal in plain language → ordered tools with why (deterministic word-boundary index over 19 routes es/en, honest `start` fallback) + sequential diagnosis (url/html): the cheap static pass is the vitals, its symptoms (forms, menus, video, animation, svg) order the next exams by expected yield — severity only breaks ties, the plan never replaces the catalog. |
| `a11yen301549.py` | EN 301 549 V4.1.1 (2026) standard data: SC→clause numbering identity (9.x web / 10.x documents / 11.x software, verified 55/55 A/AA against the standard's official applicability wizard), EN-only families (5, 6, 7, 8, 12, 13) as honest rows, mode→target derivation — pure data, no evaluation. |
| `a11ywiz.py` | Guided CLI wizard (3 questions → standard, audit, scope). |
| `a11yrgaa.py` | RGAA 4.1 (France) as data — the official government open-data JSON (DISIC, criteres.json) ingested by scripts/rgaa_ingest.py into rgaa.json (106 criteria / 13 topics, tests included, markdown flattened) with the complete mechanical bridge to WCAG (references → SC per criterion); loader + `rgaa_for_sc(sc)` reverse map + `standard_block`. The standard with NO levels (conformant/not) and French titles — the standard's own language. Data travels in-package (locales pattern). |
| `a11yannotate.py` | Per-element annotation kernel: deterministic element routes (`tag:nth-of-type(n)` from the root, ids ignored by design) stamped on findings as `paths` during the parse, and `annotate(html, report)` re-parses the same html with the same parent-linked route builder from a11yaudit, including implicit `tbody`, to resolve offsets and inject `data-a11y-id` attrs in one pass over the source slices; findings that cannot be placed land in `unplaced` (never a wrong mark), reports seal their source (`source_sha256`) and annotation flags `source_mismatch` when the html is not the one audited — CLI `annotate`, not a tool. |
| `a11ylocate.py` | Static name lookup shares native labels, ARIA field content and one-hop ID text with the auditor. One pass compares full normalized names. Returns counts and up to ten previews. Oversized input returns an error without a selector. |
| `a11ypatches.py` | CLI `patches` and MCP `a11y_patches` build `a11y-patches/2` with SHA-256 digests of the source and corrected HTML. Replay checks the fix list, count, declined items and output digest. Legacy /1 records report a narrower scope. A changed source is stale. |
| `a11ygate.py` | The write-time guard: `achander init` installs a client hook (Claude Code PreToolUse) so saves of user-facing files are audited against git HEAD — NEW high/medium findings refuse the write with the fix right there (the AI holding the pen applies it instantly); low severity and known findings warn. `A11Y_GATE=off` disables; the refusal carries the honesty line (filter, not verdict). The anchoring of verdicts in git keeps no state file — the project's own history is the baseline. CLI `guard`, hook protocol `--hook`. An unreadable hook payload fails open. A save the engine cannot audit fails closed: `decision: 'error'`, exit 1 from the CLI and exit 2 from the hook, with the cause in English or Spanish. `a11ytoolkit guard-hook` is the command `init` installs; the CLI dispatches it with the protocol of `guard --hook`. |
| `a11yscope.py` | Semi-automatic applicability scope (`a11y-scope/1`) — reads the reports' features block (positive evidence: media elements, form controls) and proposes structural exclusions (no video → 1.2.x, no forms → 3.3.x; embeds leave media undetermined), human confirms via answers, only confirmed exclusions become not-applicable downstream (evidence pack / VPAT / OpenACR); with standard=en301549 every row carries its EN clause and the families appear — machine proposes, human confirms, a proposal never excludes. |
| `a11ysemantic.py` | Opt-in local context and Tesseract evidence, keyed by static question ID. No changes to scores, sealed answers or ACT decisions. |
| `a11yoracle.py` | Semi-automatic oracle (`a11y-oracle/1`). Three approved ACT rules (qt1vmo, c4a8a4, 0va7u6) and proposal b49b2e require content judgments. Named headings have a separate limit of 50 questions. The report and sealed record carry `heading_questions_truncated` when needed. The implementation report checks omissions per rule. In addition, the static audit includes SVG image references and image objects when it asks them as `questions` (`QUESTION_RULES`, stable `question_id`), and `oracle(report, answers)` seals the answers with their observations: passed/failed only for an answer that cites a question_id of the report and brings an observation of its own, an answer carrying `expected` is rejected, everything else is cantTell. `verify_record` re-derives the results from the stored questions and answers. Evidence, never a verdict or a signature. Tool `a11y_oracle`; `scripts/act_report.py --answers` applies verified records to the official cases. |
| `a11ymutants.py` | The engine's sealed self-exam (WCAG mutation testing): seeded regenerable clean pages, 18 operators derived from the signal→criterion map (one violation per mutant), sealed answer log, placebo pages (any finding = false positive by construction), kill-rate exam — CLI + suite, not a tool. |
| `a11ywcag3.py` | WCAG 3 preview: re-groups 2.2 findings under the Sept-2026 draft's 46 outcomes (`_OUTCOMES`, exact names) via a curated criterion→outcome map — no score, no tier, no conformance claim (W3C has no official cross-map). Criteria the draft has no provision for (`_NO_EQUIVALENT`: 2.4.5, 2.5.8, 3.2.2) are listed apart (`no_equivalent`), never under an unrelated outcome. |
| `a11yvtt.py` | WebVTT caption quality (1.2.2): requires a complete download and checks the signature and cue timings before measuring caption content. |
| `a11ydocx.py` | DOCX structural screening: capped ZIP members, namespace-aware XML, images without alt, fake headings, document language and header rows. |
| `a11ypdf.py` | PDF structural screening: file limit 30 MB, tagged tree, title, /Lang, outline, /Alt, text layer and AcroForm labels. |
| `a11yjourney.py` | Blindfold journey verdict: friction log → deterministic scored task verdict; `_J` friction catalogue (journey_* patterns → criterion + bilingual remediation). |
| `a11yengines.py` | Cross-engine behavioral matrix: ONE url snapshotted in several browser engines (stable and drift channels via `a11ydiff.snapshot(engine=)`), pairwise divergence per pair — DOM-level facts (elements, focus order) block, the engine-computed accessibility tree is informational — honest `engines_failed`, `insufficient_engines` never fakes a pass. CLI + suite, not a tool (D17, like corpus/mutants). |
| `a11yclaims.py` | Scripted outcome checks |
| `a11ytransition.py` | Experimental field, timing, disclosure, retry and paired observations. See [transitions](TRANSITIONS.md). |
| `a11ycluster.py` | Idea 2: findings grouped by structural component signature (path stem without nth-of-type) with an impact estimate (`cluster` CLI, review only, no score). |
| `a11ypredict.py` | Ideas 3+6: differential interpreter between two reports (introduced, solved, worsened, uncertain, recommended existing checks; `predict` CLI). |
| `a11yrepro.py` | Idea 1: synthetic repro kits from findings (broken + fixed + discriminating test; nothing from the page travels; `repro` CLI). |
| `a11ywhy.py` | Idea 1 (crown): the accessibility inspector (`why` CLI) — rebuilds the accname decision chain for one element (winning branch, responsible reference, ignored visible text, simulated name without the wrong branch) and role provenance (author vs implicit). One resolver, not two: it reuses the audit parser, and an agreement gate pins the name against a11ylocate (mismatch is surfaced, never hidden). Review only. |
| `a11yfeedback.py` | Opt-in status text, focus and live update correlation. See [feedback](FEEDBACK.md). |
| `a11youtcomes.py` | Experimental task markers, notice duration and paired recovery checks. See [protocol](OUTCOMES.md). |
| `a11yretention.py` | Optional scripted observation of fields cleared across an action. See [field retention](RETENTION.md). |
| `a11ytrace.py` | Behavioral trace of keyboard or scripted journeys. Each step records the focus signature shared with snapshots, URL, live-region updates and notifications. Only eligible events can satisfy `expect_announcement`. Scripts must agree on actions and expectation positions and selectors. Incomplete evidence returns exit 1. Measured failures return exit 2. Dialog state is optional. The trace observes browser events, with no inference about spoken output. |
| `a11ypatterns.py` | APG keyboard contracts for high-risk ARIA widgets, tested live: visible dialogs (Esc closes, modal focus containment), tablists (ArrowRight/Left move focus — roving tabindex; selection follows focus or Enter/Space), disclosures (activation flips aria-expanded; menu buttons excluded — that pattern tests them), comboboxes (ArrowDown opens + flips aria-expanded; Esc closes), menu buttons (activation opens a visible menu; Esc closes + refocuses), sliders (arrows change aria-valuenow; the value trio exposed, its absence is its own 4.1.2 finding). Findings family `pattern_*` with bilingual remediation from the `patterns` locale section. Only patterns VISIBLE at load (opening closed dialogs means guessing a trigger flow — never on a live site). CLI + suite, not a tool (D17). |
| `a11ydiff.py` | Snapshot and regression diff of interactives, focus order and the computed tree. Open shadow roots contribute to inventory. A per-walk WeakMap determines node identity without page attributes. `focus_coverage` distinguishes complete, ambiguous and exhausted walks. Incomplete focus evidence propagates to diff, engine comparisons and focus-pinned structural budgets. `snapshot(engine=)` feeds the engines matrix. |
| `a11ybudget.py` | Error budget: only NEW blocking findings fail (exit 2); structural variant `--init-snapshot`/`--snapshot` applies the same doctrine to the rendered structure (accepted baseline of interactives + focus chain, focus = relative order of surviving keys, `removed_block`, review_date expiry). Instance budgets match findings by `stable_paths` (id, `data-testid`, ARIA name) before positional paths, and name in `sampled_counts` the signals measured only through a sample. |
| `a11yledger.py` | Coverage ledger: findings and resolutions across complete runs with matching capture conditions and coverage of previously measured pages. |
| `a11ydisprove.py` | Disprover: re-audits the original final URL and matches recorded capture conditions. The local authentication state for a replay must be provided separately. With more instances than saved paths, a finding is confirmed when the signal is still on the same page and rejected only with complete proof. |
| `a11yvalidate.py` | W3C Nu validator integration (url + html modes). |
| `a11ysarif.py` | SARIF 2.1.0 export for GitHub code scanning. Incomplete and failed source reports return errors. |
| `a11ybadge.py` | Honest SVG badge (score + date + scope, XML-escaped). |
| `a11yfix.py` | Deterministic autofix (zoom, autocomplete, lang/title, form-error layer). |
| `precommit.py` | pre-commit hook body (`achander-precommit`): audits each staged HTML path with the static engine and exits non-zero when findings meet the severity gate (medium default). `.pre-commit-hooks.yaml` at the repo root exposes it; no browser, no ratchet, never modifies files. |
| `a11ydoctor.py` | `achander doctor`: pure environment readiness check (interpreter, engine, locale packs, optional extras Pillow/certifi, launchers uv/node/git, Chromium presence for the rendered lane). No network, no browser launch; verdict 0 ready / 1 degraded / 2 critical. Diagnosis, not an audit. |
| `contrast.py` | Literal sRGB parsing, alpha compositing and contrast. Image sampling reuses a 256-entry linear-light lookup table. |
| `arialive_js.py` | Embedded aria-live monitor JS (`ARIALIVE_JS` string). |
| `arialive.js` | The raw monitor script (package-data; regenerate `arialive_js.py` from it). |

## Surfaces (all must agree — pinned in test_solido)

PyPI `a11y-toolkit` · GitHub releases · official MCP registry
(`io.github.kinti/a11y-toolkit`) · `server.json` · console scripts
(`achander`, `a11ytoolkit`, `a11y-toolkit-mcp`) · README counts · docs/gen-visuals.py.

## Release workflow

1. Review the working tree against the pending changelog, both READMEs and
   the affected reference docs. `make release V=X.Y.Z` stages the entire
   working tree and checks the staged content before committing. It uses
   `scripts/check_public_tree.py` and the optional private term list stored
   in the Git metadata directory.
2. Run `make test` with Chromium available. To rehearse a version, use a
   disposable checkout and run `python3 scripts/versionar.py X.Y.Z`. It
   updates the versioned surfaces, runs every `tests/test_*.py` suite, and
   regenerates `llms.txt`. Build the wheel and source distribution there
   and test the installed CLI.
3. `make release V=X.Y.Z` runs the release gate, creates a single
   `vX.Y.Z` commit and tag, and pushes them to `origin`. The tag triggers
   the PyPI and npm workflows. PyPI authorizes `kinti/achander` with
   `publish.yml` and the `pypi` environment. npm authorizes `kinti/achander`
   and `npm.yml` on GitHub-hosted runners. The MCP job
   waits for both exact package versions and a downloadable npm tarball
   before submitting `server.json` with GitHub OIDC.
4. Verify that PyPI, npm and the MCP registry all serve the tagged version.
   Record the tagged commit when handing the release to a consumer. Hosts
   that run synchronous Playwright on worker threads can use
   `A11Y_BROWSER_POOL=0` to give each call its own browser lifecycle.

See [Migration and compatibility](migration-achander.md) for the public
names, GitHub redirect and release verification commands.

The separate `scripts/act_review.py` selects examples outside the
implementation mapping. It can capture local browser evidence and replay
explicit observations against the pinned source hashes. A separate path
reads applicability and expectations from the local rule files and combines
reviewer checks per target on new pages. For a batch, it indexes the
atomic target results by source snapshot, rule and target ID before
evaluating composite inputs. Page summaries never supply target checks.
Reference outcomes
enter only the comparison stage. The audit engine never reads the records.
See [supplementary review](ACT-SUPPLEMENT.md).

For the ACT report, run `python3 scripts/act_report.py --repo /path/to/wcag-act-rules`
with Playwright, Chromium and the pinned fixture assets. The documented
profile adds `--scroll-browser webkit` to measure ACT `0ssw9k` in WebKit
and requires Chromium for the other rendered rules. Capture failures produce
`earl:untested` and exit 1. The `--answers` import requires a verified record for the current
URL, pinned HTML hash and rule questions. A recorded failure takes
precedence over an unanswered or omitted question, which otherwise keeps
the case at `cantTell`.

`a11ydom.py` computes roles from live DOM attributes, native HTML semantics
and contextual naming. Its rendered report samples the results in
`computed_roles` using the same target paths and frame budget as computed
names. `scripts/wpt_aam.py` runs the computed-role fixtures of HTML-AAM
and Core-AAM against that same resolver and Chromium's accessibility tree.
The audit findings and scores come from their existing rule checks.

## Decision log (the why, ADR-lite)

- **D1 — Zero-dep core.** Stdlib only; Playwright/Pillow optional behind
  import guards with graceful fallback. Agents install nothing to start.
- **D2 — es/en output, English-first everything else.** Bilingual output is
  the product; docs/wire/prose are English.
- **D3 — Signal IDs are frozen** (`img_sin_alt`…). They are IDs, not prose;
  renaming invalidates users' error budgets. (Kept through v5.0.0's rename.)
- **D4 — `not-run` ≠ `not-flagged`.** "Machine not asked" vs "machine looked
  and found nothing". Never conflate.
- **D5 — Evidence pack**: hash chain + embedded bodies (self-verifying),
  vendor-neutral empty signature block. The toolkit never claims conformance.
- **D6 — English wire keys, pack/2 (v5.0.0).** The frozen Spanish keys were
  the format's origin showing. Coordinated with the exchange pre-hardening.
- **D7 — Effort classes are data** (`_EFFORT`), emitted per pack row plus
  counts by class in `effort_pending`.
- **D8 — Review classes in evidence packs**. Pack/3 records classes and
  counts. The v2 verifier remains available for archived evidence.
- **D9 — Normative counts pinned** (test_solido): 55 A/AA set, per-criterion
  levels, effort distribution 23/19/13, and pack counts by class. Drift = red.
- **D10 — Disprover + ledger** (from Cloudflare's security-audit-skill):
  re-verify findings against the live page; accumulate coverage across runs.
- **D11 — Package layout (v4.0.0)**: `a11y_toolkit/` + `tests/`; console
  scripts and MCP wire unchanged.
- **D12 — Version discipline**: one command, three files, asserts, gates.
  Manual bumps drifted for 10 releases before this existed.
- **D14 — Contract tests (v5.6.0)**: schema ↔ dispatch ↔ firma reales,
  verificados parseando el dispatch y contrastando con `inspect`. Matan las
  clases browser= y auth_state-tirado. La forma del inputSchema también se
  valida (nada fuera de properties).
- **D15 — Journey budgets (v5.6.0)**: solo la fricción NUEVA (alta) o la
  degradación pass→peor bloquea el deploy; claves `criterio:señal` estables
  (D3); exit 2 = NO-GO, exit 1 = error de uso.
- **D13 — Blindfold testing (v5.1.0)**: the agent IS the non-visual user —
  tasks, not just rules. `blindfold-task` prompt drives perceive/act/log;
  `a11y_journey_verdict` scores deterministically (start 100, −25/−12/−5 per
  friction, −15 workaround; pass = completed, no high, no workaround, ≥85).
  Journeys enter the pack as `report:journey`. Usability evidence, never
  conformance: an AI agent is not a human screen-reader user.
- **D16 — VPAT honesty + ACT interop (v5.5.0+)**: the VPAT generator fills
- **D17 — Grow in signals, not tools (v5.17.0)**: a new check joins the existing tool unless it needs its own lifecycle (state, cache, separate CLI). The count only grows with new capabilities (a11y_route earned its slot by making all 33 an O(1) choice); quality-check inflation never adds slots. Pinned culturally by the registry listing cost: breadth is paid, depth is free.
  Remarks from the pack and leaves every Conformance Level at Not Evaluated
  unless an automated fail forces Does Not Support — only a qualified human's
  `overrides` (plus the signature block referencing pack.sha256) turn the
  draft into a claim. ACT/EARL mapping is curated and partial by design:
  only published rules that correspond directly; absence of findings is
  never asserted as pass. PNG decoding is stdlib-only (`contrast.py`) so the
  pixel-sampling path keeps the zero-dep core.
- **D18 — The sealed exam (mutation testing for WCAG, cross-industry
  translation)**: static corpora get memorized (public ACT test cases and
  every fixed fixture are in the LLM training corpora), so detection
  quality cannot be measured with them. `a11ymutants.py` builds the exam
  the way aviation builds simulator sessions: seeded, regenerable, never
  seen twice. The examinee is blind (gets only the HTML); the examiner
  keeps the sealed log (operator/signal/criterion) and opens it only after
  scoring. Placebos expose false positives by construction. The bank is
  DERIVED from the engine's own signal→criterion map (pinned by
  tests/test_mutants.py), not maintained in parallel; kill rate is clamped
  at 1.0 in the suite — a detection regression in ANY operator turns the
  gate red. Academic precedent exists (Ma11y 2024); the product delta is a
  regenerable exam shipped inside the analyzer.
- **D19 — Diagnosis orders, never trims**: sequential diagnosis inside
  `a11y_route` (url/html) reads the page's cheap vitals and its symptoms
  decide which exam carries the most information next — differential
  diagnosis, not a fixed criterion priority (a page without forms does not
  need the form exam however severe 3.3.1 is on paper). Severity only
  breaks ties, the rendered deepener closes the plan, and the guarantee is
  explicit in every response: the full catalog stays one route(goal) away.
  The goal-routing behavior for plain goals is unchanged.
- **D20 — Identify by intersection, localize by view (multi-hash
  fingerprints)**: a single hash of a page breaks the moment a csrf token,
  a per-page id or a timestamp changes — every periodic audit becomes
  either a full rebuild (expensive) or a frozen snapshot that lies.
  `a11yfingerprints.py` hashes every page from three independent
  normalizations (structure / classes / attributes), always excluding text
  and the id-referencing volatile attributes, so volatile noise can never
  split a template. The template IS the structure view (a declared rule,
  not fuzzy similarity); the views that diverge against the representative
  localize the change ({page, region, view} — "header diverges in classes,
  footer identical"). The output suggests one representative per template.
  Sample selection also considers relevant differences in content and interaction.

- **D22 — Frozen beats regenerated (a published corpus version is never
  edited)**: the mutant generator evolves with the engine; a benchmark
  that silently changed underneath a published score is broken. The
  corpus ships pages as files, seals every hash in a versioned MANIFEST
  (same tamper-evidence DNA as the evidence pack), and changes ship as a
  NEW version with a changelog entry — D12 applied to data, not code.
  The evaluation contract is engine-neutral (WCAG criterion codes, not
  our signal names): anybody's evaluator can be scored, ours included,
  by the same harness (`results/reference.json` ships WITH the dataset).

## Trap catalogue (each class cost a bug — recognize the class)

| # | Trap | Guard |
|---|---|---|
| T1 | Silent `str.replace` no-op (anchor absent) | **Assert every anchor.** Three historical bugs. |
| T2 | Regex renamer over code eats syntax (`informe:` prefix ate `if x in informe:`) | Scoped quoted-literal renames only; full suites before commit; grep result for orphans. |
| T3 | Renaming Python keys misses injected-JS bare keys (`foco:`) | After any rename: run the rendered path (test_dom/test_cli) and grep `_ESTADO`/`evaluate` snippets. |
| T4 | Count drift across surfaces (54 vs 55; README vs catalog) | Pin in test_solido against the normative source, not against prose. |
| T5 | A public surface without its own boundary test (CLI broke 3.7→3.9.1; MCP dispatch ignored a param in 3.13.1) | Every surface gets a subprocess/boundary test, not just the function. |
| T6 | Version literals pinned in tests | Derive from `a11y_toolkit.__version__` / `server.VERSION` (same single source). |
| T7 | stdlib floor is 3.9 — no `tomllib` (3.11+) | Regex-parse config in tests. |
| T8 | Playwright context destroyed mid-walk (focus-triggered nav) | Catch and treat as a 3.2.1 signal, never a crash. |
| T9 | aria-live panel self-observation loop (`role="log"` panel) | Documented in SKILL.md — do not reintroduce. |
| T10 | Browser hardcoding | Auto-detect chain chromium→firefox→webkit→chrome→msedge; pool reuse. |
| T11 | `mcp-publisher` run outside repo root | `server.json not found` — run from repo root; token expires ~1h. |
| T12 | Release stages local operational notes | Keep working artifacts outside the public tree and check staged content before creating the tag. |
| T13 | Changelog announces a fix that never landed (edit lost between batch writes; "verified" by the script's print) | Re-read the file after the write; assert the fixed string exists post-write; pin the reproduction. |
| T14 | Release cut by hand without versionar (tag ≠ file versions; PyPI rejects duplicate wheel) | `make release` / versionar ALWAYS, even for fix-only releases. Burned tag = superseded, never edited. |

## Where things live

- Spec of the pack: `docs/evidence-pack-schema.md` (+ `evidence-pack.sample.json`)
- Effort table (citable, generated from `_EFFORT`): `docs/effort-class-table.md`
- Client configs: `docs/clients.md` · visuals: `docs/gen-visuals.py` (`make visual`)
- Skill: [Achander agent instructions](../skills/a11y-toolkit/SKILL.md)
- Benchmark vs axe: `bench/` · CI: `.github/workflows/` (ci, publish on `v*`, monthly bench)
- Contribution rules incl. the signal checklist: `.github/CONTRIBUTING.md`


## Comparison boundaries

The source parser records direct tracks per player. The rendered pass checks
direct children and merges capped examples separately from counters. See
[MEDIA-REVIEW.md](MEDIA-REVIEW.md). Offline evaluation has three separate
units. The archived CSV counts criterion matches per example. The axe
fixture harness compares DOM identities. The holdout scorer joins locked
targets and adjudicated labels. [VALIDATION.md](VALIDATION.md) defines the
inputs and what each denominator supports.


### Responsive images and optional state evidence

The static parser stores the first candidate from a preceding direct
picture source on the open picture frame. An img with no src can use its
own srcset or that picture candidate. Both image review questions share
the same representative resource. No request or viewport selection occurs.
The rendered audit uses a page-local comparison for body text, then two
independent before/after observations for keyboard and synthetic motion.
Only observed changes increase reviewPromptTotal, including after the
20-sample cap. Probe exceptions are returned as state_probe_errors.
These observations do not change the score or the coverage of other rules.


## December audit regression contracts

Read [A01–A14](AUDIT-2026-12.md) before changing guard, evidence,
scope, channel selection, reviewer intake or release handling.
Run `python3 tests/test_audit_closure.py` with local browser launch disabled.
Never treat this offline suite as a replacement for rendered CI.
