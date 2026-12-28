"""Offline trace contract plus optional local DOM integration."""
from pathlib import Path
import json
import subprocess
import sys
from unittest.mock import Mock

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from a11y_toolkit import a11yretention as R, a11ytrace as T

page = Mock(url='https://example.test')
page.evaluate.return_value = []
handle = page.evaluate_handle.return_value
handle.evaluate.return_value = [{'status':'cleared', 'replaced':False}]
script = [{'kind':'wait','ms':0}, {'kind':'press','key':'Enter','watch_fields':['city']}]
walk, _ = T._run_script(page, script)
assert 'field_retention' not in walk[0]
assert walk[1]['field_retention'][0]['status'] == 'cleared'
handle.dispose.assert_called_once()
handle.evaluate.side_effect = RuntimeError('lost')
for success, reason in [(True, 'capture_lost'), (False, 'action_failed')]:
    assert R.finish(R.begin(page, script[1]), success)[0]['reason'] == reason
for bad in [None, [], '#city', ['a','a'], ['a,b'], list(range(65))]:
    assert R.finish(R.begin(page, {'watch_fields':bad}), True)[0]['reason'] == 'invalid_watch_fields'
print('Trace integration checks passed')
if '--dom' in sys.argv:
    subprocess.run(['node', 'tests/retention.cjs'], cwd=root, input=R.PROBE, text=True, check=True)
