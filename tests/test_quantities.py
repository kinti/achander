"""Opt-in contract for explicit short quantities."""
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from a11y_toolkit import a11yfeedback as F, a11ytrace as T
p=Mock()
opts=dict(target='cost',region='status',facts=True)
assert F.begin(p,dict(watch_feedback=opts)) is p.evaluate_handle.return_value
for v in [1,'true',None,[]]:
    assert F.begin(p,dict(watch_feedback=dict(opts,facts=v))) is False
if '--dom' in sys.argv:
    subprocess.run(['node','tests/quantities.cjs'],cwd=root,text=True,check=True,
                   input=json.dumps([T._COLLECTOR,F.PROBE]))
