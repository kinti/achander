# Five areas of engine precision

Local development snapshot on top of the [previous 59-case review](STATIC-PANEL-REVIEW.md).
The package version remains 5.80.1. The initial run was offline. See the [subsequent real browser checks](BROWSER-SMOKE.md). The sample informed
development, so these results cannot estimate performance on unseen sites.

## Static replay

| Expected result | Examples | Explicit before → after | Review only | Neither |
| --- | ---: | ---: | ---: | ---: |
| Failed | 105 | 52 → 53 | 13 → 12 | 40 → 40 |
| Passed or inapplicable | 104 | 4 → 4 | 12 → 12 | 88 → 88 |
| Approved failures (subset) | 50 | 36 → 36 | 2 → 2 | 12 → 12 |
| Approved controls (subset) | 44 | 1 → 1 | 2 → 2 | 41 → 41 |

An explicit match is a medium or high signal at the chosen criterion. It
does not establish the ACT outcome. The only change in the pinned 209 was
[bc4a75 failed example 3](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/bc4a75/0fd4574e8dd585f4cb14c20f9966bf94f2139ea9.html).
The generic low no_headings remains. A specific 1.3.1 finding now reduces
the page score from 94 to 88. No new penalty was added for the other four areas.

Also compared complete static findings and scores across the local 1,211 examples.
The same example was the only change among 393 expected failures. All 472 passed
and 346 inapplicable controls were unchanged. This includes the small panel.
Unchanged controls can still contain pre-existing alerts. This comparison
does not test browser rendering or measure a false positive rate in production.

## Names

A referenced input of type button, submit or reset can contribute an explicit
nonblank value through aria-labelledby. Author labels retain precedence.
The new branch never reads text or password values as button captions.
A date field next to an unassociated label and a custom textbox inside a
label remain field_label under 3.3.2. The two e086e5 examples still lack a
4.1.2 match. No duplicate penalty or reclassification was applied.

## Ownership

Static aria_owned_invalid checks explicit link or button roles on direct
span, div, a or button children of explicit list or tablist containers
on div, ul or ol. Count each container once. Skip hidden markup detected
by the parser, child IDs, busy states, ancestor ownership hints, classes,
slot attributes and nesting above 64 open elements. This narrow check does
not resolve stylesheets, scripts, shadow trees or the final accessibility tree.
Use rendered verification for those. The other tablist/listitem fixture already
has role_orphan and receives no additional penalty.

## Media

Run the optional helper on trusted local copies of every candidate source.
It requires FFprobe and FFmpeg on PATH. It accepts MP4 and WebM and never
downloads media. Each subprocess has a 30 second timeout.

```sh
assets="$A11Y_ACT_REPO/content-assets/wcag-act-rules/test-assets"
python3 scripts/media_audio_review.py "$assets/rabbit-video/silent.mp4" \
  "$assets/rabbit-video/silent.webm" "$assets/rabbit-video/video-with-voiceover.mp4" \
  "$assets/perspective-video/perspective-video.mp4"
```

The report includes file SHA-256, stream indices, sample counts and peak dBFS.
Only a measured negative-infinity peak on every track yields zero_peak.
No stream, finite signal and incomplete measurement have distinct states.
Unknown results cause a nonzero exit. The tool provides supporting evidence
and never suppresses a finding automatically.

| Source | Observation |
| --- | --- |
| Rabbit MP4 and WebM in 80f0bf | Digital silence over 604160 and 604736 samples respectively |
| Rabbit MP4 with voiceover | Signal present, peak −8.181985 dBFS |
| Perspective MP4 in eac66b | Signal present, peak −6.673910 dBFS |

The first result supports dismissing audible autoplay on those exact sources.
The last result cannot establish equivalence with adjacent text. Verify the
alternative and its labeling manually. Both historical control alerts remain
in the static count. See [media review](MEDIA-REVIEW.md).

## Contrast

The image tool and selector sampler now composite literal sRGB text alpha
against each sampled background before computing relative luminance.
Each channel uses round(foreground × alpha + background × (1 − alpha)).
The image path precomputes per-channel lookup tables. A text_alpha field
accompanies nonopaque colors. With half-transparent black on black and
white, the two ratios are 1 and 3.95. At zero alpha both are 1.
The glyph path is tested with synthetic before/after buffers. A sampled
region can miss real glyphs. CSS group opacity, blend modes and moving
backgrounds need separate rendered checks. No static contrast verdict
was inferred for the image or opacity examples.

## Keyboard

The exit probe now requires two identically ordered laps, allowing a rotated
start and reversing the expected order for Shift+Tab. An inconsistent order,
boolean stop ID or unresolved focus stays inconclusive. A browser boundary
still provides exit evidence. Escape and dialog safeguards remain in place.
A custom documented escape shortcut still requires human review.
Offline tests replay focus IDs. Live keyboard behavior and real screenshots
remain unverified in this run. On a working Playwright host run
`python3 tests/test_keyboard_act.py` and `python3 tests/test_act_structure.py`.

## Reproduction

Use the [pinned corpus revision and setup](VALIDATION.md#reproduce-a-static-only-run).
Keep the same checkout and language for both runs. Save outputs outside the
repository and compare by rule and testcase ID. The full fingerprint script
checks the manifest, reads local HTML and records expected status, HTML SHA-256
and SHA-256 of sorted-key JSON containing the findings and score. Check file
hashes before attributing changes to engine behavior.

```sh
A11Y_BROWSER_LAUNCH=0 make fast
python3 tests/test_static_panel.py
python3 tests/test_static_metamorphic.py
python3 tests/test_media_static_extra.py
python3 tests/test_engine_precision.py
python3 tests/test_naming.py
python3 bench/static_panel.py "$A11Y_ACT_REPO" > /tmp/achander-panel.json
python3 bench/static_controls.py "$A11Y_ACT_REPO" > /tmp/achander-controls.json
python3 - <<'PY'
import hashlib, json
with open('/tmp/achander-controls.json') as source:
    rows = json.load(source)
controls = {k:v for k,v in rows.items() if v[0] != 'failed'}
assert len(rows) == 1211 and len(controls) == 818
print(hashlib.sha256(json.dumps(controls, sort_keys=True).encode()).hexdigest())
PY
```

The [five paired regression tests](../tests/test_five_fronts.py) run in make fast.
The prior static module was reconstructed by reversing only this iteration's
edits and checked against its recorded SHA-256 before comparison.

- Previous a11yaudit.py SHA-256 `12c5f9077d0be5900ef2cee9b57c5029eefb9d4c14a186ce3678e29b2f2c2f70`
- Updated a11yaudit.py SHA-256 `a04cdf293bf8e4f3d4d6b07618a5f55fe6e95856cda7b004d22122860aba0698`
- Both control sets SHA-256 `da6dfe3d6b6316073311d8b55268b14ae1605624480133ef59cd3bfd001a330f`
