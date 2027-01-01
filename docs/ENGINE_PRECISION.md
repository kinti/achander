# Static engine precision contracts

Use this page when changing Achander's static HTML engine, its fixer or either
regression check. Cases F01–F11 originated in the review of `51d33fa`. F17–F22 extend the
contracts after `8fb0aa7`. They are documentation keys. The public API continues to emit
signal names such as `field_label`.

## Start here

Run from the repository root with Python 3.9 or later.

```sh
python3 tests/test_engine_precision.py -v
python3 tests/test_gate.py
python3 tests/test_revision_externa.py
python3 tests/test_naming.py
python3 tests/test_contract.py
python3 tests/test_solido.py
python3 scripts/gen_readme.py --check
python3 scripts/gen_llms.py --check
make test
```

[Executable examples](../tests/test_engine_precision.py) use a complete
document with language, title, main landmark and heading. Copy its `page()`
wrapper when isolating a change. Assert signals, instance counts, source
preservation and decisions. A score alone cannot identify a regression.
Run a single contract with `python3 tests/test_engine_precision.py EnginePrecision.test_f03_hidden_reference`.

## Cases and expected behavior

| ID | Input or change | Previous observation | Required result |
| --- | --- | --- | --- |
| F01 | A textarea contains a literal viewport meta tag disabling zoom | Fix removed user data | Preserve the value exactly. A real meta outside is still eligible. An error paragraph belongs after the closing textarea. |
| F02 | `<label>Name<input><input></label>` | Both controls treated as named | One `field_label`. A hidden-type input before a text input does not consume the label. |
| F03 | A button references a visible span whose only text is in a hidden child | Missing `ctrl_name` | Report `ctrl_name`. A directly referenced hidden span with text still supplies a name. |
| F04 | A button references a span containing an image with alt text | Spurious `ctrl_name` | Use the image alternative. Hide the image inside a visible span and the finding returns. |
| F05 | A label targets a div or hidden-type input | ID existence accepted | Report `label_orphan`. A later duplicate ID cannot take over the association. An output is a valid target. |
| F06 | A label with an empty or valueless for wraps a text field | Treated as implicit | Report `label_orphan` and `field_label` if no other name exists. |
| F07 | Two equal radio names in different forms | Spurious `fieldset_missing` | Separate owners. An external radio with form pointing to the same owner participates even if the form comes later. |
| F08 | 60 labels reference absent IDs | Count stopped at 40 | Report 60. The retained examples are bounded independently. Check 39, 40 and 41 as well. |
| F09 | A second image without alt is added next to an accepted one | Guard allowed the save | Guard blocks. A default budget reports one new blocking instance. Moving an unchanged anchored image alone stays allowed. |
| F10 | Replace image ID logo with map at one unchanged path | No change reported | One new and one resolved `img_no_alt`. Legacy paths without an anchor still match. |
| F11 | Email input has data-autocomplete only | No token added | Add one real autocomplete attribute. Preserve existing tokens. Do not infer email from the name of a checkbox or hidden field. |
| F12 | Two ARIA checkboxes, one named, with absent or duplicate IDs | Both inherited the same text | One `field_label` in either order. Match direct text by parser element identity. Textbox values still do not supply names. |
| F13 | Empty label or broken ARIA reference with a placeholder | Presence suppressed review | Report `placeholder_only` only for supported controls without another name. A checkbox still needs a label. |
| F14 | Unnamed inner group closes before radios | Outer group lost | Only remove the frame that registered a named group. A void tag cannot open one. |
| F15 | Two links share visible wording or a 60-character prefix | Distinct names merged | Compare full normalized names after parsing. Prefer resolved ARIA references, then aria-label, content and title. |
| F16 | Seven identical links followed by one different target | Only one path available | Retain the first link and first different destination for review, keeping one regression path per conflicting name. |
| F17 | A label contains hidden text or an image alternative | Hidden text could supply a name while a visible alternative was lost | Exclude hidden content. Accept a visible image alternative in explicit and implicit labels. |
| F18 | Two elements share the ID referenced by a button | Text could leak from later duplicates | Use the first ID in document order, including for image and SVG alternatives. Keep the duplicate warning. |
| F19 | A meta has data-name or data-content, or content comes first | The fixer could delete unrelated metadata or miss the actual restriction | Use parsed attributes and exact quoted content spans. Ignore inert template metadata. |
| F20 | Malformed scale, ambiguous value or multiple viewport metas | Numeric conversion could throw or a fix could leave zoom blocked | Re-audit the proposed viewport edit. Leave the source untouched by this edit if a zoom signal remains. |
| F21 | Nested language declarations, including malformed closing order | Every text node walked the entire ancestry | Track language owners by frame identity. Restore the outer owner when closing frames. |
| F22 | Input contains both zoom restrictions | The rendered path emitted only one finding | Both paths use the last active viewport and the same restriction checks. Test the Python interpretation separately from browser extraction. |
| F23 | A form has no active validation constraints | The fixer changed the form without recording a fix | Leave the form unchanged. Ignore data attributes, option text, disabled fields, hidden inputs and template contents. |
| F24 | Existing descriptions use single quotes, uppercase or bare IDs | Duplicate aria-describedby could hide the error message | Emit a single attribute with the old references followed by the new message ID. Preserve unrelated attributes. |
| F25 | A field explicitly belongs to a different form or points forward | The error message followed containment | Resolve the explicit owner first. Skip missing or duplicate explicit targets and forms with novalidate. Count only forms receiving fields. |
| F26 | Two titles produce identical fix descriptions but different HTML | Replay could claim success | Require the corrected HTML digest, fix count, applied and declined lists in version 2. On mismatch return no corrected copy. |
| F27 | CRLF source changes to LF | The CLI normalized line endings and accepted stale results | Read strict UTF-8 preserving line endings. A stale input exits 2 and leaves the output untouched. |
| F28 | A bare value ends in a slash, such as value=/docs/ | Appending attributes could truncate the value | Remove a slash only when the attribute scanner leaves it outside the value. |
| F29 | Empty buttons with native labels, or a button with only alt | False alarms and missed unnamed buttons | Resolve labels in document order. Exclude the wrapped button subtree from label text. Reserve alt on controls for areas. Index button input values. |
| F30 | An ARIA checkbox with direct text or a reference to a named graphic | Audit and lookup could disagree | Reuse parser identities and one-hop reference text. Do not treat textbox content as a name. |
| F31 | Names share 120 characters, or a duplicate occurs after the size cap | The locator compared truncated names or could return a false unique match | Match full names once, return at most ten 120-character previews and refuse oversized input. |
| F32 | Transparent backgrounds or fractional RGB channels | Suggestions could disagree with pair results and truncation could change AA | Composite backgrounds over white before suggesting. Quantize RGB channels to the nearest byte before measurement. |
| F33 | Empty alpha, extra components or nonfinite numbers | Malformed colors could produce a passing ratio | Reject unsupported syntax with an error and no ratio. |
| F34 | Repeated pixel conversions | Three transfer calculations per pixel | Reuse all 256 channel conversions. Check every gray byte against the scalar ratio. |
| F35 | Button text inside inert or aria-hidden with a false override below it | Missed unnamed buttons | Require ctrl_name. Keep visible sibling text eligible. |
| F36 | A labelled role=img inside a button or a referenced wrapper | Spurious ctrl_name | Include its visible aria-label in content. Test both reference orders. |
| F37 | Nested checkbox text and image alternatives | Spurious field_label | Collect visible descendants per open field. Textboxes still require a label. |
| F38 | Every signal predicted on every page, or evaluator unavailable | Perfect detection or apparently clean controls | Require absent then present. Suppress the aggregate rate on incomplete reports. |
| F39 | Four identical alternatives on distinct generated figures | Controls triggered alt_quality | Keep the real rule. Replace only fourth and later repetitions in generated pages. |
| F40 | Graphic in a wrapping or explicit label | Spurious field_label | Resolve visible graphic names after parsing. Exclude hidden graphics and alt on non-native elements. |
| F41 | Checkbox image with aria-labelledby | Reference lost in field content | Resolve before and after the target, preserving text order. Audit and locate must agree. |
| F42 | Active aria-errormessage outside the field wrapper | Missing error evidence | Require an invalid state and visible linked text. Check the same sources on blur. |
| F43 | Error shortens or help stays unchanged | Substring comparison missed changes and alert classes counted as evidence | Compare exact trimmed strings per attribute and ID on the original field. |
| F44 | Same-name inputs, external form controls or replaced nodes | Snapshots collided or fields went missing | Use the DOM owner and node identity. Mark unmatched touched fields incomplete. |
| F45 | Focus starts in an open shadow root | Host received the restoration attempt | Restore the deepest connected active element with preventScroll. |
| F46 | Empty Tab trace with shadow controls | A focusable control could be missed | Query open roots and check the candidate against its own root. Test positive and negative tabindex. |
| F47 | Light DOM text projected into a dark component | Wrong effective background | Follow assignedSlot before parentElement and host. Test white and black text on the same slot. |
| F48 | Empty track src or empty kind | Missing caption or media review | Require direct ownership and nonblank src. Default only an omitted kind. Preserve review metadata and full counts. |
| F49 | Finding on a parent or child | Historical scorer credited the expected node | Match a unique node by identity. Missing, ambiguous and frame targets stay unresolved. |
| F50 | Known criterion panel | Changing samples could change the apparent ranking | Check the pinned digest and count explicit and review outcomes separately. |
| F51 | Missing predictions or mismatched targets | Failed measurements could look clean | Require identical case sets and targets. Explicit unmeasured outcomes suppress aggregate rates. |
| F52 | Named img with srcset or picture but no src | Two image review questions disappeared | Preserve src first, otherwise use an img candidate before a preceding direct picture source. Never borrow a sibling picture's source. |
| F53 | New state prompts | The counter stayed at zero | Count all observations independently of the 20 stored samples. |
| F54 | Multiple targets on one snapshot | Duplicate reserved IDs or different captures | Capture each source once. Derive IDs from the package digest, target and criterion. Reject duplicate units before writing. |
| F55 | Price changes from 100 to 200 | Text length did not change | Compare the two visible body strings inside the page. Return only whether they differ. |
| F56 | Keyboard or passive probe throws | Other observations disappeared | Keep independent baselines, preserve successful observations and expose the exception class per failed probe. |
| F57 | Descriptive title with no h1 | Review lacked page context | Opt in to a 600-character static excerpt. Preserve question IDs and scores. |
| F58 | Graphic name and visual text | A transcription may be mistaken for semantic evidence | Attach only explicitly supplied raster bytes, record their digest and keep empty or failed OCR distinct. |
| F59 | Known ACT answers | Replayed answers can be mistaken for automatic coverage | Test 38 cases separately and preserve cantTell without an answer. See [semantic review](SEMANTIC.md). |
| F60 | OCR modes disagree or return partial output | One reading can appear definitive | Preserve each reading. Incomplete and truncated comparisons cannot count as agreement. |
| F61 | Graphic in a control or generic multilingual title | A word match ignores the task | Expose structural and language cues only in opt-in review. Keep cantTell. |
| F62 | Conflicting independent labels | Premature reference file | Require a third decision for each disagreement and refuse overrides of unanimous cases. |
| F63 | Native navigation popover | Redundant role suggested | Limit the generic-container hint to div and span. Check the first recognized role token. |
| F64 | Repeated matches or a valid prefix | Capped totals and missed failures | Keep a bounded evidence sample and count all matches. Check late references after parsing. |
| F65 | Initially hidden live region | Static state mistaken for silence | Flag for review. Observe visibility before the update and verify announcements with a screen reader. |
| F66 | Video without a descriptions track | Track presence confused with content | Review essential visuals against narration and any described alternative. |
| F67 | Invalid tabindex or fallback role | Keyboard and name checks missed controls | Parse tabindex as HTML and use the first recognized role. Preserve event delegation. |
| F68 | Disabled or malformed live token | Suppressed review or spurious hidden warning | Respect off and implicit status, alert and log roles. Static hints cannot confirm announcements. |
| F69 | Conflicting graphic or frame names | Locator selected fallback text | Prefer resolved labelledby, then aria-label, then native alternatives. |
| F70 | HSL gray at 30% | Disagreed with RGB by one byte | Round positive half steps up in both parsers. |
| F71 | Pixel distribution | Two sorted copies per sample | Sort once in place. Preserve nearest-index percentiles. |
| F72 | Uneven image thirds or excluded pixels | Reported bounds missed measured pixels | Invert cell membership with ceiling boundaries and skip empty cells. |
| F73 | An associated native label that is itself hidden (`hidden`, `display:none`, `visibility:hidden`, `aria-hidden`, or under a hidden ancestor) | Proposed acceptance treated the hidden label as a name for a button | A hidden label yields no name: keep reporting `ctrl_name` (native Chromium and Firefox leave the control unnamed; only WebKit reads it, measured 2026-12-31). The clipped screen-reader-only technique (`clip`/`clip-path`, 1px) still names the control. A hidden fragment inside a visible label contributes nothing. |
| F74 | A button or link whose only content is a decorative image (`role=none/presentation`, not focusable, no global ARIA attributes) | The image alt silently named the control | Report `ctrl_name`. Decorative graphics contribute no name; adding `aria-label`, `tabindex="0"` or `tabindex="-1"` to the image restores it as a name source. |
| F75 | Text inside SVG non-rendered resources (`defs`, `symbol`, `mask`, `clipPath`, gradients, `metadata`, `desc`) read as button content | A `<desc>` or `<defs>` string named the button | Not content: report `ctrl_name` when nothing else names it. Direct `aria-labelledby` references still resolve through the hidden-root traversal. `_SVG_UNRENDERED` compares lowercased tags. |
| F76 | An inline SVG that carries its own name (`aria-label`, `aria-labelledby`) inside a button | The `<title>` leaked as extra content alongside the author name | The author name wins; the `<title>` never doubles as content. As a referent, the SVG resolves to its title once (`Logo`, not `Logo Logo`). |
| F77 | Mixed text and graphics inside one control (`Pay<img alt="by"><svg><title>card</title></svg>now`) | Order collapsed (`Paynow card`) and links dropped leading images | Compose the name in document order across text, image alts and SVG titles, for buttons, links and explicit roles alike. |
| F78 | `aria-labelledby` pointing at a button with its own native label or tooltip, before or after the control | The referencing button came out unnamed | The referenced button's native label (first target only) and its `title` resolve as the reference. Chains (`A`→`B`→`C`) still do not resolve; cycles stay unnamed. |
| F79 | Contrast ratio within 0.005 of the 3, 4.5 or 7 threshold | Two-decimal display rounding turned a fail into a pass | Keep full precision when rounding would change the verdict (`reported_ratio`); the aa/aaa verdict compares the exact value. |
| F80 | PNG with a `tRNS` chunk or palette/pixel alpha; negative or oversized sampling regions | Transparency was discarded (false color) and clipped regions lost their right/bottom edges | Composite alpha over white in both decoders; clip regions against the image edges preserving the original bounds, and validate `sample` before reading the file. |
| F81 | `aria-labelledby` pointing at a plain span (its `title`/`aria-label`), a presentation image (its `title`), a span whose only contribution is a nested image tooltip, or a named subtree (`span`/`svg` with `aria-label`) | The span's label or tooltip flagged the control as unnamed; the nested tooltip leaked as a name; subtree content leaked to outer references | A plain referenced span resolves its `aria-label` or `title`; a referenced presentation image resolves its `title`; a nested image tooltip never names a span alone (Safari leaves it empty — mark); a named subtree replaces its content for outer references. Browser-disagreement doctrine, founder-confirmed: report whenever at least one of Chrome/Firefox/Safari leaves the control unnamed (native interfaces, 2026-12-31). |
| F82 | Rendered page with `div[role=img]`, `span[role=img]`, SVG fallback role lists, or a non-native element carrying `alt` | The rendered pass only inspected `img` and `svg[role=img]`; CSS-drawn charts and icon fonts passed unnamed; a generic `(role=img)` placeholder hid the element | Every element with an EFFECTIVE img role needs a name; role lists resolve per ARIA before testing; only native `<img>` consumes `alt` (decorative empty included). Findings label element and role (`div[role=img]`). Naming is checked, never informativeness. |
| F83 | `role="img widget"` — abstract tokens mixed with a concrete fallback | Silence: the concrete token won and the authoring problem stayed invisible | `role_authoring_review` advisory (no score, no ACT change) lists the abstract tokens per element; the effective role keeps the concrete fallback per ACT 674b10. Structure-only evidence no longer clears `video_autoplay`, `video_captions`, `audio_no_transcript` or `alt_quality`. |
| F84 | Re-audit where a previously reported signal is absent or moved | A vanished signal counted as proof the repair worked | `a11y_disprove` returns `retest_required` with `reason: signal_absent_or_moved` and `function_verified: false`; absence is never verification. |
| F85 | Form probe on tel/min/pattern fields that accept the empty value; error text in a wrapper shared by several fields | The probe rewrote live fields even when the value would already validate; a shared wrapper's error text was attributed to one field | The probe clones the field first and skips mutation when the value validates; error context associates only when the wrapper isolates exactly one field. |
| F86 | `autocomplete="tel-local-prefix"`, `tel-local-suffix`, `honorific-suffix` or `organization-title` (and those tel tokens as contact-modifier followers) | Legal standard tokens tripped the purpose-mismatch advisory; six such alerts fired on axe-core 4.14.1 `autocomplete-valid` fixtures | All four tokens join `_AUTOFILL_TOKENS`, the tel family and the contact-modifier follower set; adjacency rules unchanged. |
| F87 | Field-tab probe walking a cycle where two DIFFERENT stops share one label (same tag, no marker) | The walk ended at the first label collision, silently truncating short keyboard orderings | Cycle closes only on node identity (live handle compared in-page, disposed afterwards); step budgets unchanged. |
| F88 | `svg_purpose_review`, `same_name_links`, `scroll_region_native_focus` findings; panel/static-panel counting | The review flag existed for media only in HTML reports and inconsistently in DOM reports; review observations counted as explicit findings in the static panel | `mark_review()` stamps `requires_review` on every review signal in both passes; `explicit_finding()` excludes review evidence from explicit counts (counts move conservative; message keys and severities unchanged). |
| F89 | Rendered example selector whose short hint matches many nodes (no id, repeated tag chain); locating an `iframe_taborder_excluded` frame | The short selector could not be resolved back to one element; excluded iframes had a human label but no machine-usable location | Short hint kept only when `querySelectorAll` resolves it to that element alone; otherwise the `CSS.escape`+`:nth-child` chain is emitted after a round-trip check (shadow roots keep the hint). The finding carries the owner iframe's `paths`. |
| F90 | `<optgroup label="Fruits">` inside a select | The naming primitives returned empty: the group node carried no name while Chromium and Ladybird expose `group name="Fruits"` | The `label` attribute names the optgroup (HTML-AAM), mirroring the `<option>` rule; the group never takes its name from its option children. Pinned by the Ladybird corpus differential (fixture select-optgroup) and the native Chromium tree; the 3 remaining Ladybird divergences are one documented visibility limit (closed shadow roots are unreachable from in-page primitives). |
| F91 | Rendered text with a text halo: the halo's own contrast against the page (silhouette) or `-webkit-text-stroke` ≥ 0.025em; `aria-actions`; fullwidth label-in-name; zero-area-clipped visible labels; `td` with header roles; user-agent sized controls under 24×24 | The shadow branch took the WORST pair (glyph-over-shadow vs shadow-over-bg) and missed the silhouette pair, so halo text with a visible outline failed (axe passes 14 such fixtures); stroke was not read at all; `aria-actions` was flagged unknown though WAI-ARIA 1.3 + axe declare it; fullwidth labels failed NFKC-free comparison; clip-only spans counted as visible; header-role `td` counted header-less; default-size native controls failed 2.5.8 without the user-agent exception | Contrast adopts the three-pair pass model (any of text-bg, text-shadow, shadow-bg ≥ threshold; a shadow that saves → `contrast_review`, never a clean pass — house doctrine) and reads stroke as a halo candidate from 0.025em (axe's fixtures: 0.03em passes, 0.02em fails); `aria-actions` joins `_ARIA_ATTRS`; NFKC normalization in the 2.5.3 comparison; `visibleLabel` skips zero-area clips (naming unchanged, native evidence); header roles accepted on td; new `target_size_ua_review` (low) for native controls without author size styles. All from the Precision34 case-by-case investigation of the 124 double-profile axe passes; the rest of those rows are our catches on the same criterion (unchanged). |
| F92 | Findings consumed by EARL and diff consumers; aria_snapshot comparison between two captures | The EARL outcome was derived from severity (a medium review exported as earl:failed, a low explicit as cantTell); the tree diff compared raw lines, so sibling shifts fabricated added+removed noise and text-node content changes were invisible | Every finding carries `outcome` (fail/cantTell) and reviews carry `missing_facts` naming the missing fact; the EARL outcome follows explicit-vs-review; the tree diff distills nodes (role/name/states/depth, text nodes keep content), pairs by LCS and classifies added/removed/renamed/state_changed, keeping the legacy line keys as context |
| F93 | sr_transcript steps and transcript_diff; flutter and forced-colors static findings; name precedence battery; why simulation | The transcript was a flat string list (no container open/close, no structural navigation, no heard-diff); Flutter web pages served without flt-semantics audited as an empty page with no caveat; forced-colors authoring went unchecked; the why API mislabeled the next name source as content | Typed Text/Element/Start/End steps with depth + nav lists (headings/landmarks/links/fields/tables) + transcript_diff (changed/added/removed heard steps); flutter_semantics_deferred (medium review 4.1.2, missing fact named); forced_colors_hardcoded (low review 1.4.11) + forced_colors_advisory side-channel (query-with-value, blend effects, score-free); name_precedence fixture verifies winner-by-winner stripping and the simulated next source against the real re-parse |

### Static regression protocol for F63–F66

Run `python3 tests/test_static_metamorphic.py` from the repository root.
The fixture repeats one match for each of 25 signals 1, 6, 9 and 17 times
in both output languages. The test lists the exact signals. It also checks
renamed targets, references before and after the target, a bad command and
an unnamed dialog after valid candidates, and equivalent navigation markup.
An example or path limit only affects the retained evidence. Counts refer to
matches of the individual rule (e.g. unknown attributes, not unique nodes).
The score still weights each finding once regardless of its count.

Two work budgets remain. Label in name processes 200 candidates and prohibited
names process 400. Exceeding either sets `coverage_truncated` and reports the
number skipped by family in `omitted_candidates`. Use `incomplete_measurement`
before treating absence as evidence. These limits concern candidates, not errors.

The additive flag `requires_review: true` currently identifies three static
hints (F63, F65, F66). It leaves their low severity and score weight intact.
Absence of the flag does not certify other findings. Popovers on custom elements
and other tags are outside this narrow hint. Inspect the open accessibility tree.
No browser events, assistive technology output or audio are measured by this test.

On 2026-12-19 the same downloaded HTML was audited with the published 5.79.0
wheel and the working tree. The home page moved from 94 to 96. The engine
log in ES, EN and GL, coverage and news each moved from 96 to 98. Only the
warning for `nav#menu-pub` disappeared. This comparison measures a detector
change on fixed inputs. It does not establish a production deployment or
WCAG conformance. The website news feed (F67) is maintained outside this repo.

### Interpreting name and contrast results

The locator compares complete normalized names and prefers exact matches.
An ambiguous result has no selector. For oversized HTML, CLI exit 1 and
the error field mean the document was not searched. Direct references can
use aria-label on native buttons, images, inputs, selects, textareas and
explicit image, button or link roles. This is a static approximation.

The color parser supports literal RGB and HSL, hex including #RGBA and
named colors. Resolve custom properties and calculated values in a browser.
Use the actual opaque backdrop where possible. The white base for a
translucent background is an assumption. Inspect the reported 8-bit colors
before interpreting results near a threshold.

For repeatable timing, measure four runs and discard the first. Call
`locate('<button>Buy</button>' * 4000, 'Buy')` and independently call
`sample_rgb(512, 512, bytes(range(256)) * 3072, parse_color('#555'), sample=1)`.
Compare median times and full sorted JSON on the same interpreter.

### Reviewing patch records

Use `achander patches --file page.html -o changes.json --fixed review.html`.
Keep the source and record separately. Run
`achander patches --file page.html --verify changes.json --fixed replay.html`
and check the status before consuming any existing output file.

- Exit 0 means replay succeeded. Check `verification_scope`. Version 2 uses
  `fixed_html` and compares SHA-256 over the UTF-8 corrected copy. Legacy
  version 1 uses `fixes` and cannot attest to the original output bytes.
- Exit 1 covers a mismatch or processing error. Exit 2 with JSON status
  `stale` means the source digest changed. Argument errors can also exit 2.
- These hashes are comparisons against a trusted record. They cannot detect
  replacement of both a record and its digests. No signer identity is verified.
- The form fixer targets ordinary native controls in complete forms. Inspect
  custom validation, dynamically associated fields and disabled fieldsets
  in a browser. Check both invalid submission and clearing the message after
  editing an external field. The script respects submitters with formnovalidate.

### Reproducing the language benchmark

Use the same interpreter and machine for both revisions. Wrap 3,000
`<span>Article</span>` siblings in 160 nested divs inside `page()` from the
test module. Time six calls to `audit_html` with `time.perf_counter`, discard
the first and report the median. Compare the entire JSON result with sorted
keys. Repeat with 3,000 paragraph siblings and with one ID-bearing wrapper
around the spans. These fixtures measure static parsing only. Timing varies
with system load and is not a CI assertion.

### Viewport edits

The last active meta is the engine's convention. Only quoted content with
unique attributes and a direct match to the decoded value is eligible.
Unknown or malformed tokens stay intact. If removing a meta would expose
an earlier restriction, the fixer declines that edit. This does not measure
actual pinch zoom or the effects of JavaScript. Review ambiguous cases on a device.

### Reviewing link context

For static `generic_link` and `same_name_links` findings, `link_contexts`
contains up to five groups aligned with `paths`. Each group holds one link
for generic wording or two links for a name conflict. Each entry supplies
`path` and `context_path`. The latter identifies the nearest enclosing
paragraph, list item or table cell, or is null. The sample adds no URLs or
surrounding text. Counts cover all qualifying links or conflicting names.

Inspect the paths in the source. Compare the wording, programmatic names
and destinations. A paragraph may help readers even when two links say
“More”. A container alone says nothing about whether it describes a link.
This static approximation does not resolve scripted changes, compute full
browser names or issue an ACT 5effbb verdict.

## Where to make changes

### Source preservation and input attributes

[Fixer](../a11y_toolkit/a11yfix.py) · `autofix`, `_ProtectedHTML`, `_input_fix`.

1. Audit the source first. A failed audit returns the original with an error.
2. Use HTMLParser positions to protect raw text, nonempty titles, comments
   and textarea values. The textarea boundaries remain available for the
   form error layer. Only real input start tags indexed during parsing can
   receive an autocomplete token. Restrict name hints to text inputs.
3. Restore protected substrings in order. A token collision, missing token
   or ambiguous protected delimiter returns the original with an error and
   no applied fixes. Check the error even when an output file exists.
4. The file command reads strict UTF-8 and preserves line endings. Invalid
   UTF-8 fails before writing. Test a second pass for idempotence.

The fixer still uses targeted text transformations outside protected ranges.
It does not implement browser error recovery, evaluate scripts, or prove that
a guessed personal-data purpose is correct. Keep the original and inspect the
diff before accepting proposed edits.

### Associations and names

[Static auditor](../a11y_toolkit/a11yaudit.py) · `_Auditor.handle_starttag`,
`_wrap_labels`, `handle_data`, `handle_endtag`, `audit_html`.

- Preserve the distinction between absent and empty attributes. Keep the
  first element for each ID. Resolve forward references after parsing.
  Hyphenated custom elements may be form-associated at runtime. The static
  orphan check abstains on those explicit targets.
- Use the first native labelable descendant for an implicit label. Exclude
  hidden-type inputs. An explicit for takes precedence over containment.
- Resolve radio groups by owner and name. An explicit form takes precedence
  over ancestry. An unresolved explicit reference has no owner. The existing
  fieldset or named group heuristic does not prove group quality.
- Keep root visibility with open ID entries. Include hidden subtree text
  when the referenced root is itself hidden. Exclude hidden descendants
  under a visible root. Feed nested image aria-label or alt into that same
  collector. This is a one-hop static approximation. Dynamic styles, shadow
  boundaries and full accessible name recursion require browser checks.
- Increment the orphan total independently of the retained element sample.
  Never derive the affected population from a truncated path list.

### Decisions and compatibility

[Guard](../a11y_toolkit/a11ygate.py) · `verdict`.
[Budget](../a11y_toolkit/a11ybudget.py) · `_page_index`, `_instance_delta`.

The guard compares with Git HEAD. The budget compares with the accepted
report and also enforces its own age, coverage and blocking settings. Use
identical baselines and default severity settings when comparing decisions.

1. Match stable selectors first with multiplicity. For unmatched instances
   at one location, different known anchors imply a replacement.
2. Fall back to the positional path if either side lacks an anchor. An ID
   rename can count as replacement. Identical selectors cannot prove that
   the underlying application object is unchanged.
3. When paths are sampled, report only additions or removals established
   beyond the missing slots or by count. The guard blocks new high or medium
   instances. Its `before`, `after` and `known` fields still describe kinds.
   Use budget `changes` for per-signal additions and resolutions.
4. The file guard exits 0 for allow, 1 for an audit error and 2 for block.
   The hook protocol uses 2 for both block and failed measurement.

## Independent validation and release

- Compare fixture controls with browser `labels`, `label.control`, `input.form`
  and accessible-name assertions in Chromium, Firefox and WebKit. Include
  both reference directions and hidden negative controls. Check the textarea
  default value and the final form submission behavior.
- Run the full suite with local loopback available, Playwright and its
  browsers installed. A skipped browser check or rejected socket bind leaves
  that coverage unverified. Report interpreter version, failures and skips
  separately. Do not describe a partial run as a release pass.
- Keep changes to scores and findings together with their regression tests,
  both README files and the pending changelog entry. Review changed
  baselines before accepting new ones. Never reset a budget to hide a failure.
- These contracts cover the engine checkout. Consumers pin or vendor a
  separate revision. Verify their revision and repeat the fixtures after
  syncing before claiming the hosted service has changed.

## Standards used for review

- [HTML label associations](https://html.spec.whatwg.org/multipage/forms.html#the-label-element)
- [HTML radio button groups](https://html.spec.whatwg.org/multipage/input.html#radio-button-state-(type=radio))
- [Accessible Name and Description Computation 1.2, text equivalent computation](https://www.w3.org/TR/accname-1.2/#computation-steps)


### Replaying F35–F39

Run `python3 tests/test_engine_precision.py` for F35–F37 and
`python3 tests/test_mutants.py` for F38–F39. The latter exercises rejected
findings, malformed responses, an exception on the control alone and the
exported answer log. See the [benchmark protocol](../bench/README.md#paired-name-challenge)
for denominators and boundaries. Recheck named graphic descendants with a
browser when CSS, shadow trees or script updates affect visibility.

### Form evidence and release checks

Run `python3 tests/test_precision_dynamic.py -v`. The static matrix crosses
three graphic patterns, three owners, two visibility states and two source
orders. The Node test runs the actual JavaScript probes against simulated
objects. It checks same-name fields, changed and unchanged text, hidden and
inactive references and disconnected nodes. A second Node check exercises
deep focus and projected backgrounds with opaque, translucent and gradient
layers. Rendered contrast calculates each luminance once per pair. Endpoint
checks cover black on white, reverse order and identical colors.
The browser case requires
Playwright and Chromium. It exercises an external form control, a slot with
two foreground colors, focus restoration and negative tabindex. A skip leaves
the browser behavior unverified.

Use `achander forms` only with isolated test data and a staging endpoint you
control. It can submit a real request. The snapshot follows the label-click
probe. The form action runs only after a supported control was exercised.
The fill step skips read-only, disabled, radio and checkbox controls.
The browser observes a fixed 900 ms window. An attempted value is not proof
that the application rejected it. A same-document replacement cannot inherit
the old node's evidence. Losing the document handle can return a load error.

| Output | Interpretation |
| --- | --- |
| error | Stop. No successful measurement is available. |
| measurement_status = untested | No eligible control was exercised. |
| measurement_status = incomplete | Inspect measurement_gaps for navigation, unmatched_fields, label_focus or blur. |
| measurement_status = measured | Interpret findings within the tested controls and observation window. |
| coverage_truncated | Comparison code must reject incomplete or untested evidence. A numeric score cannot override this flag. |
| form_evidence.forms | Counts per touched owner, including identified, native, suggested and whether a changed alert could apply. |
| form_evidence.samples | First 20 matched controls. Zero-based formIndex and fieldIndex refer to measured forms and fields. Sources are aria-describedby, aria-errormessage, context or native. |
| form_evidence.missing | Attempted controls with no usable match after submission. |

A changed description is a heuristic. Context can contain another field's
error. An alert outside a form is considered only when one form was tested.
The form-level missing-error finding requires no identification for the
form. Inspect samples for partially identified forms. The optional blur probe
observes at most six candidates, and label activation at most eight.
These checks do not determine what assistive technology announces.
Closed shadow trees, forms inside shadow trees, delayed asynchronous errors,
and image backgrounds without pixel evidence remain outside this guarantee.

Before release, run `make test` with the CI browser dependencies and inspect
the rendered case explicitly. Run `python3 bench/challenge.py --axe` with a
local bundle. The monthly or manual benchmark workflow archives the comparison
as `paired-name-evidence`. A disagreement generates a warning for review.
An incomplete comparison fails the benchmark step. Keep the static counts,
browser outcomes and external engine outcomes separate.


Run `python3 tests/test_validation.py` for F48–F51 and
`python3 tests/test_media_static_extra.py` for media ownership. Use
`python3 tests/test_r0_rendered.py` with Chromium for the shared fixtures.
Read [VALIDATION.md](VALIDATION.md) before publishing any results.


### Replaying F52–F56

Run `python3 tests/test_act_gaps.py` and `python3 tests/test_dom.py`.
The first suite uses controlled page objects and executes the text observer
in Node when present. The second requires a real Chromium launch. A skipped
browser test cannot confirm interaction behavior. State probes compare body
text over 350 ms, list counts before and 250 ms after +, and the first five
range values before and 250 ms after synthetic motion. Transient changes
can be missed. No inference about physical motion or WCAG failure follows.
The error list is optional and contains only kind and reason.

Responsive image questions use a representative URL token. The first
nonblank direct source must precede the img. CSS, media conditions,
supported formats, malformed descriptors, currentSrc, network availability
and image meaning require separate inspection. Existing src takes precedence
to preserve existing question identifiers. These are review questions for
qt1vmo and 0va7u6. A question alone cannot establish a failure or a pass.

## Form ownership and CSS loop regression checks

Run `python3 tests/test_form_motion_precision.py` with Node available for
the JavaScript checks. The Node fixtures simulate computed styles. They
cannot verify actual rendering, browser timing or media preferences.

- Group eligible input, select and textarea autocomplete values after parsing.
  An explicit form reference overrides containment, including forward references.
  Keep section and address prefixes separate. Ignore unowned fields. Repeated
  values prompt review of the process, never an automatic failure. The selector
  participates in question identity, so regenerate old repeated-entry answers
  before reuse. The report shows five questions and counts any excess in
  `redundant_questions_truncated`.
- Both DOM and reduced-motion probes align CSS lists with animation names.
  A non-paused infinite iteration with duration above 150 ms qualifies for
  inspection. The threshold is a screening heuristic. It does not measure
  five seconds of actual movement, essentiality or pause controls. The DOM
  review costs two points once per report. The reduced-motion comparison
  uses tag, id and occurrence order, so reordered or replaced elements may
  change the correspondence between snapshots.
- Keep browser tests separate. Check a running and paused pair with different
  list lengths, more than 40 repeated elements, and a reduced-motion media
  query. Record a blocked browser as unmeasured.

## Suspected challenge pages

The 5.80.1 implementation reported a suspected challenge and still returned
a score for it. In development the static HTML path checks for corroborating
evidence before scoring. A matching title alone, a single HTTP status, or a
repeated word in prose is insufficient. The heuristic combines a challenge
title, a recognized component, visible challenge wording or an available
denial status. Script text, comments and template content do not supply
challenge wording. This is a heuristic, not proof of the server's intent.
It can miss translated or script-only pages. HTTP errors raised before
HTML is available remain fetch errors.

A suspected block has `error_code=waf_blocked`, `measurement_status=unmeasured`,
the source digest, and no score, findings or feature inventory. CLI consumers
must handle a nonzero exit. MCP reports an error. A blocked site entry fails
the measurement. A blocked secondary page appears in `page_errors` and is
excluded from the mean. Do not treat its absence as successful coverage.
The guard rejects either unmeasured side and the fixer leaves the HTML intact.

Run `python3 tests/test_blocked_measurement.py` offline. The redirect case uses
a synthetic fetch response. No network request or real anti-bot service is
needed. This change is limited to the static path.

## Report integrity across consumers

Run `A11Y_BROWSER_LAUNCH=0 python3 tests/test_report_boundaries.py` and
`python3 tests/test_measurement_integrity.py`. Inputs are synthetic reports
or local HTML. No live browser is needed.

- Older reports may contain both a score and a WAF marker. Re-audit those
  pages before using them as evidence. The marker is not a verdict on the
  site. Keep the original body for inspection. Only complete artifacts
  expose a top-level score.
- When supplied, site page counts must match the measured child list.
  Coverage counts must be nonnegative integers. Found and examined counts
  (scanned for frames) must agree. Legacy flag-only rows remain supported.
  A partial capture cannot clear earlier findings in the budget or ledger.
- A malformed feature count cannot establish absence. Valid observations
  still provide positive inventory evidence. Missing review questions are
  separate from missed automated candidates. New oracle seals preserve
  `redundant_questions_truncated` without changing the audit score.
- Instance budgets and the write guard require one active row per normalized
  signal and page. Multiple rows may describe overlapping elements. Reject
  ambiguous input instead of adding counts or keeping the last row. Retain
  rejected findings as history. Signal-only legacy budgets compare presence.
- A policy error is distinct from a regression. The budget CLI returns 1
  for unusable input, 2 for a failed comparison and 0 for an accepted one.
  `max_new` is a nonnegative JSON integer. If present, `review_date` must be
  a valid YYYY-MM-DD date. `blocking` is a list of severity levels.

## Local input and sampling

For --file and --changed, source_bytes_sha256 identifies the original file.
source_sha256 still identifies the UTF-8 representation of the decoded text.
source_encoding records the decoder used. decoding_loss and incomplete are
true after replacement of invalid UTF-8. --strict-encoding exits 1 on loss.
A literal U+FFFD in valid UTF-8 does not count as a decoding error.

Use budget to compare counts even when score is constant. omitted_paths
reports the difference between the count and the path sample. name_review
flags controls with only format characters and whitespace for human review.
It has no score penalty. An ordinary hidden attribute can be overridden by
explicit inline display. External cascade and final visibility need a browser.

### Static name evidence

For ctrl_name, img_no_alt and input_img_alt, paths and locations are
aligned in source order. The summary examples remain bounded. Groups of
up to 4096 elements can expand beyond the display sample while the total
selector length stays within one million characters. Larger groups retain
the short sample. remaining_locations contains each omitted opening tag's
[line, column] in order (line starts at one, column at zero). Use the same
source_sha256. Source positions are not identities across revisions.
The budget retains its historical five-position sample when no complete
stable identities are available. Audit and budget serve different purposes.

Image buttons use associated labels per HTML-AAM 4.1.3. A browser-generated
submit caption does not establish that the author supplied a text alternative.
Global ARIA attributes can override presentation (WAI-ARIA 1.2, Presentational
Roles Conflict Resolution). Validate actual focus and role exposure in the DOM.
Run python3 tests/test_name_evidence.py to check the static cases.
