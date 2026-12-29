# Achander

<img src="brand/achander-logo-principal.svg" alt="" width="260">

[English](README.md) · [Español](README.es.md) · [Galego](README.gl.md)

**Find accessibility barriers in HTML, see where they occur and verify the fix locally.**

Achander is an open-source WCAG 2.2 testing engine for the terminal, coding agents and CI. Start with a file or use a browser to test a complete keyboard journey.

Python 3.9+ · MIT · No core dependencies · No telemetry

[![CI](https://github.com/kinti/achander/actions/workflows/ci.yml/badge.svg)](https://github.com/kinti/achander/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/a11y-toolkit)](https://pypi.org/project/a11y-toolkit/)
[![npm](https://img.shields.io/npm/v/%40kinti%2Fa11y-toolkit)](https://www.npmjs.com/package/@kinti/a11y-toolkit)

[Guide](docs/GUIDE.md) · [MCP setup](docs/clients.md) · [Validation](docs/VALIDATION.md) · [Changelog](CHANGELOG.md)

## Try it with uv

```sh
uvx --from a11y-toolkit achander pair "#999999" "#ffffff"
uvx --from a11y-toolkit achander pair "#767676" "#ffffff"
```

On white, the first grey gives **2.85:1**. The second gives **4.54:1**, just above the WCAG AA minimum of 4.5:1 for normal text. This checks only the two colours supplied.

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
## Test in a browser

```sh
python -m pip install playwright pillow
python -m playwright install chromium
achander dom https://example.com
achander kbd https://example.com
```

Use `dom` for the rendered page and `kbd` for keyboard navigation. To investigate lost focus after a dialog closes, record a [multi-step trace](docs/TRANSITIONS.md). Test actions that can submit data on staging.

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

## pre-commit

`.pre-commit-config.yaml`

```yaml
repos:
  - repo: https://github.com/kinti/achander
    rev: v5.93.16
    hooks:
      - id: achander-audit
```

## What the numbers mean

50 of 55 A/AA criteria carry at least one automated signal (91%). This measures breadth. It cannot certify conformance.

The [ACT report](docs/act-report-summary.md) for **5.81.2** recorded 34 complete and 3 partial implementations of approved rules. Across 49 mapped rules, 746 of 781 cases matched exactly, 35 required review and 238 of 253 expected failures were detected.

[Corpus and exclusions](docs/ACT-COVERAGE.md) · [Separate assisted review](docs/act-oracle-review.md)

## Privacy and community

File audits run locally. URL checks contact the target site. External validators and connected agents may receive page content. Check their settings before using private data.

Lince · [Chrome](https://chromewebstore.google.com/detail/lince-%C2%B7-accessibility-aud/jeondfjhnmbjhpknofdioibhbhpophno) · [Firefox](https://addons.mozilla.org/firefox/addon/lince-accessibility-audit/) · [Achander](https://achander.com/)

[Contribute](.github/CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT](LICENSE)

Galicia · [Jesús Quintana Fernández](https://jquin.net/)