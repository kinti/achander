"""F40–F47. Run offline. Browser assertions also run in the CI Chromium job."""
import shutil
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11ydom as dom
from a11y_toolkit.a11yaudit import audit_html
from a11y_toolkit.a11ylocate import locate


class DynamicPrecision(unittest.TestCase):
    def test_graphic_labels(self):
        for graphic in ('<span role="img" aria-label="Email"></span>',
                        '<span role="img" aria-labelledby="n"></span>',
                        '<img src="a.png" aria-labelledby="n">'):
            for tag, role in (('<label>{}</label><input id="f">', 'input:text'),
                              ('<label>{}<input></label>', 'input:text'),
                              ('<div role="checkbox" aria-checked="false">{}</div>', 'checkbox')):
                if 'id="f"' in tag:
                    tag = tag.replace('<label>', '<label for="f">')
                for hidden in (True, False):
                    body = tag.format('<span hidden>' + graphic + '</span>' if hidden else graphic)
                    for html in (body + '<b id="n">Email</b>', '<b id="n">Email</b>' + body):
                        with self.subTest(html=html):
                            signals = {f['signal'] for f in audit_html(html)['findings']}
                            self.assertEqual('field_label' in signals, hidden)
                            self.assertEqual(locate(html, 'Email', role=role)['found'], not hidden)

    def test_non_native_alt(self):
        html = '<label><span role="img" alt="Email"></span><input></label>'
        self.assertIn('field_label', {f['signal'] for f in audit_html(html)['findings']})

    def test_graphic_required_indicator(self):
        html = ('<label for="n">Name <span role="img" aria-labelledby="mark"></span></label>'
                '<input id="n" required><span id="mark">Required</span>')
        self.assertNotIn('required_no_indication', {f['signal'] for f in audit_html(html)['findings']})

    def test_incomplete_measurement(self):
        from a11y_toolkit.a11yaudit import completed_report_pages
        for missing, touched, status in [(1, [{}], 'incomplete'), (0, [], 'untested'),
                                         (0, [{}], 'measured')]:
            page = Mock(url='https://example.test')
            page.evaluate.side_effect = [{'checked': 0, 'failures': []}, touched,
                                         {'missing': missing, 'forms': [], 'formCount': 1}]
            close = Mock()
            with patch.object(dom, '_get_browser'), patch.object(dom, '_load_page'), \
                    patch.object(dom, '_pooled_page', return_value=(page, close)):
                result = dom.audit_forms(page.url)
            close.assert_called_once()
            self.assertEqual(result['measurement_status'], status)
            self.assertEqual(bool(completed_report_pages(result)[1]), status != 'measured')

    @unittest.skipUnless(shutil.which('node'), 'requires Node for isolated JS checks')
    def test_form_probes(self):
        probes = [dom._JS_FORM_PRE, dom._JS_FORM_FILL, dom._JS_FORM_STATE, dom._JS_FORM_BLUR,
                  dom._JS, dom._JS_HOVER, dom._JS_LABEL_FOCUS]
        script = 'const [before, fill, after] = [' + ',\n'.join(probes) + '];\n'
        script += r"""
const assert = require('node:assert/strict');
global.getComputedStyle = () => ({visibility:'visible'});
global.document = {forms:[], querySelectorAll: q => q === 'form' ? document.forms :
  q.startsWith('input') ? document.forms.flatMap(f => f.elements) : []};
function trial(attr, old, next, invalid, hidden=false, remove=false) {
  const node = {innerText:old, getClientRects:()=>hidden ? [] : [1], matches:()=>true};
  const f = {noValidate:true, id:'form', requestSubmit(){}, elements:[]};
  const field = () => ({form:f, isConnected:true, type:'email', name:'same', closest:()=>null,
    getRootNode:()=>({getElementById:()=>node}), matches:q=>q.startsWith('input'),
    getAttribute:()=>null, hasAttribute:()=>false, dispatchEvent(){}});
  const first = field(), second = field();
  first.getAttribute = key => key === attr ? 'msg' : null;
  f.elements = [first, second];
  document.forms = [f];
  const snapshot = before();
  assert.equal(fill(snapshot).length, 2);
  first.getAttribute = key => key === attr ? 'msg' : key === 'aria-invalid' ? invalid : null;
  node.innerText = next;
  if (remove) first.isConnected = false;
  return after(snapshot);
}
const desc='aria-describedby', err='aria-errormessage';
assert.equal(trial(desc,'Error obligatorio','Error','true').forms[0].identified,1);
assert.equal(trial(desc,'Help','Help','true').forms[0].identified,0);
assert.equal(trial(err,'','Error','true').forms[0].identified,1);
assert.equal(trial(err,'','Error','false').forms[0].identified,0);
assert.equal(trial(err,'','Error','true',true).forms[0].identified,0);
assert.equal(trial(err,'','Error','true',false,true).missing,1);
"""
        subprocess.run(['node'], input=script, text=True, check=True, timeout=30)

    @unittest.skipUnless(shutil.which('node'), 'requires Node for isolated JS checks')
    def test_flat_tree_helpers(self):
        # Exercise the actual closures with a projected child and a conflicting light parent.
        code = dom._JS
        start = code.index('const parseCol =')
        helpers = code[start:code.index('const fails =', start)]
        start = code.index('const activeEl =')
        helpers += code[start:code.index('const sigOf =', start)]
        script = helpers + r"""
const assert = require('node:assert/strict');
const leaf = {}, host = {shadowRoot:{activeElement:{shadowRoot:{activeElement:leaf}}}};
const document = {activeElement:host};
assert.equal(activeEl(), leaf);
const getComputedStyle = node => node;
const black = {backgroundColor:'rgb(0,0,0)'}, white = {backgroundColor:'rgb(255,255,255)'};
const slot = {parentElement:black, backgroundColor:'rgba(0,0,0,0)'};
const child = {assignedSlot:slot, parentElement:white, backgroundColor:'rgba(0,0,0,0)'};
assert.equal(bgOf(child).r, 0);
const fg = parseCol(white.backgroundColor);
assert.equal(ratioOf(fg,bgOf(child)),21);
assert.equal(ratioOf(bgOf(child),fg),21);
slot.backgroundColor='rgba(255,255,255,0.5)';
assert.equal(bgOf(child).r,128);
slot.backgroundImage='linear-gradient(black, white)';
assert.equal(bgOf(child).image,true);
child.backgroundColor='rgb(255,255,255)';
assert.equal(ratioOf(fg,bgOf(child)),1);
"""
        subprocess.run(['node'], input=script, text=True, check=True, timeout=30)

    def test_rendered(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest('Playwright unavailable')
        with sync_playwright() as pw:
            import os
            engine = os.environ.get('A11Y_REQUIRED_BROWSER', 'chromium')
            if not Path(getattr(pw, engine).executable_path).exists():
                if 'A11Y_REQUIRED_BROWSER' in os.environ:
                    raise RuntimeError(f'Missing required browser: {engine}')
                self.skipTest('Chromium unavailable')
            from a11y_toolkit.a11ydom import _guarded_launch
            browser = _guarded_launch(getattr(pw, engine))
            try:
                page = browser.new_page()
                for content, expected in [('<span inert>Save</span>', 1),
                                          ('<span inert><img alt="Save"></span>', 1),
                                          ('<span inert>Icon</span>Save', 0),
                                          ('<img alt="Save">', 0)]:
                    with self.subTest(content=content):
                        page.set_content(f'<button>{content}</button>')
                        self.assertEqual(page.evaluate('() => (' + dom._JS + ')(10, []).unnamedTotal'), expected)
                page.set_content("""<form id="f" novalidate onsubmit="event.preventDefault();
                  email.setAttribute('aria-invalid','true'); msg.hidden=false">
                  <button>Send</button></form>
                  <input id="email" type="email" form="f" aria-errormessage="msg">
                  <span hidden id="msg">Error</span>""")
                pre = page.evaluate_handle(dom._JS_FORM_PRE)
                self.assertEqual(len(page.evaluate(dom._JS_FORM_FILL, pre)), 1)
                self.assertEqual(page.evaluate(dom._JS_FORM_STATE, pre)['forms'][0]['identified'], 1)
                page.set_content("""<div id="host"><span style="color:white">Light</span></div>
                  <script>document.getElementById('host').attachShadow({mode:'open'}).innerHTML =
                  '<div style="background:black"><slot></slot><button>Go</button></div>';</script>""")
                self.assertEqual(dom._programmatic_targets(page, 8), (0, False))
                page.locator('button').focus()
                data = page.evaluate('() => (' + dom._JS + ')(10, [])')
                self.assertEqual(data['contrastTotal'], 0)
                page.locator('span').evaluate("el => el.style.color = 'black'")
                self.assertGreater(page.evaluate('() => (' + dom._JS + ')(10, []).contrastTotal'), 0)
                self.assertTrue(page.locator('button').evaluate('el => el.getRootNode().activeElement === el'))
                page.locator('button').evaluate('el => el.tabIndex = -1')
                self.assertEqual(dom._programmatic_targets(page, 8)[0], 1)
            finally:
                browser.close()

    def test_text_spacing(self):
        # 1.4.12 probe: the WCAG overrides (line-height 1.5, letter-spacing
        # .12em, word-spacing .16em, paragraph spacing 2em) are injected and
        # ONLY NEW breakage counts. Fixtures use monospace so the base
        # metrics are deterministic on every channel.
        try:
            import playwright  # noqa: F401
        except ImportError:
            self.skipTest('Playwright unavailable')
        from a11y_toolkit.a11ydom import audit_reflow
        base = ('<!DOCTYPE html><html lang="en"><head><title>t</title></head>'
                '<body><main><h1>Probe</h1>{}</main></body></html>')
        # control: fluid layout survives the overrides without new breakage
        control = base.format('<p>Regular flowing text that reflows freely '
                              'inside a simple fluid container.</p>')
        # clip: monospace 30 chars = 216px inside a 220px hidden-overflow box;
        # +0.12em per glyph pushes it past the box ONLY after injection
        clip = base.format('<div class="box" style="width:220px;height:40px;'
                           'overflow:hidden"><span style="font:12px monospace;'
                           'white-space:nowrap">abcdefghijklmnopqrstuvwxyz0123</span></div>')
        # overlap: two nowrap monospace spans, the first ends at 180px base
        # (24 x 7.2px) and #b starts at 180px; letter-spacing widens #a into
        # #b ONLY after injection
        overlap = base.format(
            '<span id="a" style="position:absolute;top:0;left:0;font:12px monospace;'
            'white-space:nowrap">abcdefghijklmnopqrstuvwx</span>'
            '<span id="b" style="position:absolute;top:0;left:180px;font:12px monospace;'
            'white-space:nowrap">0123456789AB</span>')
        # pre-existing: #a is longer, blocks overlap at base too; the diff
        # methodology must stay silent about OLD breakage
        pre = base.format(
            '<span id="a" style="position:absolute;top:0;left:0;font:12px monospace;'
            'white-space:nowrap">abcdefghijklmnopqrstuvwxyz</span>'
            '<span id="b" style="position:absolute;top:0;left:180px;font:12px monospace;'
            'white-space:nowrap">0123456789AB</span>')
        import os
        for html, expect_clip, expect_overlap in (
                (control, 0, 0), (clip, 1, 0),
                (overlap, 0, 1), (pre, 0, 0)):
            from urllib.parse import quote
            url = 'data:text/html;charset=utf-8,' + quote(html)
            r = audit_reflow(url, mode='text-spacing', timeout=20)
            self.assertNotIn('error', r, r)
            self.assertEqual(r['mode'], 'text-spacing')
            sigs = {f['signal']: f['count'] for f in r.get('findings', [])}
            self.assertEqual(sigs.get('text_spacing_clip', 0), expect_clip,
                             (expect_clip, sigs))
            self.assertEqual(sigs.get('text_spacing_overlap', 0), expect_overlap,
                             (expect_overlap, sigs))
            self.assertGreaterEqual(r.get('measurements', {}).get('blocks_scanned', 0), 2)


if __name__ == '__main__':
    unittest.main()
