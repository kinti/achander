# Local semantic review evidence

This optional command prepares evidence for three ACT questions. The
existing static audit and its sealed answers remain separate. Every
observation from this command has result `cantTell`. No observation
changes severity, score, or automatic ACT consistency.

## Review a local snapshot

Run with a UTF-8 snapshot that you are authorized to inspect. Choose the
rule first so the reviewer receives only relevant content.

```sh
python3 -m a11y_toolkit.a11ysemantic page.html --rule c4a8a4
python3 -m a11y_toolkit.a11ysemantic page.html --rule qt1vmo
python3 -m a11y_toolkit.a11ysemantic page.html --rule 0va7u6
```

For an image question, copy its question_id into QID. Select a trusted
local PNG or JPEG up to 8 MiB. A cropped screenshot is useful for a canvas
or SVG. Verify that the crop and captured state correspond to the target.
The tool does not verify that correspondence or fetch URLs from the page.

```sh
tesseract --list-langs
python3 -m a11y_toolkit.a11ysemantic page.html --rule qt1vmo \
  --image "$QID=figure.png" --ocr-lang glg+spa
```

Repeat --image for additional question IDs. The default language is eng.
Tesseract is optional and receives image bytes via stdin. The command uses
page segmentation mode 6 with TSV output and a 12-second timeout per distinct
file. Exit 2 indicates invalid input. Exit 1 indicates requested OCR was
unavailable. Exit 0 means the evidence command completed, including when
no raster was supplied. Inspect image_questions_omitted and individual
ocr_status values before assessing coverage.

| ACT rule | Evidence | Reviewer decision |
| --- | --- | --- |
| c4a8a4 | First title, h1, excerpt, shared tokens | Compare topic and task. A broad site name can omit the purpose of a results page. Synonyms and inflection can produce zero overlap. |
| qt1vmo | Accessible name and source, optional OCR and shared tokens | Inspect what the graphic communicates or does in context. A logo may be recognized despite poor OCR. |
| 0va7u6 | Target, optional OCR, no page title or accessible name | Inspect visually. Distinguish replaceable text from logotypes and essential or incidental lettering. |

The opt-in excerpt collects up to 600 characters from static text nodes,
excluding script, style, title, template and recognized hidden subtrees.
External CSS and runtime content can change visibility. Matching uses NFKC
normalization, case folding and exact tokens. Neither shared terms nor their
absence establish descriptive quality. The normal audit does not include
this excerpt. Keep excerpts, images and OCR output private when necessary.

A raster has a separate image_sha256. An HTML digest alone cannot bind
the image. Archive both together with the capture state, Tesseract version,
language data and original snapshot. OCR statuses are not_supplied, empty,
text and unavailable. The text preview stops at 600 characters. Confidence
is the median of valid word confidences across the full reading. It is not
a calibrated probability of correctness. An empty reading can miss text.
Reread the image before recording any answer in a11y_oracle.

## Known-corpus replay

Use the clean ACT checkout pinned at 1255390731136befaf5935642af5e53d778739df.
The replay deliberately includes expected outcomes. Keep this output away
from anyone independently judging reserved cases.

```sh
A11Y_ACT_REPO=/path/to/act-pin python3 tests/test_semantic.py
python3 bench/semantic_act.py /path/to/act-pin > replay.json
python3 bench/semantic_act.py /path/to/act-pin --ocr > replay-ocr.json
```

The optional OCR run uses only local raster resources within the pinned
test-assets directory. No browser is required. The following counts are
from the working tree based on fac7bbf with Tesseract 5.5.3 and eng.

| Rule | Cases | Automatic inapplicable | Automatic cantTell | Matches after archived review |
| --- | ---: | ---: | ---: | ---: |
| 0va7u6 | 15 | 2 | 13 | 15 |
| qt1vmo | 16 | 10 | 6 | 16 |
| c4a8a4 | 7 | 1 | 6 | 7 |
| Total | 38 | 13 | 25 | 38 |

There were 26 questions across the 25 applicable cases. Six concerned
titles. Of 20 image questions, 14 had local raster inputs, six lacked a
supported input. OCR emitted text on 13 and an empty reading on one.
These count observations, including repeated resources. The W3C logo was
read as WSC and several photographs produced stray characters. No accuracy
rate follows from the number of readings.

The 25 historical reviews were already known. The replay verifies binding
and reproduces judgments, without measuring independent performance.
The three rules still require review. The previous assisted study describes
[exposure to case titles](act-oracle-review.md). This command can omit
the page title for image review but cannot guarantee blindness.

## Comparing readings

Pass `--compare-ocr` alongside an explicit image mapping. The block result
remains the primary reading for compatibility. The optional readings map
contains block (PSM 6), sparse (PSM 11) and Sauvola adaptive thresholding
(PSM 6, thresholding_method=2). Use Tesseract 5 for this comparison.
All three use the same bytes and language settings. The command can take
up to three 12-second OCR calls per distinct path. No OCR is run on a
resource referenced solely by HTML.

```sh
python3 -m a11y_toolkit.a11ysemantic page.html --rule qt1vmo \
  --image "$QID=figure.png" --ocr-lang glg+spa --compare-ocr
python3 bench/semantic_act.py /path/to/act-pin --compare-ocr > comparison.json
```

The agreement flag compares complete whitespace-normalized readings.
It is incomplete if a call is unavailable, truncated if any preview was
cut, all_empty for three empty readings, same_text for identical nonempty
readings and different otherwise. A missing call gives exit 1. Agreement
does not establish correctness. The three strategies share a recognizer
and can share its mistakes. No vote or confidence threshold changes a verdict.

The pinned replay with Tesseract 5.5.3 and eng returned 13 nonempty block
readings, eight sparse readings and 13 Sauvola readings out of 14 raster
observations each. Two observations matched across all strategies. Those
two came from the same image. Grouping by raster digest gives one agreement
and nine differences across ten unique images. The Sauvola reading of a
button added an extra digit. Two modes misread the W3C logo in the same way.
These are diagnostics on known cases, not a transcription accuracy estimate.

## Context and language

The HTML language primary subtag enables a small explicit English, Spanish
or Galician vocabulary. Missing or unsupported language disables vocabulary
hints. OCR language selection remains explicit. Title review includes up to
25 distinct normalized H1 terms missing from the title. Generic titles and
search-related words found only in the heading prompt a second look.
Inflections, translations, abbreviations and negation can defeat lexical
comparison. There is no automatic semantic equivalence decision.

Image context lists enclosing control, figure and navigation roles. Check
the operation of a link or button, not just the drawing. A logo term in the
accessible name or an itemprop logo declaration is an author hint. The
image-of-text view suppresses the accessible name and its vocabulary hints.
Incidental lettering in a photograph and essential branding still need
visual review. Do not send these cues or OCR evidence to a reference panel
whose protocol requires independent, unaided judgment.
