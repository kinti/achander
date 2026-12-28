import json,sys,subprocess
from pathlib import Path
from unittest.mock import Mock,call
from types import SimpleNamespace
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from a11y_toolkit import a11ytransition as t,a11ytrace as trace
opts=dict(endpoint='/save',fields=['city'],retry='go',notice='msg',window_ms=700)
for bad in [None,{},dict(toggle='a'),dict(fields=['a','a']),dict(fields=['a,b']),dict(fields=['a'],window_ms=True),dict(opts,endpoint='https://invalid/')]:
 assert not t.valid(bad)
def step(mode):
 page=Mock(url='https://example.test/shop')
 page.evaluate.return_value=[]
 h=page.evaluate_handle.return_value
 h.evaluate.side_effect=[None,dict(fields=['preserved'],retry='available',notice='late')]
 callbacks={}
 page.on.side_effect=lambda name,func:callbacks.update({name:func})
 def send(key):
  req=SimpleNamespace(url='https://example.test/save?private=secret',resource_type='fetch')
  if mode=='other':req.url='https://else.test/save'
  if mode=='path':req.url='https://example.test/other'
  if mode=='failed_action':raise RuntimeError('action')
  callbacks['request'](req)
  if mode=='double':callbacks['request'](req)
  if mode=='timeout':return
  if mode=='disconnect':callbacks['requestfailed'](req)
  else:callbacks['response'](SimpleNamespace(request=req,status=503 if mode=='http' else 200))
 page.keyboard.press.side_effect=send
 walk,_=trace._run_script(page,[dict(kind='press',key='Enter',watch_transition=opts),dict(kind='wait',ms=0)])
 assert 'transition' not in walk[1] and 'secret' not in str(walk)
 assert page.remove_listener.call_count==3
 h.dispose.assert_called_once()
 if mode!='failed_action':assert page.wait_for_timeout.call_args_list[:2]==[call(200),call(500)]
 return walk[0]['transition']
expected=dict(http='http_error',disconnect='transport_error',good='http_success',double='ambiguous',timeout='pending',other='unobserved',path='unobserved')
results={k:step(k) for k in expected}
for k,v in expected.items():assert results[k]['network']==v
assert step('failed_action')['status']=='unknown'
assert t.recovery(results['http'],results['good'])['status']=='response_received'
assert t.recovery(results['disconnect'],results['http'])['reason']=='repeated_error'
assert t.recovery(results['double'],results['good'])['status']=='unknown'
assert t.recovery(dict(results['http'],retry='blocked'),results['good'])['reason']=='retry_unavailable'
trial=dict(actions=['edit','filter'],layout='isolated',baseline='sample1',options=opts,result=results['good'])
reverse=dict(trial,actions=['filter','edit'],result=dict(results['good'],fields=['cleared']))
assert t.paired(trial,reverse,'order')['changed']==['fields']
assert t.paired(trial,dict(reverse,baseline='different'),'order')['status']=='unknown'
assert t.paired(trial,dict(reverse,actions=['filter']),'order')['status']=='unknown'
assert t.paired(trial,dict(reverse,result=trial['result']),'order')['status']=='same_observations'
assert t.paired(trial,dict(trial,layout='combined',result=dict(trial['result'],retry='blocked')),'composition')['changed']==['retry']
assert t.paired(trial,dict(trial,layout='combined',result=results['timeout']),'composition')['status']=='unknown'
print('Trace, listener cleanup, network, recovery and trial comparisons OK')
if '--dom' in sys.argv:
 out=subprocess.check_output(['node','tests/transition.cjs'],cwd=root,text=True,input=t.PROBE)
 assert len(json.loads(out))==30
 print('30 DOM checks OK')
 timed=subprocess.check_output(['node','tests/transition_timed.cjs'],cwd=root,text=True,input=t.PROBE)
 assert len(json.loads(timed))==4
 print(timed)
