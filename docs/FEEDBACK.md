# Experimental status feedback

Add watch_feedback to a scripted trace action. Use unique, pre-existing, plain
HTML IDs in the main document. The target is a short status message whose
text should change. The region is its expected live channel. They may be
the same node.

```json
{"kind":"click","selector":"#calculate","watch_feedback":{"target":"total","region":"notice"}}
```

Read steps[].feedback. matching_update means an eligible event from that
specific node carried the same whitespace-normalized text as the final
target. focus_on_target means DOM focus moved directly to the target.
review_no_update and review_different_text request human inspection.
A paraphrase, alternative channel or translated notice may be appropriate.
unchanged compares endpoints only. unknown covers capture failure, busy
regions without a match, replaced or ambiguous nodes and unsupported text.
The measurement uses the existing step delay (normally 200 ms). Events
already logged before the action do not count. The new record includes
no text. The main trace can still include focus labels and live messages.
Use only synthetic data.

CSS checks are approximations. No pixel comparisons, generated content,
non-textual graphics, clipping, temporary intermediate messages, shadow DOM
or speech output are assessed. Browser exposure and comprehension require
manual verification. A focus transfer may itself be disruptive. No score,
automatic failure, legal conclusion or WCAG claim follows from this signal.
Run python3 tests/test_feedback.py --dom with jsdom 29.1.1.

## Short quantities (experimental)

Set watch_feedback to {"target":"total","region":"notice","facts":true}.
The optional feedback.quantities object compares explicit numbers in short
status messages. Recognized forms are signed integers or decimals (up to
two decimal places) followed by EUR, euros, €, USD, %, minutes, hours or
days, with selected English and Spanish variants. Only minutes and hours
are converted. A day can mean a calendar or working day.

same_quantities reports matching quantities only. It does not validate
meaning, context, actor, deadlines, spoken output or legal compliance.
review flags not_found, different_value, different_unit or additional kinds.
unknown covers ambiguous formatting, missing events, conflicting updates,
busy regions and some negations. Number words, grouping separators, dates
and complex phrases are not supported. Negation detection is incomplete.
Only one quantity per kind can be compared. A paraphrase may still convey
the intended message. The new record contains no text or amounts, but
the parent trace retains its normal live message records. Use synthetic data.
Run python3 tests/test_quantities.py --dom with jsdom 29.1.1.
