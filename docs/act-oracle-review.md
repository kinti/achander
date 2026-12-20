# ACT assisted review — 37/37 approved rules complete

On the pinned W3C ACT corpus, the [automatic run](act-report-summary.md)
classified **34 of 37 approved rules** as complete. With assisted review,
all **37 of 37 approved rules** were complete under the W3C consistency
algorithm for the cases tested.

The agent reviewed **35 test cases**. Of these, 25 belonged to the three
remaining approved rules and 10 to one proposed rule. The proposed rule
does not count toward the 37 approved rules. The review was not blind.

## How the review was conducted

An agent with vision reviewed the 23 cases recorded as `cantTell` in the
v5.38.0 automatic run on the W3C corpus at
`4ce3d61b6f7b04cbf2df0082a3446e97248b9124`. Chromium rendered the original
fixtures from localhost. The review used the visible page content, the
browser title and the appearance of each image. For fixtures with an
implied `body` element, the agent located the unique target in the parsed
page. The observations were sealed with `answered_by: agent`.

The original review was not blind. In the official fixtures of the images-of-text
rule the page title is the name of the case ("Passed Example 5", "Failed
Example 2"), and Chromium rendered the pages with that title, so the
agent saw the expected outcome of those 11 cases while reviewing them.
The observations describe what each page and image show, and none of
them cites that title; a reader should weigh those 11 cases accordingly.
The 12 cases of the other two rules carry content titles.

| ACT rule | Cases reviewed | Passed | Failed | Matched reference |
| --- | ---: | ---: | ---: | ---: |
| [0va7u6 · Images contain no text](https://www.w3.org/WAI/standards-guidelines/act/rules/0va7u6/) | 13 | 8 | 5 | 13 |
| [c4a8a4 · Page title is descriptive](https://www.w3.org/WAI/standards-guidelines/act/rules/c4a8a4/) | 6 | 3 | 3 | 6 |
| [qt1vmo · Image accessible name is descriptive](https://www.w3.org/WAI/standards-guidelines/act/rules/qt1vmo/) | 6 | 3 | 3 | 6 |
| [b49b2e · Heading is descriptive (proposed)](https://www.w3.org/WAI/standards-guidelines/act/rules/b49b2e/proposed/) | 10 | 6 | 4 | 10 |
| **Total** | **35** | **20** | **15** | **35** |

On 12 December 2026 the development build revalidated the 23 original
records and added two agent observations for 0va7u6. Chromium rendered the
13 applicable pages from the local mirror in random order. The screenshots
omitted the browser title and case metadata. The reviewer already knew
the previous aggregate results and the two outstanding cases were expected
to pass. The original 23 observations remain unchanged.

- The SVG image shows fireworks above a city at night, without lettering.
- The HTML object shows Times Square. Storefront signs are incidental to
  the street scene. The image conveys the scene as a whole.

The records bind the HTML hash and questions. External image bytes can
change independently. Use the original assets at the pinned revision
`1255390731136befaf5935642af5e53d778739df` when reproducing this review.

| Resource under `test-assets/` | SHA-256 |
| --- | --- |
| `shared/fireworks.jpg` | `e1835150b2ac01ed94a03b816b5635f3b179872108de38f7cdeedfe77dac060e` |
| `0va7u6/times_square.jpg` | `e6be4f7ec047e9ffd078b68741d532d6602191b4ea085498a3f5724145afcadc` |

For b49b2e the agent read the heading names and surrounding HTML after
seeing the reference labels. These ten decisions document how the review
works. They cannot serve as an independent estimate of accuracy. A short
heading can describe a dictionary section. A later weather forecast does
not make a weather heading describe opening hours immediately below it.
The two fixtures without an exposed heading were inapplicable automatically.

The assisted run matched **781 of 781 outcomes** with zero capture errors.
Of **253 expected failures**, the automatic engine detected 238. Verified
reviews supplied the other 15 failures and 20 passes. The two image
observations resolve passes only. The W3C consistency algorithm classifies
37 of 37 approved rules as complete in this assisted run. The measurement
covers 49 rules and 781 of the 1,211 cases on this revision.
[Scope and limitations](PRECISION.md#16-act-target-selection-and-structural-rules)

Chromium detected the missing visible-focus indicator (`oj04fd`) using
the fixture's original CSS. WebKit detected the two scroll regions that
rely on browser-provided focus (`0ssw9k`). The same browser profile without
oracle answers completed 34 of 37 approved rules. [Automatic report](act-report-summary.md)
· [Scroll-region browser comparison](PRECISION.md#9-scroll-region-focus-across-browsers)

To reproduce the assisted report, check out the pinned corpus with its
`test-assets` directory and install Playwright's Chromium and WebKit.

```sh
python3 scripts/act_report.py --repo /path/to/wcag-act-rules --lang en --development --scroll-browser webkit \
  --answers docs/act-oracle-review-records.json --out-dir /tmp/act-assisted
```

The sealed records include the observation, original case URL, source
hash and question identifier for each reviewed target.
[Review records](act-oracle-review-records.json)

## The 15 failures requiring content review

The automatic run returns `cantTell` for these cases. The precision gate
replays the existing agent observations against the pinned HTML and matches
the exact rule and URL of each assisted failure to that automatic set.
It also checks the 20 passing controls. The replay verifies the records
and their applicability. It does not re-inspect image pixels or independently
validate the judgments. The gate rejects local changes reported by Git under
`content-assets/wcag-act-rules/test-assets` because those bytes are outside
the HTML hash.

On 13 December 2026 an agent also inspected the 15 rendered failure cases
in Chromium using local resources. This was a non-blind check. For
`e1d4ed75` the tab says “Passed Example 9” (proposed rule), while the
[approved rule at the pinned revision](https://github.com/w3c/wcag-act-rules/blob/1255390731136befaf5935642af5e53d778739df/content/rules/0va7u6/index.md#failed-example-4)
lists it as Failed Example 4. The greeting is still information even when
repeated below the image. Never infer the outcome from the tab title.

| Rule | W3C fixture | Recorded observation |
| --- | --- | --- |
| 0va7u6 | [45041ac3](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/0va7u6/45041ac39ebf8f9d8ff642ea0bb56e947f0ac76e.html) | The blue image button displays an instruction in lettering. The instruction can be rendered as text on a styled button. |
| 0va7u6 | [6a7f199a](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/0va7u6/6a7f199a37309ccab08941b0bc64e182770c29ac.html) | The image renders an ordinary phrase in a serif font. Its message is conveyed by the lettering and can be presented as text. |
| 0va7u6 | [80ff3d6a](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/0va7u6/80ff3d6a9f2de0b2b9f179a13d91d47ce8c9ab26.html) | The JPEG contains a typeset sentence explaining the purpose of the ACT Rules Format. The sentence is the image’s content and can be plain text. |
| 0va7u6 | [bf023941](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/0va7u6/bf023941401d04f61ce739ee10fcc15f87d298a7.html) | The CSS background contains the same kind of prose as a paragraph. Its lettering conveys the message and can be rendered as text. |
| 0va7u6 | [e1d4ed75](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/0va7u6/e1d4ed7556dabfcfde47aaf4cd0861e0fdf585d9.html) | The purple image spells out the page greeting. The same greeting appears as page text, and its image styling is unnecessary to convey it. |
| b49b2e | [6000a70b](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/b49b2e/6000a70ba2da9a828fa9c817ae6a0d2c092522fb.html) | The offscreen heading announces weather while the next paragraph gives opening times for Monday through Friday. |
| b49b2e | [79cce8d8](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/b49b2e/79cce8d89309bea03e122d2917d340a525db4de0.html) | The first paragraph gives weekday business hours from 10 to 16 and contains no forecast. |
| b49b2e | [acae544b](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/b49b2e/acae544ba63bf9c71988fb67d491c7d404164f52.html) | The ARIA heading announces weather but the content immediately following gives weekday opening times. |
| b49b2e | [d76e8834](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/b49b2e/d76e8834b616356b2803586a8fbd0825a84e3fc8.html) | The first paragraph gives weekday opening times. A later rain forecast does not describe that first paragraph. |
| c4a8a4 | [1844d7bc](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/c4a8a4/1844d7bce889d85a80b620468baa804eab3ff2c8.html) | The browser tab displays a claim about a first title, while the body explains when to harvest clementines. |
| c4a8a4 | [2c139703](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/c4a8a4/2c1397032aad720fe43dee2be0d326be56957320.html) | The body describes the citrus harvest calendar. The tab names a different fruit. |
| c4a8a4 | [4c72b3b9](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/c4a8a4/4c72b3b9b06bf1edc3c959070731b65871ee0c8f.html) | The visible heading identifies a search-results page for accessibility. The tab names the institution but leaves out the purpose and query. |
| qt1vmo | [2f7d8259](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/qt1vmo/2f7d82593e287df64b7459695e355a840254255c.html) | The SVG visibly shows an orange shield with a five and the letters HTML. Its name identifies a different organization. |
| qt1vmo | [485f10fa](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/qt1vmo/485f10faf222cd48fea2ab3ee79c2d354e51ea33.html) | The bitmap shows the W3C mark. The accessible name identifies ERCIM instead. |
| qt1vmo | [bac67a5a](https://www.w3.org/WAI/content-assets/wcag-act-rules/testcases/qt1vmo/bac67a5a2ada971100bbec89961ad3e6c869f268.html) | The canvas displays the W3C mark. It has neither the orange shield nor the lettering associated with the name given by the page. |
