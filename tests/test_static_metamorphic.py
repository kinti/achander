"""Static count, evidence, reference order and role invariants (offline)."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11yaudit import MAX_EXAMPLES, MAX_PATHS, audit_html, incomplete_measurement


def findings(body, lang='en'):
    html = f'<html lang="{lang}"><title>Fixture</title><body>{body}</body></html>'
    return {f['signal']: f for f in audit_html(html, lang=lang)['findings']}


unit = """
<a href="#missing">Skip to main content</a><p style="line-height:1.2 !important">Hi</p>
<select autofocus onfocus="window.open('/help')" onchange="location=this.value"><option>a</option></select>
<div popover></div><div popovertarget="xx"></div><button>\ue000</button>
<input type=password onpaste="return false"><div hidden role=status></div>
<div role=heading aria-level=7>Hi</div><button><input></button>
<button commandfor="bad" command="close">Close</button><script>if(event.key==="s"){}</script>
<div role=checkbox aria-foo="1"></div><img alt="" tabindex="0">
<button aria-sort="ascending">Go</button><a onclick="x()">Go</a>
<h2 role=button>Hi</h2><p>• abc<br>• def</p><nav><main></main></nav>
<div lang=en xml:lang=es role=alert aria-live=polite></div><dialog open></dialog>
"""
signals = """popover_no_role popover_target_bad icon_font_name paste_block live_region_hidden
aria_level_gt6 nested_interactive presentational_children_focusable invoker_command_bad
char_shortcut role_required_attr aria_attr_unknown decorative_exposed aria_attr_not_permitted
a_no_href heading_role_removed fake_list nested_main alert_polite lang_xml_mismatch
dialog_unnamed skip_broken text_spacing_important select_auto_focus select_auto_focus_input""".split()
for lang in ('es', 'en'):
    for n in (1, 6, 9, 17):
        hits = findings(unit * n, lang)
        for signal in signals:
            hit = hits[signal]
            assert hit['count'] == n, (lang, signal, n, hit)
            assert len(hit.get('examples', [])) <= MAX_EXAMPLES
            assert len(hit.get('paths', [])) <= MAX_PATHS

    for key in ('menu-pub', 'renamed'):
        for attrs in ('popover="auto" aria-label="Menu"', 'aria-label="Menu" role="navigation" popover'):
            assert 'popover_no_role' not in findings(f'<nav id="{key}" {attrs}></nav>', lang)
        trigger = f'<button commandfor="{key}" command="close">Close</button>'
        target = f'<dialog id="{key}" open aria-label="Panel"></dialog>'
        bad = '<button commandfor="missing" command="close">Close</button>'
        for body in (target + trigger * 12, trigger * 12 + target):
            assert 'invoker_command_bad' not in findings(body, lang)
            assert findings(body + bad, lang)['invoker_command_bad']['count'] == 1
        assert findings(target + '<dialog open aria-label="Panel"></dialog>' * 12
                        + '<dialog open></dialog>', lang)['dialog_unnamed']['count'] == 1

    assert 'popover_no_role' not in findings('<div popover role="unknown note"></div>', lang)
    hits = findings('<span popover role="generic"></span><div hidden role="status"></div>'
                    '<video src="v.mp4"><track kind="captions" src="v.vtt"></video>', lang)
    for signal in ('popover_no_role', 'live_region_hidden', 'audio_desc_missing'):
        assert hits[signal]['requires_review'] is True
for fragment, key, cap in [('<button aria-label="Save">Save</button>', 'label_in_name', 200),
                           ('<div aria-label="Text"></div>', 'aria_name_prohibited', 400)]:
    assert not incomplete_measurement(audit_html(fragment * cap))
    report = audit_html(fragment * (cap + 3))
    assert incomplete_measurement(report) and report['omitted_candidates'] == {key: 3}
print('Static metamorphic checks passed', len(signals))
