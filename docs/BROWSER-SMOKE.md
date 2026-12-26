# Browser checks on a restricted Mac

For the complete automated runs see [Playwright CI](PLAYWRIGHT-CI.md).

## Diagnosis and prevention

On 2026-12-20 the macOS policy probe in the local execution environment
denied mach-register for Chromium's MachPortRendezvousServer. Earlier
chrome-headless-shell crash reports ended with signal 5 (Trace/BPT trap).
The probe confirms a launch restriction here. The crash reports alone do
not establish the cause of every historical application exit.

Achander checks policy before launching a local browser. A known denial
returns browser_launch_blocked and unmeasured. An explicit
A11Y_BROWSER_LAUNCH=0 also disables local launches. If the probe fails to
catch a host denial and Chromium reports MachPortRendezvousServer with
either Permission denied or Operation not permitted, automatic detection
stops instead of trying additional channels. An ordinary missing executable
still permits fallback. Tests cover both messages in test_browser_ownership.py.
No system permissions, security settings or browser profiles were changed.

## Existing-tab procedure

1. Run `make browser-smoke` from the repository. Open the printed loopback
   URL in an existing browser. The port is selected at startup.
2. Wait for 13 results through Opaque. Each fixture runs Achander's actual
   DOM extraction JavaScript in a fresh same-origin frame. Each row checks
   a particular output count. Errors, missing rows and mismatches are failures.
3. Click Start. Press Tab twice, Shift+Tab twice, Escape, Tab, Shift+Tab.
   Allow each observation to appear before the next key. The stop probe
   reads focus 75 ms after the event. Reload to reset the fixture.
4. For the optional pixel check capture only the 240 × 40 CSS pixel
   Half opacity rectangle at 1×. Click Hide test text and capture the
   identical rectangle. Paste the two PNG or JPEG data URLs into Visible
   crop and Background crop, then choose Compare crops. Repeat with the
   blank crop in both fields. The page decodes the crops and sends only
   two fixed-size RGB buffers to the loopback server. Use only fixture
   images. No screenshots are stored. The sampler uses black with alpha
   0.5 by design. Do not use this fixture to measure arbitrary colors.
5. Close the tab and stop the server with Ctrl+C. The server serves fixed
   assets, never the project directory. It does not launch a browser.

## Local observations

The ChatGPT integrated browser on macOS ran the checks. No new Chrome,
headless shell, Firefox or WebKit crash report was observed during this run.

| Probe | Expected and observed |
| --- | --- |
| ARIA ownership | Direct link flagged. Nested link, busy list and hidden child clean |
| Table headers | Short row flagged. Full row and spanning cell clean |
| Names | Detached label flagged. Referenced input button and wrapping label clean |
| Contrast | Half-alpha black and 30% group opacity flagged. Opaque black clean |
| Keyboard | Cycle held the first four stops. Escape kept focus there, Tab reached Exit, Shift+Tab returned to Cycle |
| Visible plus blank crops | glyph-diff, 625 samples, worst and median 3.95 to 1 |
| Two blank crops | region, 600 samples, hypothetical contrast 3.95 to 1, no glyph evidence |

All five positive and eight negative DOM probes matched. These are targeted
fixtures. The keyboard interaction exercises an escapable cycle. The Python
exit probe was tested separately with the observed stop IDs. A single new
stop alone does not establish a browser boundary or prove a trap. The
contrast ratio applies to the specified color. At this size the fixture
uses large bold text, which clears 3 to 1 but would miss 4.5 to 1 for normal text.

The 1,211 static ACT fingerprints remained byte-identical to the prior
[five-area run](FIVE-FRONTS.md). This is separate from the 13 browser probes.
The existing-tab harness does not run the full Playwright navigation,
screenshot acquisition, cross-browser suites or independent ACT validation.
Keep those checks on a host that allows browser launches. Do not report
blocked launches as passing tests.

## Offline smoke test

Run `python3 scripts/browser_smoke.py --standalone > browser.html` in the
checkout. Open the generated page in a local browser that permits local HTML.
It embeds the current DOM engine and runs 13 fixed cases in isolated frames.
Expect 13 PASS lines. Missing lines, ERROR or FAIL mean the check is incomplete
or failed. Focus Start, press Tab twice, Shift+Tab, Escape and Tab. Focus should
stay on Cycle until Escape, then reach Exit. The trace records each move.
This mode omits the HTTP crop comparison. Keep the required Playwright matrix
for release checks. Regenerate the page whenever the engine changes.
