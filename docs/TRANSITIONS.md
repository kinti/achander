# Experimental transition checks

Add watch_transition to a trace step in a controlled synthetic environment. Other steps keep their original delay. The new observation is available in steps[].transition. One example follows.

```json
[{"kind":"click","selector":"#save","watch_transition":{"fields":["city"],"notice":"notice","toggle":"open","panel":"panel","retry":"retry","endpoint":"/save","window_ms":1100}}]
```

All IDs must be unique simple identifiers. Omit irrelevant groups. Toggle and panel travel together. The early sample occurs around 200 ms after the action returns, the final sample after a requested 250 to 5000 ms, default 1000. A longer observe_task window wins. Timing is relative to action completion. A longer observation changes the duration available to other probes. Events between samples or after the window can be missed.

1. Field positions follow the supplied order. Compare only designated non-sensitive text inputs and textareas. A clear, blank or overwrite may be intentional. The original value lives temporarily inside the page handle. The new record includes only categories. Other trace fields may contain URLs, selectors, messages and errors. Use synthetic data exclusively.
2. Use a short plain-text notice in a stable element. Late, reverted and revised describe sampled changes. They say nothing about speech.
3. Compare aria-expanded with the linked panel and explicit barriers such as inert. CSS exposure is approximate. A state match alone cannot demonstrate operability.
4. The optional endpoint is an exact same-origin path for fetch or XHR initiated during the watched action. Queries are ignored. Multiple requests are ambiguous. A response reports HTTP status class only. The retry category describes a native button, without clicking it. Use recovery(failed_step, retry_step) on transition objects from the same controlled operation. A successful response cannot prove saved data.
5. For order use paired(left, right, 'order') with identical baseline, options and layout, the same action IDs in a different order and an observation spanning the sequence.
6. For composition use paired(left, right, 'composition') with the same actions, baseline and options, comparing isolated and combined layouts. The caller must reset state and verify these labels. Differences warrant review, including legitimate changes. Equal categories may conceal distinct values.

Run python3 tests/test_transition.py --dom with jsdom available. bench/transition_replay.py uses Playwright and synthetic pages with intercepted requests. It sends no requests to a production application. Its results are separate from the simulated tests. No WCAG verdict or automatic scoring.
