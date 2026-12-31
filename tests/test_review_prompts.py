"""Non-scoring rendered evidence and supplementary interaction probes."""
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11ydom
from scripts.act_review import _observe


def report(data, lang='en'):
    return a11ydom.audit_dom(data, lang=lang)


sample = {'reviewPrompts': [{'kind': 'frame_resource', 'targets': ['#a', '#b']}],
          'reviewPromptTotal': 1}
for lang in ('es', 'en'):
    result = report(sample, lang)
    assert result['review_prompt_count'] == 1
    assert result['review_prompts'][0]['question'] != 'review_frame_resource'
    for field in ('score', 'summary', 'findings'):
        assert result[field] == report({}, lang)[field]
assert report(sample, 'es')['review_prompts'] != report(sample)['review_prompts']
merged = {'iframes_data': [dict(sample, frameIndex=3)]}
a11ydom._merge_iframes(merged)
assert report(merged)['review_prompts'][0]['frame'] == 3
assert 'review_prompts' not in report({})

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('Browser checks skipped without Playwright')
    sys.exit(0)

with sync_playwright() as pw:
    import os
    engine = os.environ.get('A11Y_REQUIRED_BROWSER', 'chromium')
    if not Path(getattr(pw, engine).executable_path).exists():
        if 'A11Y_REQUIRED_BROWSER' in os.environ:
            raise RuntimeError(f'Missing required browser: {engine}')
        print('Browser checks skipped without Chromium')
        sys.exit(0)
    from a11y_toolkit.a11ydom import _guarded_launch
    browser = _guarded_launch(getattr(pw, engine))
    try:
        page = browser.new_page()
        page.set_content("""<ul></ul><script>
          document.addEventListener('keydown', e => {
            if (e.key === '+') document.querySelector('ul').append(document.createElement('li'));
          });
        </script>""")
        evidence = _observe(page, 'ffbc54')
        assert evidence['structure_changed']['+']['items']
        assert not any(evidence['structure_changed']['a'].values())
        assert not any(evidence['structure_changed']['Escape'].values())
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / 'keys.html'
            fixture.write_text("""<button tabindex="0" id="lock" onblur="if(!window.done)this.focus()"
              onkeydown="if(event.ctrlKey && event.key==='m'){window.done=true;document.getElementById('out').focus()}">
              Enter</button><button tabindex="0" id="out">Next</button>""", encoding='utf-8')
            page.goto(fixture.as_uri())
            trace = _observe(page, '80af7b')
            assert trace['control_m']['Tab']['before'][1] == 'lock', trace
            assert trace['control_m']['Tab']['after'][1] == 'out', trace
    finally:
        browser.close()

with tempfile.TemporaryDirectory() as folder:
    fixture = Path(folder) / 'index.html'

    def render(markup):
        fixture.write_text('<!doctype html><html lang="en"><title>Test</title><body>'
                           + markup + '</body></html>', encoding='utf-8')
        audit = a11ydom.audit_dom_url(fixture.as_uri(), lang='en', browser='chromium')
        assert not audit.get('error'), audit
        return audit

    first = '<iframe title="Local news" id="a" srcdoc="One"></iframe>'
    second = '<iframe aria-label="Local   news" id="b" srcdoc="Two"></iframe>'
    third = '<iframe aria-label="Local news" id="c" srcdoc="Private text"></iframe>'
    result = render(first + second + third)
    prompt, = result['review_prompts']
    assert prompt['kind'] == 'frame_resource' and prompt['targets'] == ['#a', '#b']
    assert 'Private text' not in str(prompt)
    for control in [second.replace('Two', 'One'), second.replace('Local', 'World'),
                    second.replace('id="b"', 'hidden'), second.replace('id="b"', 'aria-hidden="true"')]:
        assert 'review_prompts' not in render(first + control)
    image = '<img alt="Company" width="50" height="50" aria-hidden="true">'
    for control in [image.replace('Company', ''), image.replace('true', 'false'),
                    '<div style="display:none">' + image + '</div>']:
        assert 'review_prompts' not in render(control)
    result = render(image * 24)
    assert result['review_prompt_count'] == 24
    assert len(result['review_prompts']) == 20
    assert result['review_prompts'][0]['kind'] == 'hidden_image'
    assert len({q['targets'][0] for q in result['review_prompts']}) == 20
    for kind, body, selectors in [
        ('language_text', '<p id="quote" lang="de">These are the instructions for your device.</p>', ['#quote']),
        ('language_label', '<button id="save" aria-labelledby="fr"></button>'
         '<span hidden lang="fr" id="fr">Sauvegarder</span>', ['#save', '#fr']),
        ('media_text', '<p id="copy">Private text</p><video controls id="film"></video>', ['#film', '#copy']),
        ('media_audio', '<video id="film" controls></video><audio id="clip" controls></audio>', ['#film', '#clip']),
    ]:
        result = render(body)
        prompt, = result['review_prompts']
        assert prompt['kind'] == kind and prompt['targets'] == selectors, prompt
        assert 'Private text' not in str(prompt)
        data = {'reviewPrompts': [dict(kind=kind, targets=selectors)], 'reviewPromptTotal': 1}
        assert report(data, 'es')['review_prompts'][0]['question'] != prompt['question']
        assert report(data)['score'] == report({})['score']
    for body in [
        '<p lang="en-GB">These are the instructions for your device.</p>',
        '<p lang="fr">the the the the the the</p>',
        '<p hidden lang="it">These are the instructions for your device.</p>',
        '<button aria-labelledby="en"></button><span id="en" lang="en-US">Save</span>',
        '<p hidden>Transcript</p><audio controls></audio>',
        '<video controls></video><audio hidden controls></audio>',
    ]:
        assert 'review_prompts' not in render(body), body
    for markup in ['<script id="t" type="application/json">{}</script>',
                   '<div id="t"><style>p{color:red}</style></div>']:
        result = render('<audio controls aria-describedby="t"></audio>' + markup)
        assert any(h['signal'] == 'audio_no_transcript' for h in result['findings'])
    svg = Path(folder) / 'standalone.svg'
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text x="5" y="20">Hello</text></svg>',
                   encoding='utf-8')
    result = a11ydom.audit_dom_url(svg.as_uri(), lang='en', browser='chromium')
    assert not result.get('error') and result.get('coverage_truncated'), result
    assert 'Standalone SVG' in result['page_errors'][0]['error']
    assert not {'no_bypass', 'no_headings', 'lang_missing', 'title_missing'}.intersection(
        h['signal'] for h in result['findings'])
    result = render('<script>document.head.remove()</script><main><h1>Test</h1></main>')
    assert not result.get('coverage_truncated') and not result.get('page_errors'), result
print('Non-scoring questions and supplementary keyboard evidence OK')
