# ACT supplementary review · 12 December 2026

The [implementation report](act-report-summary.md) measures 781 of 1,211 examples across 49 rules. Its automatic results remain 746 exact outcomes and 238 of 253 expected failures detected. The 430 remaining examples have now been reviewed separately under 30 atomic (353 examples) and eight composite (77 examples) proposals. They remain outside automatic coverage, score calculations, detection locks and EARL exports.

## Two readings of the same examples

| Reference | Examples | Initial agreements | Agreements after review |
|---|---:|---:|---:|
| Passed | 183 | 178 | 182 |
| Failed | 140 | 135 | 140 |
| Inapplicable | 107 | 105 | 107 |
| Total | 430 | 418 | 429 |

The agent reviewed source markup, scripts, linked assets and browser observations. The first reading was recorded before comparing individual labels. The aggregate reference counts were known and some resource names gave clues. This was not a blinded study. Five expected failures were initially judged to pass. Of the 12 disagreements, 11 decisions changed after consulting the reference and rechecking the evidence. The [records](act-supplement-reviews.json) retain the original notes and all 12 follow-ups. The final review called 141 failures, one more than expected. Neither column estimates accuracy on unseen pages.

### Open keyboard disagreement

[Composite 80af7b, passed example 7](https://www.w3.org/WAI/standards-guidelines/act/rules/80af7b/proposed/#passed-example-7) and [atomic a1b64e](https://www.w3.org/WAI/standards-guidelines/act/rules/a1b64e/proposed/) use the same body in fixture `d2f5325f3fd5ddde38cd677a5ca36ba0d762fb84.html` with different titles. The atomic reference is failed. In Chromium 147.0.7727.15, Tab cycled between Button1 and Button2. Shift+Tab entered at Button3, then alternated between Button2 and Button1. Escape did not release focus and the page offered no alternative exit. The review retains failed for the composite. This observation is browser-specific and does not establish a defect in the W3C reference.

## Reproduce the review

Use a clean checkout of [W3C wcag-act-rules](https://github.com/w3c/wcag-act-rules/tree/1255390731136befaf5935642af5e53d778739df) at revision `1255390731136befaf5935642af5e53d778739df`.

```sh
python3 scripts/act_review.py --repo /tmp/act-rules --out-dir /tmp/act-review
python3 scripts/act_review.py --repo /tmp/act-rules --out-dir /tmp/act-review \
  --reviews docs/act-supplement-reviews.json
A11Y_ACT_REPO=/tmp/act-rules python3 tests/test_act_review.py
```

The first command produces a queue without expected outcomes and a local procedures file with the W3C applicability and expectation sections. Follow the rule links for definitions and assumptions. The second command validates the revision, rule, URL, fixture SHA-256, completeness and uniqueness before comparing stored judgments in `review.csv`. The digest covers the fixture alone. Changes to linked assets or rule text in a dirty checkout can affect reproduction. Replay does not independently repeat the judgments.

Add `--capture` for fresh observations in `observations.jsonl`. This requires optional Playwright with Chromium and executes trusted fixture scripts on a local server. The recorded run loaded 430 fixtures without capture exceptions. It sampled accessibility trees and media metadata, focus movement, synthetic motion events, shortcut behavior and timed text changes where relevant. Remote resources are blocked. A successful load cannot establish that all media played, every control worked or a transcript conveyed the same information. Autoplay policy and external player scripts can change results.

Additional checks during review included selected video frames, FFmpeg audio measurements and local Whisper tiny.en transcription. Some judgments relied on source and resource inspection. There was no complete human listening pass. These extra checks are not part of the capture command or runtime dependencies.

## Use reviewer evidence on another page

Save this illustrative assessment as `page.json`. Supply one rule and page or a JSON array of reviews. The reviewer determines applicability, identifies all targets and evaluates the checks following `procedures.json`. The script does not fetch the page.

```json
{
  "rule": "80af7b",
  "source": "demo.html",
  "complete": true,
  "targets": [
    {
      "id": "#open",
      "applicable": true,
      "observation": "Tab reached the browser UI from the button.",
      "checks": {"a1b64e": "passed"}
    }
  ]
}
```

```sh
python3 scripts/act_review.py --repo /tmp/act-rules --out-dir /tmp/act-review --evidence page.json
```

Read `assessment.json` for individual and overall outcomes. This path uses no stored reviews. For atomic rules, use the exact expectation headings as check keys. All must pass on the same target. For composite rules use input rule IDs. At least one must pass on that target. Use `passed`, `failed` or `cantTell`. An input rule may also be `inapplicable`. Missing checks remain unknown unless another check decides the outcome. Set applicability to false or null with empty checks for excluded or unresolved targets.

One failed target fails the page for that rule. Otherwise incomplete enumeration or unresolved targets yield `cantTell`. Only a complete inventory can pass or return inapplicable when there are no applicable targets. The example above passes if the reviewer has verified that the button is the only target.

### Reuse observations in a batch

The same `--evidence` command accepts a nonempty array. Give each snapshot
a distinct `source` string, including a revision or a content hash and
state identifier. Use the same target ID across rules only for the same
element. The script compares these identifiers literally. It does not
verify snapshot identity or the accuracy of observations.

For example, the following reviewer found a matching transcript. The audio
composite can reuse that result for the same player.

```json
[
  {
    "rule": "2eb176", "source": "lesson@v1", "complete": true,
    "targets": [{
      "id": "#lecture", "applicable": true,
      "observation": "The adjacent transcript conveys all speech and sounds.",
      "checks": {"Expectation": "passed"}
    }]
  },
  {
    "rule": "e7aa44", "source": "lesson@v1", "complete": true,
    "targets": [{
      "id": "#lecture", "applicable": true,
      "observation": "The recording contains the lesson without video.",
      "checks": {}
    }]
  }
]
```

The output is an array in input order. Composite rows list the atomic
checks used under `reused`. A missing target remains unknown even on a
page with a passing overall result. For input rules outside the supplementary
set, supply independently verified checks directly on the composite.
The script rejects repeated JSON keys, duplicate source/rule pairs,
duplicate target IDs within one review and conflicting direct and reused
checks. Stored judgments, expected labels and engine alerts are never
used to fill blanks.

## Agreement by proposal

| Rule | Kind | Examples | Expected failures | Initial agreements | Revised agreements |
|---|---|---:|---:|---:|---:|
| [047fe0](https://www.w3.org/WAI/standards-guidelines/act/rules/047fe0/proposed/) | atomic | 14 | 4 | 14 | 14 |
| [1a02b0](https://www.w3.org/WAI/standards-guidelines/act/rules/1a02b0/proposed/) | atomic | 9 | 4 | 9 | 9 |
| [1ea59c](https://www.w3.org/WAI/standards-guidelines/act/rules/1ea59c/proposed/) | atomic | 7 | 3 | 7 | 7 |
| [1ec09b](https://www.w3.org/WAI/standards-guidelines/act/rules/1ec09b/proposed/) | composite | 7 | 3 | 6 | 7 |
| [2eb176](https://www.w3.org/WAI/standards-guidelines/act/rules/2eb176/proposed/) | atomic | 11 | 6 | 11 | 11 |
| [36b590](https://www.w3.org/WAI/standards-guidelines/act/rules/36b590/proposed/) | atomic | 9 | 5 | 9 | 9 |
| [4b1c6c](https://www.w3.org/WAI/standards-guidelines/act/rules/4b1c6c/proposed/) | atomic | 23 | 4 | 23 | 23 |
| [4c31df](https://www.w3.org/WAI/standards-guidelines/act/rules/4c31df/proposed/) | atomic | 11 | 5 | 11 | 11 |
| [5effbb](https://www.w3.org/WAI/standards-guidelines/act/rules/5effbb/proposed/) | atomic | 18 | 6 | 18 | 18 |
| [7677a9](https://www.w3.org/WAI/standards-guidelines/act/rules/7677a9/proposed/) | atomic | 6 | 1 | 5 | 6 |
| [80af7b](https://www.w3.org/WAI/standards-guidelines/act/rules/80af7b/proposed/) | composite | 16 | 5 | 15 | 15 |
| [80f0bf](https://www.w3.org/WAI/standards-guidelines/act/rules/80f0bf/proposed/) | composite | 8 | 2 | 8 | 8 |
| [9bd38c](https://www.w3.org/WAI/standards-guidelines/act/rules/9bd38c/proposed/) | atomic | 21 | 4 | 20 | 21 |
| [aaa1bf](https://www.w3.org/WAI/standards-guidelines/act/rules/aaa1bf/proposed/) | atomic | 7 | 2 | 7 | 7 |
| [ab4d13](https://www.w3.org/WAI/standards-guidelines/act/rules/ab4d13/proposed/) | atomic | 7 | 4 | 7 | 7 |
| [afb423](https://www.w3.org/WAI/standards-guidelines/act/rules/afb423/proposed/) | atomic | 7 | 4 | 7 | 7 |
| [aizyf1](https://www.w3.org/WAI/standards-guidelines/act/rules/aizyf1/proposed/) | atomic | 12 | 5 | 12 | 12 |
| [b20e66](https://www.w3.org/WAI/standards-guidelines/act/rules/b20e66/proposed/) | atomic | 21 | 6 | 20 | 21 |
| [b40fd1](https://www.w3.org/WAI/standards-guidelines/act/rules/b40fd1/proposed/) | atomic | 8 | 3 | 8 | 8 |
| [c249d5](https://www.w3.org/WAI/standards-guidelines/act/rules/c249d5/proposed/) | atomic | 5 | 1 | 4 | 5 |
| [c3232f](https://www.w3.org/WAI/standards-guidelines/act/rules/c3232f/proposed/) | composite | 9 | 4 | 8 | 9 |
| [c5a4ea](https://www.w3.org/WAI/standards-guidelines/act/rules/c5a4ea/proposed/) | composite | 9 | 4 | 8 | 9 |
| [cc0f0a](https://www.w3.org/WAI/standards-guidelines/act/rules/cc0f0a/proposed/) | atomic | 16 | 6 | 16 | 16 |
| [cf77f2](https://www.w3.org/WAI/standards-guidelines/act/rules/cf77f2/proposed/) | composite | 14 | 1 | 14 | 14 |
| [d7ba54](https://www.w3.org/WAI/standards-guidelines/act/rules/d7ba54/proposed/) | atomic | 5 | 2 | 5 | 5 |
| [e7aa44](https://www.w3.org/WAI/standards-guidelines/act/rules/e7aa44/proposed/) | composite | 8 | 2 | 8 | 8 |
| [e88epe](https://www.w3.org/WAI/standards-guidelines/act/rules/e88epe/proposed/) | atomic | 20 | 5 | 20 | 20 |
| [eac66b](https://www.w3.org/WAI/standards-guidelines/act/rules/eac66b/proposed/) | composite | 6 | 2 | 6 | 6 |
| [ebe86a](https://www.w3.org/WAI/standards-guidelines/act/rules/ebe86a/proposed/) | atomic | 7 | 3 | 5 | 7 |
| [ee13b5](https://www.w3.org/WAI/standards-guidelines/act/rules/ee13b5/proposed/) | atomic | 8 | 3 | 8 | 8 |
| [efbfc7](https://www.w3.org/WAI/standards-guidelines/act/rules/efbfc7/proposed/) | atomic | 11 | 1 | 11 | 11 |
| [f51b46](https://www.w3.org/WAI/standards-guidelines/act/rules/f51b46/proposed/) | atomic | 8 | 4 | 8 | 8 |
| [fd26cf](https://www.w3.org/WAI/standards-guidelines/act/rules/fd26cf/proposed/) | atomic | 7 | 4 | 7 | 7 |
| [fd3a94](https://www.w3.org/WAI/standards-guidelines/act/rules/fd3a94/proposed/) | atomic | 24 | 8 | 22 | 24 |
| [ffbc54](https://www.w3.org/WAI/standards-guidelines/act/rules/ffbc54/proposed/) | atomic | 10 | 2 | 10 | 10 |
| [off6ek](https://www.w3.org/WAI/standards-guidelines/act/rules/off6ek/proposed/) | atomic | 14 | 4 | 14 | 14 |
| [ucwvc8](https://www.w3.org/WAI/standards-guidelines/act/rules/ucwvc8/proposed/) | atomic | 15 | 5 | 15 | 15 |
| [ye5d6e](https://www.w3.org/WAI/standards-guidelines/act/rules/ye5d6e/proposed/) | atomic | 12 | 3 | 12 | 12 |

## Observing interaction without assigning a verdict

The optional local `--capture` run records `control_m` for the two
keyboard proposals. For each navigation direction it retains focus
before the shortcut, immediately afterwards and at the next stop.
The standard keyboard walk and the composite rule ask different questions.
If standard navigation fails, check whether a nonstandard exit works,
whether users can discover it and whether its instructions are accessible.
A focus change can also occur inside a trap.

For printable shortcuts, `text_changed` records visible text changes.
`structure_changed` separately records changes in element count, list item
count and input or textarea value lengths. These fields contain booleans.
They do not record field values. An empty list item can change the structure
while leaving the text unchanged. The fixed key sequence samples only a
small subset of shortcuts. A change does not establish whether the user
can disable or remap a shortcut or whether it is confined to a widget.

These probes run on trusted local examples. The ordinary rendered page
audit does not type arbitrary shortcut keys. See the [rendered review
prompts](MEDIA-REVIEW.md#rendered-questions-outside-the-score) for the
separate document checks and [control results](PRECISION.md#22-reviewing-gaps-in-a-criterion-comparison)
for their limits.
