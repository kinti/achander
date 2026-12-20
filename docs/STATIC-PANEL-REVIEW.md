# Static panel review

Historical snapshot. See the [subsequent five-area replay](FIVE-FRONTS.md) for the later ARIA change.

This local development run uses the [pinned replay](VALIDATION.md#reproduce-a-static-only-run).
The sample was inspected during development. It is not independent validation.
The unit is one example at one WCAG criterion. A matching signal may concern a different element or rule.
Review-only means low severity alone, even when unrelated. Neither means no signal at this criterion.

| Sample | Explicit before → after | Review only | Neither |
| --- | --- | --- | --- |
| Expected failures (105) | 50 → 52 | 15 → 13 | 40 → 40 |
| Passed or inapplicable (104) | 4 → 4 | 12 → 12 | 88 → 88 |
| Approved failures only (50) | 36 → 36 | 2 → 2 | 12 → 12 |
| Approved controls only (44) | 1 → 1 | 2 → 2 | 41 → 41 |

Only the two proposed d0f69e rows changed. Both scores went from 96 to 90.
The medium 1.3.1 signal table_header_unassigned identifies nonempty trailing
headers beyond every data row in a simple native table or explicit ARIA table/grid.
The streaming check requires a single header row and at least one nonempty data row.
It defers complex structures, explicit associations, spans, hidden rows detected
by the parser and virtual indices. External CSS and later DOM updates remain unknown.
Run `python3 tests/test_simple_columns.py` for paired controls. The 4 control alerts
remain counted. Both media signals require review even though severity is medium.

Panel SHA-256 `17f9ba0f512604ec2be38b0dd39b21c3bcd064d29f0acd4226262d2e2e78e6b4`. Audit module SHA-256 before and after

- `3ba22cc71ce927f487a51f5e150da8a634004c434977c0d43c8de3f8d0c1a2b9`
- `12c5f9077d0be5900ef2cee9b57c5029eefb9d4c14a186ce3678e29b2f2c2f70`

## No criterion match at baseline (40)

| Rule | Examples | Evidence or next check |
| --- | --- | --- |
| 0ssw9k | [5fa34d0a](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/0ssw9k/5fa34d0a7eea03109cd12c0e7c21fce793c268db.html) · [731acbc2](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/0ssw9k/731acbc281943f3fef81aee32f6a553fc426e20f.html) | Measure actual overflow and tab reachability. |
| 0va7u6 | [45041ac3](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/0va7u6/45041ac39ebf8f9d8ff642ea0bb56e947f0ac76e.html) · [6a7f199a](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/0va7u6/6a7f199a37309ccab08941b0bc64e182770c29ac.html) | Inspect pixels for meaningful embedded text. |
| 1ec09b | [4095c53d](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/1ec09b/4095c53d7b6550e5af6a9edf43ec7c803bc1e462.html) · [5168368f](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/1ec09b/5168368fb6d8cc4ea41b679e312c84e283baea9f.html) | Compare the full visual track with the alternative. |
| 36b590 | [3bb6b76d](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/36b590/3bb6b76d2dd823e02cace7c6be2a7ebe535d1d97.html) · [a51e05dc](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/36b590/a51e05dc7b64d927ff25bc493bb0aa069c963d29.html) | Submit invalid values and inspect the resulting error. |
| 4b1c6c | [4d33680e](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/4b1c6c/4d33680e81b31e47fc46d3b6543cc050e369525b.html) | Compare the purposes of the embedded documents. |
| 59br37 | [3665c059](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/59br37/3665c0599c286b1b3060aee795009ab5b8942a14.html) · [758faeb1](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/59br37/758faeb173a6796691843ae93839928b23ae6378.html) | Measure clipping after zoom. |
| 5effbb | [43730455](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/5effbb/43730455b69439980b95151be477ca594e0d7556.html) · [45d884e8](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/5effbb/45d884e81c4ef8234cfbd85d259dd6a64685c9d2.html) | Review destination and link context together. |
| 80af7b | [0ec0e93e](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/80af7b/0ec0e93e7f8ffca39e1eb58a4a8503f1bd4cb145.html) · [62fd24e7](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/80af7b/62fd24e73ea55f55ad45de392128a816a6f03526.html) | Exercise entry and exit with the keyboard. |
| 9bd38c | [1527ef77](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/9bd38c/1527ef77130c2971dc36758bdc903e4f469715a5.html) · [83cffb1e](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/9bd38c/83cffb1ea6a8411d7c4a021e64f4dead893f4875.html) | Check for a nonvisual equivalent of the instruction. |
| afw4f7 | [41afaa9b](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/afw4f7/41afaa9b33287aba9c608c3466e2b164f57a02ed.html) · [7507c813](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/afw4f7/7507c8139cfda2c482c394fe00aaaf69e15acabb.html) | Resolve compositing and sampled backgrounds before calculating contrast. |
| b49b2e | [6000a70b](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/b49b2e/6000a70ba2da9a828fa9c817ae6a0d2c092522fb.html) · [79cce8d8](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/b49b2e/79cce8d89309bea03e122d2917d340a525db4de0.html) | Compare the heading with the section it introduces. |
| c3232f | [0f884e59](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/c3232f/0f884e5935b0e6b1bd809d550738772e32f439c5.html) | Verify whether the video is silent and inspect its alternative. |
| c4a8a4 | [1844d7bc](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/c4a8a4/1844d7bce889d85a80b620468baa804eab3ff2c8.html) · [2c139703](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/c4a8a4/2c1397032aad720fe43dee2be0d326be56957320.html) | Compare page purpose and title. |
| cc0f0a | [1e520607](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/cc0f0a/1e52060759a535934176a5a981446066aad6b31f.html) · [2f1d9641](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/cc0f0a/2f1d964151ff5269a6027371956ee3b4a4a23fe7.html) | Check the label against the requested input. |
| e086e5 | [1d9a4d0e](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/e086e5/1d9a4d0eba21c8bb02580c46142ec75842bd3557.html) · [552732af](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/e086e5/552732aff853ed413ed7b5ff4a6202d11fd0c1a5.html) | Both already trigger field_label under 3.3.2. Verify accessible name computation separately before attributing 4.1.2. |
| e88epe | [0d0061ff](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/e88epe/0d0061ffdf406f0d9b21aaa00f5d557e4137e0b2.html) · [5d0c52f3](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/e88epe/5d0c52f3b06b60f712efaa08eb6947f18494c241.html) | Determine whether the hidden image conveys information. |
| efbfc7 | [8f0a0534](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/efbfc7/8f0a05348afb0a218f3934157dad1b4d1673ea6a.html) | Observe timing and test pause controls. |
| ffbc54 | [5824a1b3](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/ffbc54/5824a1b3c92824e9ac93f1ca91e743deb6ca795e.html) · [bd5c8ee9](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/ffbc54/bd5c8ee943fe77cf5cd46ce0e810bd949b537050.html) | Exercise printable keys, scope and remapping options. |
| off6ek | [5b88bdc5](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/off6ek/5b88bdc5f7d936eaa1fdd2f5f8fdd4022548d5ac.html) · [895a754e](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/off6ek/895a754e85f4fbc8e11cea52295381f41eb384ca.html) | Check actual passage language and exceptions. |
| oj04fd | [f1c9efb4](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/oj04fd/f1c9efb4c8d1b5f7870c693bce2e6ca046dd768d.html) | Inspect focus appearance during keyboard navigation. |
| qt1vmo | [2f7d8259](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/qt1vmo/2f7d82593e287df64b7459695e355a840254255c.html) · [485f10fa](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/qt1vmo/485f10faf222cd48fea2ab3ee79c2d354e51ea33.html) | Compare the name with the image and its purpose. |
| ucwvc8 | [61b97f48](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/ucwvc8/61b97f487132c7aca3dd9787e9ff1454903d45fb.html) · [6616b9ff](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/ucwvc8/6616b9ffd712e7789c50b01da8420fd665786677.html) | Inapplicable. lang_invalid flags eng while the passage declares en. A language code check cannot establish a language mismatch. |

## Review only at baseline (15)

| Rule | Examples | Evidence or next check |
| --- | --- | --- |
| 7677a9 | [66dc2996](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/7677a9/66dc2996d42b9dc2a5488716d8505186272d2a5b.html) | Test whether a UI control duplicates the motion action. |
| b33eff | [8f341a73](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/b33eff/8f341a73c698daf157613c32a521878ed5aa7310.html) · [93ad10ce](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/b33eff/93ad10ce32325be5b7c8cbaec7254d55e8fb577c.html) | Evaluate active media queries and actual rotation in both orientations. |
| bc4a75 | [0fd4574e](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/bc4a75/0fd4574e8dd585f4cb14c20f9966bf94f2139ea9.html) | Resolve accessible ownership, role overrides and required children. |
| c249d5 | [86eae98d](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/c249d5/86eae98d063a0e3c7ed92d2708b1c8e29ae3e8e9.html) | Test whether motion input can be switched off. |
| c3232f | [2e9bff37](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/c3232f/2e9bff37ba69e76a995b6339748eaad2f7a30aca.html) | Verify whether the video is silent and inspect its alternative. |
| c5a4ea | [366b3437](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/c5a4ea/366b3437e37e58175a9edba0ce28a37e25d82902.html) · [4095c53d](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/c5a4ea/4095c53d7b6550e5af6a9edf43ec7c803bc1e462.html) | Compare the visual track with available alternatives. |
| cf77f2 | [55a6cc3e](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/cf77f2/55a6cc3efc35180844d75a9f207b456373b1435c.html) | Verify that the bypass mechanism works across repeated blocks. |
| d0f69e | [1a0ee1b5](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/d0f69e/1a0ee1b5549d2f1eebd337e85cae8487331ab723.html) · [664972fe](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/d0f69e/664972feaac1097f9365d73aac844c81fa927fa2.html) | Both now explicit. Previously only no_headings matched. See regression tests below. |
| e7aa44 | [97850b20](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/e7aa44/97850b2083474a9c7b9585c2a1cb16b85b370032.html) · [ef13bb60](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/e7aa44/ef13bb60f3547081df4e6e0e668ef5497644a734.html) | Listen and verify equivalent transcript content. |
| fd3a94 | [0b01e772](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/fd3a94/0b01e772dff47d4fd971ca4cfda2a9810843c10a.html) · [1379913f](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/fd3a94/1379913f0770843f89d37ceaad3a63e36f07924e.html) | Compare actual link purposes in their shared context. |

## Explicit control alerts at baseline (4)

| Rule | Examples | Evidence or next check |
| --- | --- | --- |
| 6cfa84 | [4d71a1ad](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/6cfa84/4d71a1ad253efab083f05dc558656d94eb430ca7.html) | Inapplicable. aria_value_invalid reports aria-hidden=yes, a separate value error. No focus violation established. |
| 80f0bf | [7d3d7214](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/80f0bf/7d3d7214d9fca81a8a09a819665871a474f85548.html) | Inapplicable. video_autoplay flags silent playback. False alarm for audible autoplay. Verify all candidate sources before suppressing it. |
| eac66b | [47dd719c](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/eac66b/47dd719ce35a9aef8dddd58fc3b1c08956d92889.html) | Passed. video_captions flags missing captions despite the stated equivalent text. False alarm as a failure on this fixture. Verify equivalence before suppression. |
| ucwvc8 | [0f73e717](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/ucwvc8/0f73e7179e17f050380f0ea350d2551611820fd5.html) | Inapplicable. lang_invalid flags eng while the passage declares en. A language code check cannot establish a language mismatch. |
