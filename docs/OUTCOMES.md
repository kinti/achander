# Task observations (experimental)

Add the following to the final scripted trace action. Use fixed synthetic data.
The IDs are plain HTML IDs in the main document. Use unique, non-sensitive IDs.

```json
{"kind":"press","key":"Enter","watch_focus":true,"watch_fields":["city"],
 "observe_task":{"goal":"complete","notice":"msg","window_ms":1800,"min_ms":1000}}
```

The timing window (200–10000 ms) replaces the usual post-action 200 ms wait.
The probe begins before the action. The minimum (1–10000 ms) is a test-specific
review threshold. It represents neither a WCAG requirement nor a reading-time estimate.
A goal is a text marker that was absent or hidden and becomes exposed by the endpoint.
A notice is sampled on document mutations and at endpoints. Exposure here means
text content with no detected CSS or HTML hiding on the ancestor chain. Occlusion,
CSS-only transitions, simultaneous mutations, changes of message within an exposed
container, speech and actual perception are outside scope. An ongoing duration is a
lower bound. A document replacement, missing evidence or ambiguous target cannot
prove a repair. Two simultaneous signals request review without alleging causation.

Use a11y_toolkit.a11youtcomes.cost(keyboard_trace, pointer_trace) for pure press and
click scripts starting at the same URL with the same final goal ID. One press action
can be a chord. Counts describe the chosen routes, not shortest paths or time.
Use verify(before_trace, after_trace) for the final watched step on the same route.
Keep browser, fixtures, viewport and initial state identical externally. The comparison
cannot verify those conditions or prove semantic equivalence. A resolved result only
refers to the observed signals. For synthetic test pages, do not use personal data.
To test locally run python3 tests/test_outcomes.py --dom with jsdom 29.1.1.

## Destination probe

On a disposable, already focused synchronous Playwright test page, call
`a11youtcomes.route(page, "continueButton", key="Tab", limit=30, settle_ms=100)`.
The call sends real keys and changes focus. Restore the initial state before
trying Shift+Tab. Use a unique plain ID in the top-level document.
The route stops at the goal, two identical consecutive laps (up to 64 stops
per lap), a modal boundary, failed observation, navigation or the step limit.
Revisits count repeated arrivals since the starting observation. A repeat is
evidence for investigation, not proof that the goal is impossible to reach.
The helper does not press Escape or test other escape mechanisms. Different
ARIA modal scopes do not establish that the modal behaves correctly. Browsers
can move focus into their chrome. Missing focus is not treated as a cycle.
It follows active elements through open shadow roots but does not locate a
goal inside them. Use python3 tests/test_destination.py --dom with jsdom
29.1.1 for simulated sequences, not a native tab-order test.
