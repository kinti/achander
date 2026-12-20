"""Offline regression checks for owner resolution and computed CSS lists."""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11ydom as dom
from a11y_toolkit.a11yaudit import audit_html


def questions(markup, lang='en'):
    return [q for q in audit_html(markup, lang=lang)['questions']
            if q['signal'] == 'redundant_entry']


class FormMotionPrecision(unittest.TestCase):
    def test_owner(self):
        field = '<input autocomplete=email>'
        form = '<form id=f>' + field + '</form>'
        self.assertFalse(questions(field + form))
        self.assertTrue(questions('<input form=f autocomplete=email>' + form))
        self.assertTrue(questions(form + '<input form=f autocomplete=email>'))
        self.assertFalse(questions('<div id=f></div>' + form + '<input form=f autocomplete=email>'))
        for attr in ('form=other', 'readonly', 'disabled', 'hidden', 'type=hidden', 'type=radio'):
            self.assertFalse(questions('<form>' + field + '<input autocomplete=email ' + attr
                                       + '></form><form id=other></form>'), attr)

    def test_scopes_and_questions(self):
        first = '<textarea autocomplete="section-a  shipping street-address"></textarea>'
        second = '<input autocomplete="SECTION-A shipping street-address">'
        self.assertFalse(questions('<form>' + first + second.replace('SECTION-A', 'section-b') + '</form>'))
        page = ('<form>' + first + second + '</form>') * 7
        ids = [q['question_id'] for q in questions(page)]
        self.assertEqual(len(set(ids)), 5)
        self.assertEqual(ids, [q['question_id'] for q in questions(page, 'es')])
        self.assertEqual(audit_html(page)['redundant_questions_truncated'], 2)
        self.assertEqual(audit_html(page)['score'], audit_html(page.replace('SECTION-A', 'section-b'))['score'])

    @unittest.skipUnless(shutil.which('node'), 'requires Node')
    def test_lists(self):
        script = dom._JS_LOOP_STATE + r"""
        const assert = require('node:assert/strict');
        const state = (animationName, animationIterationCount, animationDuration, animationPlayState) =>
          loopState({animationName, animationIterationCount, animationDuration, animationPlayState});
        assert.equal(state('a, b', '1, infinite', '1s'), 'running');
        assert.equal(state('a, b', 'infinite, 1', '1s', 'paused, running'), 'paused');
        assert.equal(state('a, b', 'infinite, 1', '150ms, 1s'), null);
        assert.equal(state('a, b', 'infinite', '0s, 151ms'), 'running');
        assert.equal(state('none, b', 'infinite, 1', '1s'), null);
        assert.equal(state('"a,b"', '1, infinite', '1s'), null);
        """
        subprocess.run(['node'], input=script, text=True, check=True)
        subprocess.run(['node', '--check'], input=dom._JS, text=True, check=True)

    @unittest.skipUnless(shutil.which('node'), 'requires Node')
    def test_reduced_motion_preserves_repeated_elements(self):
        script = """
        const assert = require('node:assert/strict');
        const nodes = Array.from({length: 45}, () => ({tagName:'DIV', id:''}));
        const document = {querySelectorAll: selector => selector === '*' ? nodes : []};
        const getComputedStyle = el => ({animationName:'spin, pulse',
          animationIterationCount:'1, infinite', animationDuration:'1s',
          animationPlayState: el === nodes[0] ? 'running, paused' : 'running'});
        const probe = """ + dom._JS_RM + """;
        const results = Object.values(probe().anims);
        assert.equal(results.length, 45);
        assert.equal(results.filter(x => x.paused).length, 1);
        """
        subprocess.run(['node'], input=script, text=True, check=True)

    def test_review_score(self):
        page = dict(lang='en', title='Page', main=True, headings=[dict(lvl=1, text='Page')])
        before = dom.audit_dom(page)
        after = dom.audit_dom(dict(page, loopingAnims=31))
        self.assertEqual(before['score'] - after['score'], 2)
        self.assertTrue(any(f['signal'] == 'motion_moving' and '31' in f['issue']
                            for f in after['findings']))


if __name__ == '__main__':
    unittest.main()
