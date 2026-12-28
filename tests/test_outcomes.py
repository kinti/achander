from pathlib import Path
from unittest.mock import Mock
import sys
import json
import subprocess
from copy import deepcopy
root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from a11y_toolkit import a11youtcomes as O, a11ytrace as T

config = dict(goal='complete',notice='msg',window_ms=1500,min_ms=1000)
def simulate(bad, actions):
    p = Mock(url='https://example.test')
    handles = [Mock() for _ in range(3)]
    p.evaluate_handle.side_effect=handles
    handles[0].evaluate.return_value=dict(goal='reached',notice='expired' if bad else 'ongoing',
        shortest_ms=150 if bad else None,ongoing_ms=None if bad else 1410)
    handles[1].evaluate.return_value=[{'status':'cleared' if bad else 'still_populated'}]
    handles[2].evaluate.return_value='lost' if bad else 'moved'
    p.evaluate.return_value=[]
    seq=deepcopy(actions)
    seq[-1].update(observe_task=config,watch_fields=['city'],watch_focus=True)
    steps,_=T._run_script(p,seq)
    p.wait_for_timeout.assert_called_with(1500)
    for h in handles:
        h.dispose.assert_called_once()
    return dict(url=p.url,steps=steps)

keys=[dict(kind='press',key=k) for k in ('Tab','Tab','Enter')]
mouse=[dict(kind='click',selector='#go')]
bad=simulate(True,keys)
good=simulate(False,keys)
click=simulate(False,mouse)
assert O.cost(good,click)['ratio']==3
assert O.cost(good,good)['status']=='unknown'
assert O.verify(bad,good)['status']=='resolved'
assert O.verify(good,bad)['status']=='remaining'
assert O.verify(bad,click)['status']=='unknown'
assert bad['steps'][-1]['task_observation']['combined_review']
for k,v in [('goal','not_reached'),('notice','unseen'),('ongoing_ms',800)]:
    altered=deepcopy(good)
    altered['steps'][-1]['task_observation'][k]=v
    assert O.verify(bad,altered)['status']=='unknown'
for opt in ({}, {'goal':'#id'}, {'goal':'a','window_ms':-1}):
    assert O.begin(Mock(),{'observe_task':opt})==({},None)
print('Synthetic trace tests',O.cost(good,click),O.verify(bad,good))
if '--dom' in sys.argv:
    subprocess.run(['node','tests/outcomes.cjs'],cwd=root,input=O.PROBE,text=True,check=True)
