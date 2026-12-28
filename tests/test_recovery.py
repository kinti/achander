"""Experimental trace signals. Run with --dom for the local DOM checks."""
import sys
import subprocess
from pathlib import Path
from unittest.mock import Mock

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from a11y_toolkit import a11yretention as r, a11ytrace as t

rows = [{'status': s} for s in ['cleared']*11 + ['still_populated']*3 +
        ['not_applicable', 'unknown']]
assert r.summarize(rows) == dict(cleared=11, measurable_populated=14,
    initially_empty=1, unknown=1, cleared_percent=78.6)
assert r.summarize(rows[-2:])['cleared_percent'] is None
page = Mock(url='https://example.test')
page.evaluate.return_value = []
fields, focus = Mock(), Mock()
fields.evaluate.return_value = rows
focus.evaluate.return_value = 'removed_without_target'
page.evaluate_handle.side_effect = [fields, focus]
action = dict(kind='press', key='Enter', watch_fields=['f%d'%i for i in range(16)], watch_focus=True)
steps, _ = t._run_script(page, [action, dict(kind='wait', ms=0)])
assert steps[0]['field_loss'] == r.summarize(rows)
assert steps[0]['focus_transition'] == 'removed_without_target'
assert 'focus_transition' not in steps[1] and 'field_loss' not in steps[1]
focus.dispose.assert_called_once()
assert r.focus_finish(None, True) == 'unknown'
assert r.focus_finish(focus, False) == 'unknown'
focus.evaluate.side_effect = RuntimeError('navigation')
assert r.focus_finish(focus, True) == 'unknown'
print('Trace checks OK', steps[0]['field_loss'])
if '--dom' in sys.argv:
    subprocess.run(['node','tests/recovery.cjs'],cwd=root,input=r.FOCUS_PROBE,text=True,check=True)
