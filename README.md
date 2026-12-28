# Achander

<div align="center">

<img src="brand/achander-logo-principal.svg" alt="" width="360">

**Open-source WCAG 2.2 accessibility testing engine and MCP server**

**Find accessibility issues. Understand how to fix them. Verify the fix.**

Audit websites, HTML, documents and interactive workflows from your
terminal, coding agent or CI pipeline.

Python 3.9+ · MIT · Zero core dependencies · Zero telemetry · English, Spanish and Brazilian Portuguese output

[Quickstart](#-quickstart) · [MCP setup](docs/clients.md) · [Choose a check](#-choose-the-right-check) · [Validation](#-coverage-and-validation) · [Documentation](docs/) · [Español](README.es.md) · [Galego](README.gl.md)

[![CI](https://github.com/kinti/achander/actions/workflows/ci.yml/badge.svg)](https://github.com/kinti/achander/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/a11y-toolkit)](https://pypi.org/project/a11y-toolkit/)
[![npm](https://img.shields.io/npm/v/%40kinti%2Fa11y-toolkit)](https://www.npmjs.com/package/@kinti/a11y-toolkit)
[![Downloads](https://img.shields.io/pypi/dm/a11y-toolkit)](https://pypistats.org/packages/a11y-toolkit)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![ACT automatic: 34 of 37 approved rules complete](https://img.shields.io/badge/ACT%20automatic-34%2F37%20approved%20rules%20complete-brightgreen)](https://github.com/kinti/achander/blob/main/docs/act-report-summary.md)
[![Dependencies](https://img.shields.io/badge/core%20dependencies-zero-blue)](pyproject.toml)

</div>

## Why Achander?

| Capability | What you can check |
|---|---|
| **WCAG 2.2 coverage** | Automated signals across 50 of 55 A/AA criteria (91%), every one with its remediation in English, Spanish and Brazilian Portuguese. |
| **Keyboard as a first-class check** | Focus order, traps, screen-reader transcripts and blindfolded task verdicts — not just static HTML scanning. |
| **Verifiable evidence** | Snapshot diffs across deploys, finding re-verification and sealed oracle records: every claim you show can be reproduced. |
| **Regression prevention** | Structural budgets, engine matrices and a write-time guard stop new findings before release. |
| **Provenance on every report** | Engine, version and the browser that actually ran, stamped on every audit. |
| **Transparent validation** | Public benchmarks against the W3C corpus and axe-core, reproducible tests, documented limitations, honest scores. |

### Tested against the W3C ACT Rules

| Validation | Result |
|---|---|
| Automatic run | **34 of 37** approved rules complete |
| With assisted review | **[37 of 37](docs/act-oracle-review.md)** · The review agent could see expected outcomes in 11 cases. |

Automated testing cannot establish full WCAG conformance — every score in
this engine says so next to the number.
[Results](docs/act-report-summary.md) · [Methodology and limitations](docs/act-oracle-review.md) · [Benchmarks and accuracy](#-coverage-and-validation)

## Check text contrast locally

Run these two checks with [uv](https://docs.astral.sh/uv/). The first run downloads Achander.

```sh
uvx --from a11y-toolkit achander pair "#999999" "#ffffff"
uvx --from a11y-toolkit achander pair "#767676" "#ffffff"
```

On white, **#999999** gives **2.85:1**. Achander suggests **#767676**. The second command confirms **4.54:1**, above the **4.5:1** WCAG AA minimum for normal text.

<img src="docs/contrast-example.svg" width="600" alt="">

<details>
<summary>Watch it work: audit, fix and regression guard (GIFs)</summary>

![Achander identifies a missing image alternative and an unlabeled field, suggests a darker text color and audits the corrected page.](docs/demo.gif)


![Two new findings block a save. After both fixes, the file can be saved.](docs/gate-demo.gif)


</details>


The same engine ships **34 MCP tools, 4 prompts and a skill** for coding
agents, and runs anywhere MCP runs: Claude Code, Cursor, Codex CLI,
GitHub Copilot, Windsurf, Cline, OpenCode and Zed.
[Client setup guide](docs/clients.md) · [Install options](llms-install.md)



## ⚡ Quickstart

### Try the CLI

Install the CLI with `uv tool install a11y-toolkit` or run
`python -m pip install a11y-toolkit` in your project's Python environment.
Then audit a public page or pass `--file page.html` to audit local HTML.

```sh
achander audit --url https://example.com
```


<details>
<summary>TLS troubleshooting, standards profiles and migration notes</summary>

If Python reports a TLS certificate verification error, check the site's
certificate chain and the trust store used by that interpreter. With `uvx`,
choose an installed Python configured to trust the site's certificate chain.
Replace the example path with the path to your Python executable. Installing
`certifi` into the same environment also works: on a TLS verification
failure the engine retries once with its CA bundle (optional aid, never a
dependency).

```sh
uvx --python /path/to/python3 --from a11y-toolkit achander audit --url https://example.com
```

For reports that need European or French references, add the matching profile.
The standards guide also covers the EAA references and the Section 508
mappings. [Standards and mappings](docs/standards-coverage.md)

```sh
achander audit --url https://example.com --standard en301549
achander audit --url https://example.com --standard rgaa
```

Already using a11y-toolkit? Your installations, MCP configurations and
`a11ytoolkit` scripts keep working. `achander` is included when you upgrade.
[Migration and compatibility](docs/migration-achander.md)

</details>


Each finding includes a WCAG criterion, severity and remediation, plus a
ready-to-paste `fix_prompt` for your coding agent. Element findings also
carry `locations`: the source position of each instance's opening tag
(1-based line, column of the `<`), aligned with `paths`, so editors, SARIF
exporters and `annotate` marks all land on the element instead of guessing.
Auditing a component or template file (`--file widget.astro`) runs in
fragment mode: element findings fire with their lines, page-level signals
(language, title, bypass, page headings) do not apply to a file that is not
a document, and the report says `mode: "fragment"`. Check `not_measured` for
the criteria that this audit did not measure. Run
`achander route --url https://example.com` to see what to check next, and
`achander doctor` to see what this machine can run right now (no network, no
browser launch).
The CLI writes UTF-8 on every platform, so a report sent to a file or a pipe
(`> report.json`) is a valid file on Windows too.

### Connect your coding agent

> mcp-name: io.github.kinti/a11y-toolkit

Register a **stdio** MCP server with the command and arguments below. Use
the configuration format supported by your client. [Client setup guide](docs/clients.md)

```text
command: uvx
args: --from a11y-toolkit a11y-toolkit-mcp
```

For the npm launcher, use `npx -y -p @kinti/a11y-toolkit a11y-toolkit-mcp`.
It bundles the engine and uses a local Python 3.9+ interpreter. For Gemini
CLI, install the repo as an extension: `gemini extensions install
https://github.com/kinti/achander` (ships `gemini-extension.json`). For
Claude Code, install the plugin straight from this repo:
`/plugin marketplace add kinti/achander` then
`/plugin install a11y-toolkit@achander` (ships `.claude-plugin/marketplace.json`).
[Install options](llms-install.md)

npm releases use GitHub OIDC. The official MCP registry entry is published
once PyPI and npm serve the version. [Release workflow](docs/ARCHITECTURE.md#release-workflow)



### Enable browser checks

Use the same Python environment for Playwright and the CLI or MCP server.
Install Chromium for browser checks and Pillow for image decoding in
pixel-based contrast checks.

```sh
python -m pip install a11y-toolkit playwright pillow
python -m playwright install chromium
```

<details>
<summary>All browser and rendered checks (examples with expected evidence)</summary>

```sh
# Check launch policy without starting a browser. Installation and rendering are separate checks.
python -c "from a11y_toolkit.a11ydom import check_browser_launch; check_browser_launch()"
# A11Y_BROWSER_LAUNCH=0 blocks new local launches. Run browser checks in CI if macOS denies Mach registration.
# Checks keyboard scrolling and captures focus evidence with background animations paused.
achander kbd https://example.com > keyboard.json  # inspect cycle, reverse exits and act_skipped (a1b64e)
achander reflow https://example.com --mode text-spacing > spacing.json  # 1.4.12 overrides injected: only NEW clipping/overlap counts
# review_prompts lists detected cycles that are not confirmed traps (2.1.1: is the exit documented?)
# Chromium matched 11/11 examples. Local WebKit left 5 unresolved, including all 3 traps.
# Only on your own staging fixture. This command submits test data.
achander forms https://staging.example.test/form > forms.json
# Read measurement_status and measurement_gaps before interpreting findings.
# form_evidence includes up to 20 samples. An unchanged hint cannot prove an error was identified.
achander dom https://example.com > rendered.json  # includes keyboard focus under CSS masks
achander dom https://example.com/catalog > catalog.json  # ACT checks for ARIA roles and table headers
achander dom https://example.com/booking > booking.json  # field names and page rotation
achander dom https://example.com/media > media.json  # inspect language, frame and media evidence
achander dom https://example.com --browser webkit > wk.json  # Safari's engine, first-class: the report stamps engine, version and the browser that actually ran
achander dom https://example.com --browser chrome-beta > drift.json  # drift watch: tomorrow's Blink today; auto never picks a channel, the stamp says what ran
# Incomplete name checks stop the save. See docs/AUDIT-2026-12.md for strict_identity.
achander guard --file page.html
# Resolve scope conflicts with a reviewer and reason before any conformance claim.
# Inspect role_changes separately from the computed accessibility tree.
# Compare exact channels. A missing channel makes the run incomplete (exit 1).
achander engines https://example.com --engines chromium,chrome-beta,webkit -o matrix.json
# Inspect complete, engines_failed and browser_version. Blocked launches report browser_launch_blocked.
# Engine matrix: chromium (plus chrome/msedge and six drift channels), firefox, webkit — the three engines with real users.
# Two declared candidates with entry conditions: Ladybird (fourth independent engine, WebDriver alpha since Nov 2026) joins when its accessibility tree and automation coverage mature; safaridriver joins as the real-Safari adapter when a client requires physically verified Safari.
# Check requires_media_review and inspect the player. A track needs a nonblank src.
# Check review_prompt_count and state_probe_errors separately. Prompts are unscored.
# Static image questions also cover srcset and picture candidates without src.
# Recount historical misses with their review sources from a checkout.
python3 bench/panel.py > panel.json
achander dom https://example.com/chart.svg > chart.json  # partial coverage, inspect page_errors
achander dom https://example.com/news > news.json  # inspect review_prompts for frames and hidden images
# Rendered baselines now use field_name_missing (4.1.2) in place of field_label (3.3.2).
# orientation_rotation (1.3.4) records a measured quarter-turn. Check essential use manually.
achander earl --from-audit catalog.json -o findings.json  # links to the ACT proposals
achander snapshot https://example.com --out before.json
# Repeat after the change with --out after.json
achander diff before.json after.json             # exit 1 if the focus walk was incomplete
achander audit --url https://example.com/docs/ --pages 5 --no-sitemap
achander audit --url https://example.com/schedule  # includes multilevel header review
```

The browser audit checks required ARIA parents and children, prohibited
global ARIA properties and table headers with no associated cell.
`act_targets` counts candidates for selected checks. `act_skipped` identifies
unresolved structural checks.
[Scope, examples and limitations](docs/PRECISION.md#16-act-target-selection-and-structural-rules)

The CLI has no browser option and uses the first engine it finds. Choose the
engine with the `browser` argument of the MCP tools. If your MCP client uses
an isolated `uvx` environment, launch it from the
browser-enabled environment instead. Set its command to that environment's
`a11y-toolkit-mcp` executable. Rendered checks also support installed Firefox,
WebKit, Chrome and Edge.

The [media and graphics checks](docs/MEDIA-REVIEW.md) flag standalone
unnamed SVGs and audio players without transcript clues for review. They
cannot determine whether a transcript is accurate. Chapters and empty
description references leave the review open. Rendered visual checks
account for ancestor opacity. Source checks resolve repeated inline display
and visibility declarations. Both passes check unnamed presentation frames
with an explicit nonnegative tabindex or nonblank global ARIA, subject to
the usual visibility and tab order exclusions. The rendered pass
also checks hidden ancestors before reporting unnamed controls and uses
the resolved role to exclude presentation tables.

Rendered JSON may include `review_prompts` with a question and target
selectors for matching frame names with different sources or images
that have alt text and explicitly set aria-hidden. Additional questions
highlight possible language mismatches and nearby media alternatives.
`review_prompt_count`
includes prompts beyond the 20 samples. These questions do not affect
the score. The [supplementary ACT capture](docs/ACT-SUPPLEMENT.md) also
records keyboard and structural changes in trusted local examples.

The static audit honors HTML initial exposure like the rendered pass:
closed `<dialog>`, closed `<details>` (its summary stays exposed), closed
`[popover]` and `<noscript>` content are not reported as unnamed or
unfocusable, and `<a href="">` is audited as the real link HTML says it is.
`a11y_snapshot` runs right after a browser audit in the same session, and
`a11y_contrast_dom` returns a load timeout as an error object. When `load`
exceeds the timeout but the DOM is complete, `a11y_audit_dom` audits the
rendered page and lists it in `page_errors`; raise `timeout` for slow sites.
Same-origin iframes beyond the frame budget (or unreachable ones) are listed
there too: findings stand, and budgets and `a11y_disprove` treat the
measurement as not complete.
When `coverage_truncated` is true, the score describes only what was
measured. Budgets, the ledger and rechecks reject incomplete reports,
including pages inside a batch. Showing up to six examples is safe when
`count` covers the full measurement.

The rendered audit checks up to eight masked controls per scanned
document at keyboard focus. It compares their pixels with and without
the mask. Complete loss is high severity. Partial loss prompts a low
severity review. Skipped or unstable probes appear in `coverage`.
The MCP tool `a11y_forced_colors` compares up to eight controls by node
identity. Verify focus indicators with a keyboard in Windows High Contrast.

Snapshots include interactive elements in open shadow roots. Check
`focus_coverage` for `identity-incomplete` or `limit-incomplete`. In
either case the diff returns `ok=false` and `focus_inconclusive=true`.
Recapture both sides after upgrading if an old snapshot omitted shadow
controls. [Measurement details and regression tests](docs/PRECISION.md#15-stability-checks)

`scroll_region_native_focus` flags scroll regions that rely on the current
browser to supply focus. The low-severity finding asks for a Tab and arrow-key
check in supported browsers. Use `a11y_audit_dom` with `browser: "webkit"` to
inspect WebKit when it is installed. Regions with no focus stop in the engine
under audit still generate `scroll_region_unfocusable` (2.1.1).

`computed_names` shows up to 200 non-empty names for visible elements, with
controls first. A field uses its label, and a control referenced by another
widget's label can contribute its value. `line_clamp_truncation` asks you to
review clipped text. A visible, keyboard-reachable disclosure associated via
`aria-controls` is exempt from this heuristic. The static table review
applies to visible tables with multiple header levels and missing explicit
associations.


</details>


## 🧭 Choose the right check

| If you need to… | Start with… |
| --- | --- |
| Scan a page, local HTML or a small site | `audit --url`, `audit --file` or `audit --url … --pages 5` |
| Check rendered contrast, focus or small targets | `dom` or `contrast-dom` |
| Walk a keyboard route or check a layout at 320 CSS pixels | `kbd`, `trace` or `reflow` |
| Check interactive behavior such as errors, hover or infinite scroll | `forms`, `hover`, `scroll` or `patterns` |
| Find out whether a task can be completed without seeing the page | Prompt `blindfold-task`, then `a11y_journey_verdict` |
| Inspect what a browser exposes to assistive technology | MCP tool `a11y_sr_transcript` or prompt `blindfold-task` |
| Screen documents or captions | `pdf`, `python -m a11y_toolkit.a11ydocx` or `vtt` |
| Scope a conformance claim or export findings | `scope`, `sarif` or `earl` |

Form checks can submit test data. Run them against a test site or an
environment where submissions are expected. [Examples and command options](docs/cookbook.md)


## 🔧 From a finding to a verified fix
<details>
<summary>Locate, recheck, contrast, photo contrast, CI regression blocks and the repair loop</summary>


### Locate the issue and recheck it

Run these commands on the same local HTML file. The annotated copy marks
the elements the report can locate in the original source, and
`marks.json` lists the path of each marked element plus its `line` and
`column` in the source.

```sh
# Static audits keep scanning after oversized tabindex and ARIA integers.
# Long decimal references are safe. Positive tabindex checks use HTML integer prefixes.
# Check custom button/link roles for missing or unparseable tabindex.
# Confirm keyboard access after scripts run. Each SVG control counts once.
# Check fallback roles, keyboard access and live regions
A11Y_FORBID_PRIVATE_ORIGIN=1 achander audit --url https://example.com  # strict origin checks on every HTTP redirect
achander audit --file page.html --strict-encoding  # fail on lossy UTF-8 decoding
achander audit --file buttons.html  # check button names with content-visibility:hidden and visibility:initial
achander audit --file controls.html  # check buttons restored by inline visibility:visible
achander dom https://example.com  # inert text and images do not name a button by content
achander audit --file page.html > audit.json  # check numeric ARIA values, including invalid NaN and 1_0
# Find a button by its accessible name
achander locate --file page.html --query "Save" --role button
# Compare HSL and RGB rounding
achander pair "hsl(0 0% 30%)" "rgb(30% 30% 30%)"
achander annotate page.html --report audit.json -o annotated.html --marks marks.json
```

![The demo email field is outlined and tagged m1. The marks.json panel shows two findings with the same tag.](docs/annotated-page.png)

In the demo, mark `m1` locates both findings on the email field. The field
uses only a placeholder as its label and has no `autocomplete` attribute.

Apply the remediation in `page.html`, then repeat the audit. For text contrast,
`achander pair "#767676" "#ffffff"` measures the color pair and reports the
thresholds. Use a rendered check for text over images and gradients.

### Find a control and check a translucent color

```sh
achander locate --file page.html --query "Pay" --role button
achander pair "#0008" "#ffffff"
```

Audit and lookup share native labels, button values and ARIA field content.
Lookup compares complete names before shortening previews. Oversized HTML
returns an error without a selector. Contrast uses 8-bit sRGB, rounds
fractional RGB channels and accepts `transparent` and four-digit hex.
A translucent background assumes white underneath. Invalid components
return an error without a ratio.

Run `achander mutants --seed 572 --n 2160` to check detection against paired
pages. An incomplete measurement leaves the rate unset. See the
[synthetic benchmark](bench/README.md#paired-name-challenge).

### Check text contrast over a photo

Measure white text against the pixels in its headline box. `worst_zone`
identifies the cell with the lowest share of pixels reaching the 4.5:1
threshold for normal text.

```sh
achander image docs/contrast-demo-photo.jpg --text "#ffffff" --region 40,108,720,126
```

![White text crosses a dark cliff and bright sky. The top-right cell of the headline box is highlighted.](docs/photo-contrast.png)

In this sample, 50.5% of the measured pixels reach 4.5:1. The highlighted
cell reaches 0%. The lowest measured contrast in the box is 1.01:1.

### Block regressions in CI

Start with an audit of the page you want to track. The budget records the
findings you have already accepted. Commit the budget so CI can use it as a
baseline.

```sh
achander budget --init --audit audit.json > budget.json
```

In development, CI rejects unmeasured pages, inconsistent coverage counts and legacy anti-bot reports. Instance budgets reject duplicate active signals on a page. Use one row per signal with an occurrence count. An input error exits with code 1 and cannot confirm a fix.

After the next change, audit the **same** file again and compare it with the saved budget.

```sh
achander audit --file page.html > next.json
achander budget --budget budget.json --audit next.json
```

| Exit | Result |
| --- | --- |
| `0` | The measured changes are within budget. |
| `1` | The capture failed or the reports could not be compared. |
| `2` | At least one finding exceeded the budget. |

Keep browser, color scheme and session type consistent when comparing live
captures. To check changed HTML in a Git branch, use
`achander audit --changed --base origin/main`. To compare focus order in a
scripted journey, use `trace`. A script action may declare `expect_announcement`, the live
region that must announce after it (4.1.3): `trace` exits 2 when the announcement
does not reach that region and 1 when the step cannot be concluded. The verdict
matches by node identity (two equivalent selectors are the same region), a
hidden, inert or `aria-live="off"` region can never satisfy it, a region still
`aria-busy` stays inconclusive, and `document.ariaNotify()` is recorded as a
document announcement. [CI and
keyboard recipes](docs/cookbook.md)

### Audit staged HTML before commit (pre-commit)

The engine ships a [pre-commit](https://pre-commit.com) hook. Add it once and
every staged HTML file is audited before it enters Git; the hook blocks when
findings meet the severity gate (medium by default, override with
`args: [--fail-severity, high]`).

```yaml
repos:
  - repo: https://github.com/kinti/achander
    rev: v5.93.14
    hooks:
      - id: achander-audit
```

In VS Code, **a11y: Audit what changed** shows findings by file in the Problems
panel and reports whether the audit gate passed. [VS Code extension](vscode/README.md)
Expand a grouped finding to jump to other reported locations. Select the criterion number to open the W3C guide.

```sh
# Includes live-region diagnostics in after.json.
achander trace https://mysite --script journey.json --capture-dialog-state -o after.json
achander trace diff before.json after.json --gate-dialog-state
achander trace https://mysite --script publish.json   # with expect_announcement: exit 2 = missed, 1 = review
achander trace https://mysite --script save.json      # opt-in watch_transition: experimental field, notice, panel and retry review (docs/TRANSITIONS.md)
achander cluster report.json                          # one fix, how many barriers: findings grouped by component signature
achander predict before.json after.json               # introduced, solved, worsened, uncertain + which tools to run next
achander repro report.json -o kit/                    # synthetic broken+fixed pair with a discriminating test; nothing from the page travels
```

`--capture-dialog-state` records, after each step, whether a dialog is open
and whether focus is inside it. Capture both runs with the same script and
test inputs. `trace diff` exits 1 when the recorded action sequences differ
or a requested dialog check lacks evidence. Keep the same
`expect_announcement` selectors on the same steps in both scripts.
Only eligible updates with exposed content or eligible nonempty
notifications count. A pass records browser evidence and cannot confirm
what a screen reader spoke. In a valid comparison, a
measured focus or dialog regression exits 2. The JSON keeps the focus
details. Add `--lang es` for Spanish diagnostics.

The JSON includes an `announcement_storm` diagnostic when the same live
region produces at least eight eligible updates during a journey. It groups
updates by the actual region within its document.

Budgets match instances by `stable_paths` (id, `data-testid`, ARIA name)
before positional paths. In a crawl, failed URLs do not spend the page
quota; the crawl stops after failures reach twice the quota and the report
says so with `failed_pages_capped`. Paths such as `/shop` and `/shop/`
stay distinct. Redirects are deduplicated by destination. Malformed
links are recorded in `page_errors` while valid siblings are still audited.

`achander init` also installs a write-time gate in `.claude/settings.json`.
`guard` fails closed: a save the engine cannot audit (over 3 MB,
unparseable) returns `decision: "error"` and exit 1 instead of `allow`;
`A11Y_GATE=off` bypasses the hook and `--lang es` answers in Spanish.

Review a proposed fix in a separate file and check the working file against Git HEAD.

```sh
achander audit --file page.html
# Each ARIA checkbox needs its own name, even with missing or duplicate IDs.
# Inspect link_contexts for generic wording and same-name links to different URLs.
# Check empty labels, placeholder-only names and nested radio groups.
# Rendered MCP checks reuse a live fallback for the same browser preference.
# Check hidden label text, image alternatives and the first matching ID.
# Review zoom_no and zoom_max together on the last active viewport.
achander fix --file page.html --page-lang en -o proposed.html
achander fix --file products.html -o reviewed.html  # name alone no longer implies a person's full name
# --page-lang sets the DOCUMENT language when <html> lacks one (3.1.1);
# --lang stays the language of the messages. An invalid tag is a visible
# error, never a silent skip.
achander audit --file proposed.html
achander guard --file page.html
achander patches --file page.html --page-lang en -o changes.json --fixed review.html
achander patches --file page.html --verify changes.json --fixed replay.html
```

The form fixer preserves existing descriptions and follows explicit form
owners. Patch records now include the SHA-256 of the corrected HTML. Check
`verification_scope` before using the output. Legacy records verify the fix
list only. A stale source exits 2, a mismatch exits 1 and neither writes a copy.
Use a trusted record for comparison.

The audit checks label targets, radio ownership and names derived from referenced
text and images. Orphan totals include cases beyond the displayed examples.
The fixer preserves literal markup in textareas and distinguishes
`data-autocomplete` from `autocomplete`. The guard blocks new high or medium
instances even within a known finding. Two different known anchors at the
same position count as a replacement in both guard and budget.
[Examples, limits and regression tests](docs/ENGINE_PRECISION.md)

`fix` returns `error` when its final audit fails. To re-verify a report,
`a11y_disprove` checks each earlier finding on the live page. With fewer
saved paths than instances, it confirms only that a signal is still on the
same page, and it rejects only with complete proof. A re-audit with incomplete
coverage (skipped iframes, a page that never finished loading) verifies
nothing: findings stay unreviewed.

`a11y_badge` shows the date, score and screening scope. These badges come
from audits of the CLI demo before any fixes, after adding the image's alt
text, and after applying the rest of the demo fixes.

![Before fixes, 64 out of 100, automated screening](docs/badges/demo-before.en.svg) ![After adding alt text, 76 out of 100, automated screening](docs/badges/demo-partial.en.svg) ![After the demo fixes, 94 out of 100, automated screening](docs/badges/demo-after.en.svg)


</details>

### Verify a repair end to end

The chain `a11y_autofix` → `a11y_patches` → `a11y_diff_urls` → `a11y_disprove`
proves a fix instead of recounting findings: what was applied, what the sealed
patch contains, what changed around it, and which earlier findings the live
page still proves after the deploy.

- `a11y_autofix` applies only the closed list of provably safe fixes
  (unblock zoom, exact autocomplete token, missing html lang, empty title)
  and returns every judgment fix as `not_applied` with its remediation.
- `a11y_patches` seals the SHA-256 digests of the source and fixed HTML.
  `action: "verify"` replays the recorded patch set against any copy of the
  same source; a different source fails as stale.
- `a11y_diff_urls` snapshots two live URLs (staging vs production, or before
  and after a repair) and reports added, removed and renamed controls plus
  focus order changes. Incomplete walks return `ok: false` and
  `focus_inconclusive`, never a green.
- `a11y_disprove` re-audits the original live page and returns each earlier
  finding as confirmed or rejected, with the fresh score alongside
  `score_original`.

[MCP reference](docs/tools.md)

## 🙈 Test a real task blindfolded
<details>
<summary>The blindfolded task loop: tree-only perception, friction log, verdict</summary>


Scanners check what a page is made of. This checks what a person can do with
it. Your coding agent attempts a real task ("subscribe to the newsletter",
"reset the password") perceiving only the accessibility tree, which is what a
screen reader exposes, and acting only by accessible name and keyboard. Every
point of friction it meets is logged against a WCAG criterion.

![The Acme Weekly signup form beside its Chromium accessibility tree, with the arrow button highlighted in both.](docs/blindfold-snapshot.png)

Chromium exposes the signup button as `button "→"`. The accessible name is
just the arrow, so the button's purpose is unclear to the agent. The demo
page is authored to fail.
[Watch the signup attempt and its recorded blocked verdict (animated GIF)](docs/blindfold.gif)

`a11y_sr_transcript` presents that same page's accessibility tree in reading
order. In the demo, the heading and description lead to the email field
`Your email` and the button `→`.

![The reading order from a11y_sr_transcript ends with textbox Your email and button arrow.](docs/sr-transcript.png)

Ask your agent to run the `blindfold-task` prompt with a URL and the task.
When it finishes, it closes with `a11y_journey_verdict`, which turns the
friction log into a deterministic verdict: `pass`, `partial`, `fail` or
`blocked`, a score, and each finding with its criterion and remediation. To
price a log by hand, run `python3 -m a11y_toolkit.a11yjourney friction.json`.
The verdict is a report like the audits, ready for whoever reviews the sample.

A pass means one task was completable non-visually by an AI agent on one
page. That is usability evidence. It is not a conformance claim and it does
not replace testing with a human screen-reader user. The
[worked example](docs/journey-example.md) shows the whole loop, on a failing
fixture and on two live sites.

</details>

## 📊 Coverage and validation

Image contrast now supports translucent text. [Review the measurement limits and regression tests](docs/FIVE-FRONTS.md).

Run [existing-tab checks](docs/BROWSER-SMOKE.md) with `make browser-smoke` on a restricted host.

Static checks now flag trailing column headers with no data cells in simple HTML tables and ARIA grids.

Rendered audits flag visible form fields a complete Tab walk never reaches (`field_taborder_excluded`, medium, 2.1.1; roving widgets, file inputs and AT-hidden decorations exempt) and ask a non-scoring review question when short text sits unassociated right after a form field.

**50 of 55 A/AA criteria carry at least one automated signal (91%)** in
the supported WCAG 2.2 check modes. A signal covers a specific condition
within a criterion. Any signal counts, even a partial one: a criterion
appears in this count as soon as one of its conditions is checked, which
says nothing about the others. The sample, the selected checks and the
manual review determine what a reviewer can conclude about conformance;
the [applicability scope](#the-tools-34) records those distinctions
criterion by criterion. [Manual review checklist](skills/a11y-toolkit/references/wcag22-manual-checklist.md) · [Standards and mappings](docs/standards-coverage.md)

| Evidence | What it measures |
| --- | --- |
| [Automatic ACT implementation report](docs/act-report-summary.md) | 34 of 37 approved rules and 11 of 42 proposed rules complete by the W3C consistency algorithm. The development build detected 238 of 253 expected failures and matched 746 of 781 outcomes exactly at `1255390`. All 35 unresolved outcomes need content review. Scroll-region keyboard access uses WebKit. The other rendered rules use Chromium. |
| [Comparison with axe-core](docs/PRECISION.md#12-detection-against-the-axe-core-rule-fixtures-11-december-2026) | Re-measured with the corrected exact-element scorer over the 93 published rule suites (axe-core 4.14.1, engine 5.74.0): 463 of 731 expected failures reported on the same element (63.3%), 405 of 731 (55.4%) under the rule's own WCAG criterion; 209 of 1378 conforming nodes flagged for review (scope differences, not proven false positives). Limitations: 19 suite errors, 38 unresolved frame selectors. Raw JSON: bench/results/axe-fixtures-remedida-2026-12-18.json. |
| [Assisted ACT review](docs/act-oracle-review.md) · [15 assisted cases](docs/act-oracle-review.md#the-15-failures-requiring-content-review) | 37 approved and 12 proposed rules complete with 35 verified records. Of 253 failures, 238 were automatic and 15 assisted. Exact agreement was 781/781. The review was not blind. [430 examples outside the automatic mapping](docs/ACT-COVERAGE.md). |
| [WPT role mapping](docs/PRECISION.md#11-computed-roles-from-html-aam-and-core-aam) | The engine matched 219 of 219 HTML-AAM role subtests in WebKit, 212 in Chromium, and all 8 Core-AAM role subtests in both. The rendered audit includes a `computed_roles` sample. |
| [ARIA spec sync](corpus/aria/README.md) | The engine's ARIA tables are pinned against the official `roleInfo.js` and `html-aria` at exact commits; a weekly workflow fails when the W3C sources move. Measured divergences are documented exceptions (2 draft-1.3 roles accepted, 3 deliberately stricter required attributes). |
| [Precision gate](.github/workflows/precision.yml) | The official W3C ACT cases run on every change to main and weekly. The gate requires exactly one automatic result for each of the 781 rule-case pairs. It rejects false positives on 779 pairs (two documented exceptions depend on layout) and enforces 237 confirmed detections from `tests/act_failures_locked.json`, including the 2 WebKit scroll-region ones. Browser regressions exercise the focus rule separately. The job also detects changes to the pinned W3C corpus. |
| [Frozen corpus](corpus/README.md) | The engine detected all 18 injected faults and flagged none of the three controls. These cases come from the engine's own mutation bank. Other engines can submit results to the same scorer. |
| [Seven local engine profiles](docs/PRECISION.md#23-criterion-panel-and-visibility-regressions) | 209 known examples with per-rule evidence. The browser pass alone flagged the target criterion on 44 of 105 expected failures and 1 of 104 controls. |
| [Live axe-core benchmark](bench/README.md) | Four public pages compared across static, rendered and axe passes. Differences identify cases for manual review. Raw results and the validation procedure are public. |
| [External seeded fixture](bench/README.md) | accessibility.build's public benchmark page, 30 seeded defects (their run of 2026-10-14): with the study's own rubric the engine flags all 30 elements and finds 29 of 30, including the 5 defects none of their four tools found; their best tool found 19. The duplicate-id defect stays a low-severity note because WCAG 2.2 removed 4.1.1. Their files are sha256-pinned, never vendored, and a CI gate reruns the regression. |

The score is 100 minus 12, 6 or 2 points for each high, medium or low finding.
Each finding groups every instance of one signal on a page: 100 unlabeled
images are one finding with `count: 100`, so the score measures signal types,
not element counts. Heuristic findings that ask for review, such as a vague
heading, weigh like any other finding of their severity.
`control_coverage` reports `examined`, `affected` and `pending` controls.
Unnamed controls inside a container that starts hidden (`dialog`, closed
`details`, closed `popover`, `noscript`) do not lower the score yet; they
appear in `potential_findings` with their `initial_state` so the barrier is
planned before that state opens.
It reflects what the automated checks saw; it is not a share of WCAG. Python
callers can turn it into a level with `compute_verdict(findings, score)`: one
of `serious_findings`, `clean`, `high_score` or `needs_improvement`, where
`clean` only means no automated findings. What requires judging the content
comes out as a question; `a11y_oracle` records the answer with its evidence.

<details>
<summary>Reproduce the ACT and Web Platform Tests checks</summary>

<details>
<summary>Advanced: reviewing ACT questions and checking role mappings (WPT)</summary>

### Review ACT questions

```sh
achander audit --url https://example.com > audit.json
# count includes matches beyond sampled paths. Inspect the flagged review items.
python3 -c 'import json; print([(f["signal"], f.get("count")) for f in json.load(open("audit.json"))["findings"] if f.get("requires_review")])'
# Check coverage_truncated before using an absence as evidence. See docs/ENGINE_PRECISION.md.
# Optional local evidence. Inspect question IDs before assigning a trusted image.
python3 -m a11y_toolkit.a11ysemantic page.html --rule c4a8a4
python3 -m a11y_toolkit.a11ysemantic page.html --rule 0va7u6 --image "$QID=figure.png" --ocr-lang eng --compare-ocr
# See docs/SEMANTIC.md. OCR requires local Tesseract and never determines compliance.
# Review heading_descriptive questions (b49b2e) against the next meaningful content.
# Check heading_questions_truncated when more than 50 headings need review.
# Omit --answers for automatic results. The summary separates detections by source.
python3 scripts/act_report.py --repo /path/to/wcag-act-rules --lang en --development --scroll-browser webkit \
  --answers docs/act-oracle-review-records.json --out-dir /tmp/act-assisted

# Review the other 430 examples separately. Add --capture for local Chromium evidence.
python3 scripts/act_review.py --repo /tmp/act-rules --out-dir /tmp/act-review \
  --reviews docs/act-supplement-reviews.json
# Assess one review or a JSON array of reviews with matching snapshot and target IDs
python3 scripts/act_review.py --repo /tmp/act-rules --out-dir /tmp/act-review --evidence page.json
```

The [supplementary review](docs/ACT-SUPPLEMENT.md) covers 38 proposals. The first reading matched 418/430 cases. After consulting the reference, 429/430 matched. One keyboard case remains disputed. These reviews do not change the automatic counts.

Pass the static report to the MCP tool `a11y_oracle` with `answers` containing
`question_id`, `answer` (`yes` or `no`) and an `observation` of the content.
Image questions cover images with `src`, image buttons, inline CSS background
URLs, SVG `image` references and HTML `object` resources identified as images.
They stay outside the score. Visual inspection remains the reviewer's job.
Use the original static report. Every question needs a unique, nonblank
`question_id`. Each sealed record describes its scope in `binding`. It covers
the supplied `source_sha256` digest of the decoded HTML text and the questions.
Verification checks integrity and reproducibility. It cannot authenticate the
original response or remote images.

`scripts/act_report.py --answers` imports sealed answers for the same URL,
source hash and questions. Unanswered or omitted image questions keep a
case at `cantTell` unless a reviewed image already fails. Failed captures
are `untested` and the generator exits 1. [MCP reference](docs/tools.md#a11y_oracle)

### Check role mappings against Web Platform Tests

```sh
achander dom https://example.com > rendered.json
python3 scripts/wpt_aam.py --repo /path/to/wpt --toolkit-browser webkit --output /tmp/wpt-aam.json
```

The audit's `computed_roles` field samples up to 200 elements with specific
roles. The test runner uses a local WPT checkout and Playwright's Chromium
and WebKit. [Pinned fixtures and results](docs/PRECISION.md#11-computed-roles-from-html-aam-and-core-aam)

For browser-based transcripts, the browser's accessibility tree is the
source. Use a real screen reader for spoken-output verification. [Screen-reader cross-check](docs/sr-crosscheck.md)


</details>


</details>

## 🧰 MCP tools and prompts

The project ships 34 MCP tools, 4 prompts and a skill for repeatable
audits and review. The CLI also includes regression and corpus commands.
[Agent skill](skills/a11y-toolkit/SKILL.md) · [Agent documentation index](llms.txt)

<details>
<summary>Browse the 38-tool catalog</summary>

<!-- TOOLS:BEGIN -->
## The tools (34)

Full reference: descriptions, arguments, return shapes and behavior in [docs/tools.md](docs/tools.md). All tools accept `lang` (`en|es|pt-BR`) unless noted; a few auxiliary texts fall back to English when untranslated; output is JSON unless noted. Generated from `server.TOOLS` by `scripts/gen_readme.py`.

| Tool | Category | What it does |
|---|---|---|
| [`a11y_audit_url`](docs/tools.md#a11y_audit_url) | Audit | Express WCAG audit |
| [`a11y_audit_dom`](docs/tools.md#a11y_audit_dom) | Audit | Rendered WCAG audit |
| [`a11y_audit_pdf`](docs/tools.md#a11y_audit_pdf) | Audit | PDF accessibility screening |
| [`a11y_docx_screen`](docs/tools.md#a11y_docx_screen) | Audit | DOCX accessibility screening |
| [`a11y_locate`](docs/tools.md#a11y_locate) | Locate | Locate element by accessible name |
| [`a11y_journey_verdict`](docs/tools.md#a11y_journey_verdict) | Blindfold testing | Blindfold journey verdict |
| [`a11y_autofix`](docs/tools.md#a11y_autofix) | Fix & contrast | Deterministic safe auto-fixes |
| [`a11y_patches`](docs/tools.md#a11y_patches) | Fix & contrast | Sealed patch-set (sha-keyed) |
| [`a11y_contrast_pair`](docs/tools.md#a11y_contrast_pair) | Fix & contrast | Contrast ratio + verdicts |
| [`a11y_contrast_image`](docs/tools.md#a11y_contrast_image) | Fix & contrast | Text-over-image contrast |
| [`a11y_contrast_dom`](docs/tools.md#a11y_contrast_dom) | Fix & contrast | Live-element contrast sampling |
| [`a11y_suggest_color`](docs/tools.md#a11y_suggest_color) | Fix & contrast | Passing color (two-ray search) |
| [`a11y_badge`](docs/tools.md#a11y_badge) | Document | Honest SVG badge |
| [`a11y_snapshot`](docs/tools.md#a11y_snapshot) | Watch (regressions) | A11y snapshot + tab order |
| [`a11y_diff`](docs/tools.md#a11y_diff) | Watch (regressions) | Snapshot regression diff |
| [`a11y_diff_urls`](docs/tools.md#a11y_diff_urls) | Watch (regressions) | Staging vs production diff |
| [`a11y_aria_live_snippet`](docs/tools.md#a11y_aria_live_snippet) | Watch (regressions) | aria-live monitor snippet |
| [`a11y_criterion`](docs/tools.md#a11y_criterion) | Knowledge & context | WCAG criterion explained |
| [`a11y_html_validate`](docs/tools.md#a11y_html_validate) | Knowledge & context | W3C Nu validation |
| [`a11y_keyboard`](docs/tools.md#a11y_keyboard) | Interactions | Keyboard-trap + skip-link landing detector |
| [`a11y_forms`](docs/tools.md#a11y_forms) | Interactions | Form error testing |
| [`a11y_hover`](docs/tools.md#a11y_hover) | Interactions | Hover dismissibility (1.4.13) |
| [`a11y_reflow`](docs/tools.md#a11y_reflow) | Interactions | Layout perturbation probes (reflow / text-spacing) |
| [`a11y_scroll`](docs/tools.md#a11y_scroll) | Interactions | Infinite-scroll audit (passive by default; interactive=true clicks the exact control you name) |
| [`a11y_sr_transcript`](docs/tools.md#a11y_sr_transcript) | Interactions | Screen reader transcript |
| [`a11y_reduced_motion`](docs/tools.md#a11y_reduced_motion) | Interactions | prefers-reduced-motion honored? |
| [`a11y_forced_colors`](docs/tools.md#a11y_forced_colors) | Interactions | forced-colors survival + shadow-only focus |
| [`a11y_vtt_check`](docs/tools.md#a11y_vtt_check) | Interactions | WebVTT caption quality |
| [`a11y_disprove`](docs/tools.md#a11y_disprove) | Coverage & evidence | Disprover: re-verify findings |
| [`a11y_ledger`](docs/tools.md#a11y_ledger) | Coverage & evidence | Coverage ledger (persistent) |
| [`a11y_wcag3_preview`](docs/tools.md#a11y_wcag3_preview) | Coverage & evidence | WCAG 3 draft preview (no score) |
| [`a11y_scope`](docs/tools.md#a11y_scope) | Coverage & evidence | Applicability scope (semi-automatic) |
| [`a11y_oracle`](docs/tools.md#a11y_oracle) | Coverage & evidence | Oracle record (engine asks, someone answers) |
| [`a11y_route`](docs/tools.md#a11y_route) | Routing | Tool router (goal or page to steps) |
<!-- TOOLS:END -->

</details>

### The 4 prompts

| Prompt | Use it to… |
| --- | --- |
| `audit-page` | Audit a page and plan keyboard, screen-reader and zoom checks. |
| `fix-contrast` | Find and apply a passing text color for the measured background. |
| `pre-deploy-check` | Audit a URL and compare it with a saved accessibility snapshot. |
| `blindfold-task` | Attempt a task using accessible names and keyboard actions, then record the friction. |



## 🖥️ Prefer a browser extension?

The free Lince extension runs the same audit engine in Chrome and Firefox:

[![Install Lince from the Chrome Web Store](https://img.shields.io/badge/Lince-Chrome_Web_Store-4285F4?logo=googlechrome&logoColor=white)](https://chromewebstore.google.com/detail/lince-%C2%B7-accessibility-aud/jeondfjhnmbjhpknofdioibhbhpophno) · [![Install Lince from Firefox Add-ons](https://img.shields.io/badge/Lince-Firefox_Add--ons-FF7139?logo=firefoxbrowser&logoColor=white)](https://addons.mozilla.org/firefox/addon/lince-accessibility-audit/)

## 🛡️ Trust, security and distribution

[![MCP](https://img.shields.io/badge/Model%20Context%20Protocol-server-purple)](https://modelcontextprotocol.io)
[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-pink)](https://github.com/sponsors/kinti)
[![Socket score](https://socket.dev/api/badge/pypi/package/a11y-toolkit)](https://socket.dev/pypi/package/a11y-toolkit/overview)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/kinti/achander/badge)](https://scorecard.dev/viewer/?uri=github.com/kinti/achander)
[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/16107/badge)](https://www.bestpractices.dev/en/projects/16107)
[![Releases](https://img.shields.io/badge/releases-OIDC%20provenance%20signed-blue)](.github/workflows/publish.yml)
[![Python Versions](https://img.shields.io/pypi/pyversions/a11y-toolkit)](https://pypi.org/project/a11y-toolkit/)
[![GitHub Release](https://img.shields.io/github/v/release/kinti/achander)](https://github.com/kinti/achander/releases)

<p align="center">
  <a href="https://madebyhuman.iamjarl.com"><img src="https://madebyhuman.iamjarl.com/badges/loop-white.svg" alt="Human in the Loop" height="34"></a>
</p>

npm releases use GitHub OIDC provenance. The official MCP registry entry
publishes once PyPI and npm serve the version, and a dedicated workflow
smoke-tests the built wheel outside the repository checkout before each
release.


## 🔒 Data and security

The engine runs as your local user. Local file arguments can read or write
files that user can access. URL and browser checks contact the pages you
specify. The optional Nu HTML validation tool sends the selected URL or
HTML to its configured validator. Keep authenticated browser session
files local. [Security policy and private reporting](SECURITY.md)

## 🤝 Contribute

Maintainers can preview the entire working tree, including new files, before
publishing the engine. Replace the example version with the intended release.
Only the second command runs release tests and pushes main and the tag.
Package publication runs separately in GitHub Actions. This does not deploy the website.

```sh
python3 scripts/deploy.py 5.69.0
python3 scripts/deploy.py 5.69.0 --publish
```

Run `make test` from the repository root. Install Playwright and Chromium
to exercise the browser suites. The tool inventory and agent index derive
from the MCP definitions, and CI checks that they stay in sync.
[Architecture](docs/ARCHITECTURE.md) · [Changelog](CHANGELOG.md)

Fix a bug, improve a recipe or add a locale. Locale packs can be validated
with `python3 tests/test_locales.py`. [Translation guide](docs/i18n.md) ·
[Good first issues](https://github.com/kinti/achander/issues?q=is%3Aissue+is%3Aopen+label%3A%22good%20first%20issue%22) ·
[Discussions](https://github.com/kinti/achander/discussions)

## About

Built in Galicia, Spain. [achander.com](https://achander.com) uses this engine for hosted monitoring.

I have been auditing websites for accessibility since 2003. I built this
engine so the person fixing an issue can find it and the person reviewing
the fix can check the evidence. If a result surprises you, share the smallest
page that reproduces it. [Jesús Quintana Fernández](https://jquin.net/) ·
[Report an issue](https://github.com/kinti/achander/issues/new/choose)

The code is MIT-licensed. Modified distributions use their own name and
branding. [License](LICENSE)
