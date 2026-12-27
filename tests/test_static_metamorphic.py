"""Static count, evidence, reference order and role invariants (offline)."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11ylocate import locate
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


# A reference can use the author's name even without descendant text.
for source, named in (
    ('<a id="src" href="/" aria-label="Home"></a>', True),
    ('<a id="src" href="" aria-label="Home"></a>', True),
    ('<h2 id="src" aria-label="Results"></h2>', True),
    ('<div role="heading" aria-level="2" id="src" aria-label="Results"></div>', True),
    ('<map name="m"><area id="src" href="/" alt="Home"></map>', True),
    ('<h2 id="src" aria-label="  "></h2>', False),
    ('<span id="src"></span><h2 id="src" aria-label="Later"></h2>', False),
    ('<h2 id="src" role="generic" aria-label="Ignored"></h2>', False),
):
    control = '<button aria-labelledby="src"></button>'
    for markup in (source + control, control + source):
        assert ('ctrl_name' not in findings(markup)) == named, markup


# Each assertion checks one outcome, including negative controls.
for tag in ('a href="/"', 'span role="button" tabindex="0"', 'button'):
    end = tag.split()[0]
    disabled = end == 'button'
    shell = '<' + tag + ' disabled>{}</' + end + '>'
    assert ('ctrl_name' in findings(shell.format(''))) == (not disabled)
    assert locate(shell.format('Save'), 'Save')['found'] == (not disabled)
for tag in ('button', 'input', 'textarea', 'select', 'a href="/"', 'span role="button"'):
    for idx in ('0', '-1'):
        fragment = '<' + tag + ' disabled aria-hidden="true" tabindex="' + idx + '">'
        expected = idx == '0' and tag.startswith(('a ', 'span '))
        assert ('aria_hidden_focusable' in findings(fragment)) == expected, fragment
for alt in ('', 'Example'):
    graphic = '<span role="img" alt="' + alt + '"></span>'
    assert 'img_no_alt' in findings(graphic)
    assert 'img_no_alt' not in findings('<img alt="' + alt + '">')
assert not locate('<span role="img" alt="Example"></span>', 'Example')['found']
for title in ('Save', '  '):
    for hidden in ('', ' hidden'):
        html = '<button><span role="img" title="' + title + '"' + hidden + '></span></button>'
        named = bool(title.strip() and not hidden)
        assert ('ctrl_name' not in findings(html)) == named
        assert locate(html, 'Save', role='button')['found'] == named

# HTML disabled fieldsets exempt only descendants of their first legend child.
# Both ACT rules depend on sequential focus, not simply on a tabindex attribute.
focus_cases = (
    ('<fieldset disabled><input></fieldset>', False),
    ('<fieldset disabled><button tabindex="0">Go</button></fieldset>', False),
    ('<fieldset disabled><select></select></fieldset>', False),
    ('<fieldset disabled><textarea></textarea></fieldset>', False),
    ('<fieldset disabled><legend><span><input></span></legend></fieldset>', True),
    ('<fieldset disabled><legend>A</legend><legend><input></legend></fieldset>', False),
    ('<fieldset disabled><div><legend><input></legend></div></fieldset>', False),
    ('<fieldset disabled><legend><input disabled></legend></fieldset>', False),
    ('<fieldset disabled><fieldset disabled><legend><input></legend></fieldset></fieldset>', False),
    ('<fieldset disabled><legend><fieldset disabled><input></fieldset></legend></fieldset>', False),
    ('<fieldset disabled><legend><fieldset><input></fieldset></legend></fieldset>', True),
    ('<fieldset disabled><a href="/">Go</a></fieldset>', True),
    ('<fieldset disabled><span tabindex="0"></span></fieldset>', True),
    ('<fieldset disabled><input></fieldset><input>', True),
    ('<input type="HIDDEN" tabindex="0">', False),
    ('<input type="text" tabindex="-1">', False),
    ('<summary>Orphan</summary>', False),
    ('<details open><summary tabindex="-1">A</summary><summary>B</summary></details>', False),
    ('<details open><summary>A</summary></details>', True),
    ('<summary tabindex="0">Explicit</summary>', True),
    ('<details open><div><summary>Nested</summary></div></details>', False),
)
for body, focusable in focus_cases:
    for attr, signal in (('aria-hidden="true"', 'aria_hidden_focusable'),
                         ('role="img" aria-label="Map"', 'presentational_children_focusable')):
        assert (signal in findings(f'<div {attr}>{body}</div>')) == focusable, (signal, body)
print('Static metamorphic checks passed', len(signals))
