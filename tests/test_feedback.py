"""Integration with the existing trace collector and opt-in per-step capture."""
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock
root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from a11y_toolkit import a11yfeedback as F, a11ytrace as T

page = Mock(url='https://example.test')
page.evaluate.return_value = []
handle = page.evaluate_handle.return_value
handle.evaluate.return_value = {'status':'review_no_update'}
step = dict(kind='press', key='Enter',watch_feedback=dict(target='price',region='notice'))
walk,_ = T._run_script(page,[step,dict(kind='wait',ms=0)])
assert walk[0]['feedback']['status']=='review_no_update' and 'feedback' not in walk[1]
handle.dispose.assert_called_once()
assert F.finish(handle,False)['reason']=='action_failed'
handle.evaluate.side_effect=RuntimeError('navigation')
assert F.finish(handle,True)['status']=='unknown'
for v in [None,{},dict(target='a,b',region='b'),dict(target='ok')]:
    assert F.begin(page,{'watch_feedback':v}) is False
print('Trace integration OK')
if '--dom' in sys.argv:
    subprocess.run(['node','tests/feedback.cjs'],cwd=root,text=True,check=True,
        input=json.dumps([T._COLLECTOR,F.PROBE]))
