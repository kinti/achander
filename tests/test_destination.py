"""Offline route transport and DOM identity scenarios."""
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from a11y_toolkit.a11youtcomes import ROUTE, route

for end in ('reached', 'repeated', 'different_modal_scope', 'unknown', 'limit'):
    page = Mock(url='https://example.test')
    handle = page.evaluate_handle.return_value
    handle.evaluate.side_effect = [{'status':'pending'}]*2 + [
        {'status': 'pending' if end == 'limit' else end}]
    result = route(page, 'finish', 'Shift+Tab', limit=2)
    assert result['status']==end and page.keyboard.press.call_count==2
    page.keyboard.press.assert_called_with('Shift+Tab')
    handle.dispose.assert_called_once()
page = Mock(url='https://example.test')
page.evaluate_handle.return_value.evaluate.side_effect = RuntimeError('private')
assert route(page,'finish')['reason']=='capture_lost'
page.keyboard.press.assert_not_called()
for name in ['#a','#id, input','',None]:
    try:
        route(page,name)
    except ValueError:
        continue
    raise AssertionError(name)
print('Transport checks passed')
if '--dom' in sys.argv:
    subprocess.run(['node','tests/destination.cjs'],cwd=root,input=ROUTE,text=True,check=True)
