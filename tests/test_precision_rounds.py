"""Offline regression checks for review, trace, retest, contrast and form gaps."""
import sys
from pathlib import Path
from unittest.mock import patch, Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11ydom as dom, a11ydisprove as verify
from a11y_toolkit.a11yaudit import audit_html
from a11y_toolkit.a11ysarif import from_report
from a11y_toolkit.a11ytrace import trace_diff
from a11y_toolkit.contrast import sample_rgb, parse_color

for lang in ('es', 'en', 'pt-BR'):
    report = audit_html('<video autoplay src=x></video><button></button>', lang=lang)
    hits = {f['signal']: f for f in report['findings']}
    for signal in ('video_captions', 'video_autoplay', 'audio_desc_missing'):
        assert hits[signal]['requires_review']
    assert not hits['ctrl_name'].get('requires_review')
    assert any(r.get('kind') == 'review' for r in from_report(report)['runs'][0]['results'])

def journey(last):
    return {'steps': [{'focus': 'pay', 'action': 'press:Tab'},
                      {'focus': 'dialog', 'action': 'click:#pay'},
                      {'focus': last, 'action': 'press:Escape'}]}

good = journey('pay')
loss = trace_diff(good, journey(None))
assert not loss['ok'] and loss['focus']['dropped_at_steps'] == [3]
assert trace_diff(good, good)['ok']
other = journey(None)
other['steps'][2]['action'] = 'press:Enter'
assert trace_diff(good, other)['error'] and 'dropped_at_steps' not in trace_diff(good, other)['focus']

url = 'https://example.org/'
old = audit_html('<button></button>', url)
for html in ('<button>Pay</button>', '<div>Pay</div>', '<button></button>'):
    fresh = audit_html(html, url)
    with patch.object(verify, '_recheck', return_value=(fresh, None)):
        outcome = verify.disprove(url, old)['disprover']
    queue = [r for r in outcome['retest_required'] if r['signal'] == 'ctrl_name']
    assert bool(queue) == (html != '<button></button>')
    assert all(not r['function_verified'] for r in queue)

for count in (0, 1, 39999, 40000):
    rgb = bytes([255, 255, 255])*count + bytes([0, 0, 0])*(40000-count)
    data = sample_rgb(200, 200, rgb, parse_color('#000'), sample=1)
    for k in ('area_passes_aa_min_3_0', 'area_passes_aa_normal_text_4_5'):
        assert data[k] == count / 400 if count in (0, 40000) else 0 < data[k] < 100
    if count == 39999:
        assert data['worst_zone']['pct_passes_aa'] < 100

for identified, alert, missing in [(2, False, 0), (1, False, 1), (0, True, 2), (0, False, 0)]:
    page = Mock(url=url)
    form = dict(form='f', fields=2, identified=identified, suggested=0, native=0, alert=alert)
    page.evaluate.side_effect = [{}, ['a', 'b'], dict(forms=[form], missing=0, formCount=1), []]
    with patch.object(dom, '_get_browser'), patch.object(dom, '_load_page'), \
            patch.object(dom, '_pooled_page', return_value=(page, Mock())):
        result = dom.audit_forms(url)
    assert form.get('fields_for_review', 0) == missing
    assert ('field_error_association' in result['measurement_gaps']) == bool(missing)
    assert any(r['signal'] == 'form_error_missing' for r in result['findings']) == (not identified and not alert)
print('OK review, focus, retest, area, form association')
