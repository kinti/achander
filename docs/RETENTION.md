# Experimental field retention

Use a local synthetic test form and a scripted trace. Example action sequence:

```json
[
  {"kind":"fill","selector":"#city","value":"Lugo"},
  {"kind":"click","selector":"#next","watch_fields":["city"]}
]
```

Use 1–64 unique plain HTML IDs without #, starting with an ASCII letter or underscore, followed by ASCII letters, digits, underscores or hyphens, at most 96 characters. Only the current document is inspected. Each steps[].field_retention entry references the zero-based field_index in watch_fields. The observation occurs at the usual trace checkpoint after the action (200 ms wait). No score, gate, WCAG verdict or automatic submission is added.

- cleared means populated before and empty afterwards. Test the same action on the corrected build. Confirm that the task still requires this field. Successful resets can be intentional.
- still_populated includes changed nonempty values. It cannot prove exact preservation.
- not_applicable means initially empty.
- unknown includes unsupported controls, ambiguous IDs, failed actions and lost documents. A replaced control is identified by its ID, form node, name and type. Review replacements manually.

The observer itself returns no values or lengths. Existing scripts, URLs, focus labels and announcements may still contain private information. Use synthetic data only. Passwords and designated payment and authentication fields are excluded. Test with python3 tests/test_retention.py --dom using jsdom 29.1.1 and axe-core 4.14.1. Real Playwright execution still requires browser validation.

## Recovery observations

Set watch_focus to true on a scripted action to compare DOM focus before and after the action. An optional field_loss record accompanies watch_fields. Its denominator only includes measurable fields that were populated before the action. Unknown fields and initially empty fields are reported separately. An empty denominator gives null. This does not measure effort, time or the proportion of text lost.

Focus transitions distinguish moved, unchanged, lost, removed_with_target, removed_without_target, no_initial_focus and unknown. The probe follows open shadow roots. Body and document element count as no target. Frames and closed roots are opaque. These are endpoint observations, not a reconstruction of intermediate events or a screen reader cursor. No automatic scoring applies. Check intentional resets and navigation manually.
