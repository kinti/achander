# Reviewing rendered media, graphics and tables

Use `achander dom https://example.com/media` on a page you can test. Compare
it with the source audit. Open dialogs and expand panels before retesting
states that were initially hidden. Findings and scores can change when a
component becomes visible. These checks do not download transcripts,
transcribe speech, or infer meaning from file names.

| Situation | What Achander reports | What to verify |
|---|---|---|
| A standalone visible inline SVG containing drawing elements without an explicit role, detected name, title, description or text | Rendered `svg_purpose_review`, low, 1.1.1 | Check whether removing the graphic loses information. Inspect adjacent text and the accessible name. An empty title or an explicit role still requires separate inspection. |
| Audio with controls, no direct track and no nonblank aria-describedby | `audio_no_transcript`, low, 1.2.1, in source and rendered audits | Check that a visible, reachable transcript matches the speech and meaningful sounds. A track, including chapters, or an ID reference can suppress this prompt without proving equivalence. |
| Video without detected caption or subtitle track | `video_captions`, medium, 1.2.2 | Check for recorded audio, open captions, live content, a custom player or clearly labeled media alternatives to text. A text paragraph alone cannot establish equivalence. Muted video remains outside this heuristic even when it can be unmuted. |
| Autoplay without muted or native controls | Source `video_autoplay`, medium, 1.4.2 | Verify actual audible duration, browser playback policy and alternate stop, pause or independent volume controls. Hiding a player does not silence it. |
| Table without its own headers | `table_no_th`, medium, 1.3.1 | Check if it is a data table. A nested table cannot lend its headers to the outer table. Focusability or global ARIA can override presentation. Inspect the resolved role and associations. |

## Boundaries

The source pass can recognize the hidden attribute and simple inline hiding
styles, including on ancestors. The rendered pass can also inspect computed
styles. Neither pass can prove the content will stay hidden after a state
change. The rendered control name check follows the composed ancestor chain
for display:none. It retains zero-size controls and display:contents for
name evaluation. Keyboard reachability is tested separately.

Track ownership in the source parser follows the immediate parent through
explicit closing tags, parser unwinding and end of input. The video heuristic
accepts omitted and empty track kind as subtitles. The checks do not verify
track loading, language, timing or accuracy. The source audio instance count
is independent of the six-example display limit.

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

## Regression checks

Run `python3 tests/test_media_static_extra.py` and
`python3 tests/test_r0_rendered.py` with a local browser available for the
second suite. The tests include hidden ancestors, a visible sibling,
presentational and focusable tables, nested players, omitted track kinds,
named and decorative graphics and transcript references. Run `make test`
for the complete suite.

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
