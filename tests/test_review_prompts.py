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
    if not Path(pw.chromium.executable_path).exists():
        print('Browser checks skipped without Chromium')
        sys.exit(0)
    browser = pw.chromium.launch()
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
            fixture.write_text("""<button id="lock" onblur="if(!window.done)this.focus()"
              onkeydown="if(event.ctrlKey && event.key==='m'){window.done=true;document.getElementById('out').focus()}">
              Enter</button><button id="out">Next</button>""", encoding='utf-8')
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
print('Non-scoring questions and supplementary keyboard evidence OK')
