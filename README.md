# Achander

<div align="center">

<img src="brand/achander-logo-principal.svg" alt="" width="360">

[English](README.md) · [Español](README.es.md) · [Galego](README.gl.md)

**Web accessibility testing for developers, coding agents and CI**

Achander is an open-source WCAG 2.2 engine and MCP server. Find the element behind a barrier, reproduce the problem in a browser and catch it if it comes back.
Python 3.9+ · MIT · No core dependencies · No telemetry

[![CI](https://github.com/kinti/achander/actions/workflows/ci.yml/badge.svg)](https://github.com/kinti/achander/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/a11y-toolkit)](https://pypi.org/project/a11y-toolkit/)
[![npm](https://img.shields.io/npm/v/%40kinti%2Fa11y-toolkit)](https://www.npmjs.com/package/@kinti/a11y-toolkit)
[![Downloads](https://img.shields.io/pypi/dm/a11y-toolkit)](https://pypistats.org/packages/a11y-toolkit)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![ACT automatic: 34 of 37 approved rules complete](https://img.shields.io/badge/ACT%20automatic-34%2F37%20approved%20rules%20complete-brightgreen)](https://github.com/kinti/achander/blob/main/docs/act-report-summary.md)
[![Dependencies](https://img.shields.io/badge/core%20dependencies-zero-blue)](pyproject.toml)

</div>

[Guide](docs/GUIDE.md) · [MCP setup](docs/clients.md) · [Validation](docs/VALIDATION.md) · [Changelog](CHANGELOG.md)

## What can a user actually do?

A checkout button can have a perfectly good name and still be unreachable by keyboard. A dialog can open correctly and lose focus when it closes. **Achander lets you test both the code and the journey.**

| Start with | What you can find out |
| --- | --- |
| **Website or HTML** | Locate an unlabelled field in the source and check the suggested fix. |
| **Browser and keyboard** | Inspect focus order, keyboard traps and [changes between steps](docs/TRANSITIONS.md). |
| **Documents and captions** | Screen PDFs, Word documents and WebVTT captions. |
| **[MCP](#mcp)** | Give your coding agent 34 tools and 4 prompts to investigate and recheck findings. |
| **CI and [pre-commit](#pre-commit)** | Compare reports and block changes that exceed your accessibility budget. |

**WCAG 2.2** · Automated signals for **50 of 55** A/AA criteria. The [5.81.2 ACT report](docs/act-report-summary.md) recorded **34 complete and 3 partial** implementations of approved rules. Conformance still requires human evaluation. A public companion dataset, [achander-corpus-dataset](https://github.com/kinti/achander-corpus-dataset) (MIT), pins 101 accessible-name cases measured against the native engines of Chromium, Firefox, WebKit and Cloudflare's Kitesurf — never hand-written.

## MCP

34 MCP tools, 4 prompts and a skill for coding agents. Add this to a [compatible client](docs/clients.md) with uv installed.

```json
{
  "mcpServers": {
    "achander": {
      "command": "uvx",
      "args": ["--from", "a11y-toolkit", "a11y-toolkit-mcp"]
    }
  }
}
```

> Audit cart.html. Show me the element behind each finding, suggest the smallest fix and rerun the same check after I approve it.

<details>
<summary>All 34 tools and 4 prompts</summary>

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

### The 4 prompts

| Prompt | Use it to… |
| --- | --- |
| `audit-page` | Audit a page and plan keyboard, screen-reader and zoom checks. |
| `fix-contrast` | Find and apply a passing text color for the measured background. |
| `pre-deploy-check` | Audit a URL and compare it with a saved accessibility snapshot. |
| `blindfold-task` | Attempt a task using accessible names and keyboard actions, then record the friction. |

</details>

> mcp-name: io.github.kinti/a11y-toolkit

## Audit a page with one command

With [uv](https://docs.astral.sh/uv/) installed, replace the example URL with your own. The first run downloads Achander.

```sh
uvx --from a11y-toolkit achander audit --url https://example.com
```

Autocomplete validation accepts the full HTML autofill field list, including every telephone piece (`tel-local-prefix`, `tel-local-suffix`) and honorific or organization titles. Rendered findings point at exactly one node: a short selector is kept only when it resolves to that element alone, otherwise the full `:nth-child` chain is emitted and verified. `requires_review` marks every observation that needs human eyes (media, SVG purpose, same-name link groups, scroll regions) in static and rendered reports alike. A select optgroup carries its `label` attribute as the group's accessible name, matching the Chromium and Ladybird native trees. A sealed differential corpus built from Ladybird's parser fixtures (BSD-2) ships in `tests/fixtures/ladybird`, replayed with `scripts/ladybird_diff.py`. Every finding also carries an explicit `outcome`: `fail` for an observed violation, `cantTell` with a `missing_facts` phrase naming the fact a human still has to check (does the video have an audio track, does the browser itself size the control below 24 px). Native controls keep the size the browser gives them: a default-size button never fails the 24 px minimum, and when the user agent paints it smaller the report only adds a low `target_size_ua_review` note. The EARL export follows that outcome instead of the severity. In `a11y_diff`, the accessibility-tree comparison is semantic: nodes distilled from the aria_snapshot are paired and changes are classified as added, removed, renamed or state changes, so a sibling shift no longer fabricates noise and  a changed visible text surfaces as a rename. The screen-reader transcript (`a11y_sr_transcript`) also speaks in structured steps (Text, Element, Start and End with depth, plus the structural-navigation lists of headings, landmarks, links, fields and tables), and `transcript_diff` tells whether a DOM change altered what is heard. Flutter web pages serving `flt-*` markers without an `flt-semantics` node get a review finding naming the missing fact (the tree exists only after the invisible Enable accessibility activation), and declarations inside a `forced-colors` query that keep own colors instead of system colors are flagged for review, with a score-free advisory for value-written queries and blend-dependent effects.

In static HTML reports, role_authoring_review lists abstract roles mixed with a concrete role. Remove the abstract tokens and keep the concrete fallback order. The count covers elements, with up to five examples. This advisory does not affect scores or ACT results.

This checks the HTML returned by the server. For JavaScript interfaces, use the [browser checks](#browser). For a reproducible local example, [fix a button and test for regressions](#cart).
<details>
<summary>Watch it work: audit, fix and regression guard (GIFs)</summary>

![Achander identifies a missing image alternative and an unlabeled field, suggests a darker text color and audits the corrected page.](docs/demo.gif)


![Two new findings block a save. After both fixes, the file can be saved.](docs/gate-demo.gif)


</details>

<a id="cart"></a>

<a id="browser"></a>

## Test in a browser

```sh
python -m pip install playwright pillow
python -m playwright install chromium
achander dom https://example.com
achander kbd https://example.com
```

Rendered audits also check div, span and SVG graphics with an effective role of img for an accessible name.

Use `dom` for the rendered page and `kbd` for keyboard navigation. To investigate lost focus after a dialog closes, record a [multi-step trace](docs/TRANSITIONS.md). Test actions that can submit data on staging.

<details>
<summary>More examples from real reports</summary>

![The demo email field is outlined and tagged m1. The marks.json panel shows two findings with the same tag.](docs/annotated-page.png)

![White text crosses a dark cliff and bright sky. The top-right cell of the headline box is highlighted.](docs/photo-contrast.png)

![Before fixes, 64 out of 100, automated screening](docs/badges/demo-before.en.svg) ![After adding alt text, 76 out of 100, automated screening](docs/badges/demo-partial.en.svg) ![After the demo fixes, 94 out of 100, automated screening](docs/badges/demo-after.en.svg)

![The Acme Weekly signup form beside its Chromium accessibility tree, with the arrow button highlighted in both.](docs/blindfold-snapshot.png)

[Watch the signup attempt and its recorded blocked verdict (animated GIF)](docs/blindfold.gif)

![The reading order from a11y_sr_transcript ends with textbox Your email and button arrow.](docs/sr-transcript.png)

</details>

## Check text contrast locally

```sh
uvx --from a11y-toolkit achander pair "#999999" "#ffffff"
uvx --from a11y-toolkit achander pair "#767676" "#ffffff"
```

On white, the first grey gives **2.85:1**. The second gives **4.54:1**, just above the WCAG AA minimum of 4.5:1 for normal text. This checks only the two colours supplied.

<img src="docs/contrast-example.svg" width="600" alt="">

## Can you tell what this button does?

Save this as `cart.html`. The × is visible, but hidden from assistive technology. The button has no accessible name.

```html
<!doctype html>
<html lang="en">
<title>Cart</title>
<main>
  <h1>Cart</h1>
  <button><span aria-hidden="true">×</span></button>
</main>
</html>
```

Run these commands in a Python virtual environment. In the source of `annotated.html`, find `data-a11y-id="m1"` on the button. In `marks.json`, the same ID points to `ctrl_name` (WCAG 4.1.2).

```sh
python -m pip install a11y-toolkit
achander audit --file cart.html > report.json
achander annotate cart.html --report report.json -o annotated.html --marks marks.json
```

If the action removes the item, name it in the language of the page. Replace the button in the original file.

```html
<button aria-label="Remove item"><span aria-hidden="true">×</span></button>
```

Run the audit again. Check that `ctrl_name` has cleared before saving the new baseline. A human still needs to confirm that the label describes the actual action.

```sh
achander audit --file cart.html > fixed.json
achander budget --init --audit fixed.json > budget.json
```

On later changes, compare against that budget. Exit codes are 0 within budget, 1 incomplete and 2 over budget.

```sh
achander audit --file cart.html > next.json
achander budget --budget budget.json --audit next.json
```

**Try a regression.** Replace `next.json` with `report.json` in the last command. The original issue returns as a blocking change and the command exits with 2.

Wonder why a control got a name you did not expect? The inspector rebuilds the decision chain: which branch won, which visible text was ignored, what would name it without the wrong branch.

```sh
achander why --file cart.html --query "Remove item"
achander why --file cart.html --id cart-btn
```
## pre-commit

`.pre-commit-config.yaml`

```yaml
repos:
  - repo: https://github.com/kinti/achander
    rev: v5.93.28
    hooks:
      - id: achander-audit
```

## What the numbers mean

50 of 55 A/AA criteria carry at least one automated signal (91%). This measures breadth. It cannot certify conformance.

The [ACT report](docs/act-report-summary.md) for **5.81.2** recorded 34 complete and 3 partial implementations of approved rules. Across 49 mapped rules, 746 of 781 cases matched exactly, 35 required review and 238 of 253 expected failures were detected.

[Corpus and exclusions](docs/ACT-COVERAGE.md) · [Separate assisted review](docs/act-oracle-review.md)

## Privacy and community

File audits run locally. URL checks contact the target site. External validators and connected agents may receive page content. Check their settings before using private data.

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

[Achander](https://achander.com/)

[Contribute](.github/CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT](LICENSE)

Galicia · [Jesús Quintana Fernández](https://jquin.net/)
