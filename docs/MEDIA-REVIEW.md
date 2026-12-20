# Reviewing rendered media, graphics and tables

For local MP4/WebM files, see the [audio evidence workflow](FIVE-FRONTS.md#media).

Use `achander dom https://example.com/media` on a page you can test. Compare
it with the source audit. Open dialogs and expand panels before retesting
states that were initially hidden. Findings and scores can change when a
component becomes visible. These checks do not download transcripts,
transcribe speech, or infer meaning from file names.

| Situation | What Achander reports | What to verify |
|---|---|---|
| A standalone visible inline SVG containing drawing elements without an explicit role, detected name, title, description or text | Rendered `svg_purpose_review`, low, 1.1.1 | Check whether removing the graphic loses information. Inspect adjacent text and the accessible name. An empty title or an explicit role still requires separate inspection. |
| Audio with controls, no direct caption or subtitle track with a nonblank src and no detected text via aria-describedby | `audio_no_transcript`, low, 1.2.1, in source and rendered audits | Check that a visible, reachable transcript matches the speech and meaningful sounds. Chapters and metadata alone leave the review open. A short unrelated description can suppress it. Check the actual content. |
| Video without detected caption or subtitle track | `video_captions`, medium, 1.2.2 | Check for recorded audio, open captions, live content, a custom player or clearly labeled media alternatives to text. A text paragraph alone cannot establish equivalence. Muted video remains outside this heuristic even when it can be unmuted. |
| Autoplay without muted or native controls | Source `video_autoplay`, medium, 1.4.2 | Verify actual audible duration, browser playback policy and alternate stop, pause or independent volume controls. Hiding a player does not silence it. |
| Table without its own headers | `table_no_th`, medium, 1.3.1 | Check if it is a data table. A nested table cannot lend its headers to the outer table. Focusability or global ARIA can override presentation. Inspect the resolved role and associations. |

## Boundaries

The source pass can recognize the hidden attribute and simple inline hiding
styles, including on ancestors. Repeated inline display and visibility
declarations follow importance and source order. The source heuristic cannot
resolve arbitrary stylesheets, variables or a child overriding inherited
visibility. The rendered pass can also inspect computed
styles. Neither pass can prove the content will stay hidden after a state
change. The rendered control name check follows the composed ancestor chain
for display:none. It retains zero-size controls and display:contents for
name evaluation. Keyboard reachability is tested separately.

Track ownership in the source parser follows the immediate parent through
explicit closing tags, parser unwinding and end of input. Both media heuristics
require nonblank src. Missing kind defaults to subtitles. An explicitly
empty kind is invalid and does not qualify. Only captions or subtitles
suppress the text-track warning. A descriptions track needs its own source.
[HTML track semantics](https://html.spec.whatwg.org/multipage/media.html#the-track-element)
also require a valid URL and srclang for subtitles. This heuristic checks
neither URL validity nor srclang. The checks do not verify
track loading, language, timing or accuracy. The source audio instance count
is independent of the six-example display limit.

The rendered visual filter multiplies opacity along the composed ancestor
chain and skips results at or below 0.05. This threshold is a heuristic.
Transparency alone cannot establish that a node is absent from the accessibility tree.
The SVG prompt skips groups with names on every visible drawing, definition
blocks, nested SVGs, and common icons inside buttons, links or image roles.
Inspect complex graphics and equivalents by hand. Decorative or partially
labeled graphics can still require review.

The new review signals do not add automatic ACT implementations. A result
for a shared WCAG criterion may concern another element or condition.
Examples of distinctions that matter here include [audio-only and video-only
alternatives](https://www.w3.org/WAI/WCAG22/Understanding/audio-only-and-video-only-prerecorded.html),
[prerecorded captions](https://www.w3.org/WAI/WCAG22/Understanding/captions-prerecorded.html),
[audio control](https://www.w3.org/WAI/WCAG22/Understanding/audio-control.html)
and [presentation role conflicts](https://www.w3.org/TR/wai-aria-1.2/#conflict_resolution_presentation_none).

## Standalone SVG and missing HTML heads

A standalone SVG is a different document type from an inline graphic.
The rendered audit retains available observations and returns
`coverage_truncated: true` with a localized `page_errors` entry. It omits
the HTML spacing probe and missing language, title, bypass and heading
alerts specific to this document profile. Treat any score as partial.
Review text alternatives, reading order and interaction separately.
On HTML whose script removed the head, the spacing probe temporarily
appends its style to the document root and removes it after measuring.

## Regression checks

Run `python3 tests/test_media_static_extra.py` and
`python3 tests/test_r0_rendered.py` with a local browser available for the
second suite. The tests include hidden ancestors, a visible sibling,
presentational and focusable tables, nested players, omitted track kinds,
named and decorative graphics and transcript references. Run `make test`
for the complete suite. The [shared control bank](../tests/media_controls.py)
checks 28 source/browser pairs and four additional rendered SVGs. Each
fixture has an expected count for one signal. A zero is a guard against
unwanted findings on that signal, not a page-level conformance judgment.
An unavailable browser skips the browser assertions.

## Rendered questions outside the score

`achander dom` can return `review_prompts` and `review_prompt_count`.
Each sample has a stable kind, a localized question and a list of target
selectors. A sample from a scanned child frame includes its frame index.
The report stores up to 20 samples across the scanned documents and counts
all prompts generated within those documents. Check frame coverage before
drawing conclusions. Both keys are omitted when there are no prompts.

| Kind | Trigger | Required judgment |
|---|---|---|
| `frame_resource` | Two rendered frames in the same document share a nonempty computed name after whitespace normalization and have different declared resources. | Check that the resources serve equivalent purposes. Copies, redirects and changing advertisements can be equivalent. |
| `hidden_image` | An image with layout, nonblank alt text and explicit aria-hidden set to true lacks a presentational role on itself or an ancestor. | Check whether it is decorative or redundant and whether another source provides the information. |
| `language_text` | A visible text sample has three distinct common words from exactly one other supported language and none from its declared language. | Check multilingual content, quotations, borrowed words and pronunciation. |
| `language_label` | An aria-labelledby target explicitly declares a different primary language from the named element. | Check the spoken name with assistive technology. |
| `media_text` | An audio or video player with controls has an adjacent visible paragraph, caption or quotation. | Compare the content and verify whether the player is identified as a media alternative. |
| `media_audio` | Adjacent video and audio players with controls are visible. | Determine whether the audio describes the relevant visual information. |

The word lists cover Dutch, English, French, German, Italian, Portuguese
and Spanish. The scan samples up to 2,048 text nodes per document or open
shadow root and the first 512 UTF-16 units per node. A sample must have
at least six words. Inline markup can split a passage. Matching text is
never sent to a language service or copied into these questions. The
label check follows up to 32 references within the same root. An adjacent
paragraph may be unrelated to a player. These questions cannot establish
a language error, transcript accuracy or a captions exemption.


The frame comparison uses resolved source URLs or inline srcdoc content.
It samples one pair per matching name per document. It cannot determine
the result of a redirect or compare frame names across document boundaries.
The prompt itself stores selectors, without copying the declared URLs or
inline documents. The image prompt does not inspect pixels, infer purpose
from filenames, or enumerate every way an image can leave the accessibility
tree. Layout and style checks cannot rule out every kind of clipping.

These are reviewer questions. They do not enter findings, summary, score,
the static oracle question set or automatic ACT assertions. The related
proposals are [4b1c6c](https://www.w3.org/WAI/standards-guidelines/act/rules/4b1c6c/proposed/)
and [e88epe](https://www.w3.org/WAI/standards-guidelines/act/rules/e88epe/proposed/).
Run `python3 tests/test_review_prompts.py` with Chromium to exercise the
positive and negative examples, localization and sample limit.


The source findings `video_autoplay` and `video_captions`, and rendered
`video_captions`, carry `requires_media_review: true`. Existing severity,
score weights and signal names are preserved. Keep them separate from
confirmed violations in new evaluations. The rendered summary includes up
to six sample paths and the full count. Verify actual sound, duration and
available controls, along with speech, open captions and the
[clearly labelled text alternative exception](https://www.w3.org/WAI/WCAG22/Understanding/captions-prerecorded.html).
Silent autoplay and equivalent media alternatives can still trigger alerts.
