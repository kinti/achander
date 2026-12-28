import sys
import subprocess
from pathlib import Path
from unittest.mock import Mock
root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from a11y_toolkit import a11yclaims as C, a11ytrace as T
page = Mock(url='https://example.test')
results = dict(before='armed',claim='observed',gate='waiting',verify='review')
page.evaluate.side_effect=lambda js,*args: dict(result=results[args[0]['phase']]) if js==C.PROBE else []
press=dict(kind='press',key='Enter')
start=dict(press,watch_claim=dict(kind='saved',target='city',ready='loaded',message='msg',text='Guardado',expected='Lugo'))
end=dict(press,verify_claim=True)
walk,_=T._run_script(page,[press,start,end,end])
assert 'claim_check' not in walk[0] and 'Lugo' not in str(walk)
assert walk[2]['claim_check']['source_step']==2 and walk[2]['claim_check']['result']=='review'
assert walk[3]['claim_check']['reason']=='unpaired'
walk,_=T._run_script(page,[start,None,end])
assert walk[1]['claim_check']['reason']=='interrupted' and walk[2]['claim_check']['reason']=='unpaired'
print('Trace integration OK')
if '--dom' in sys.argv:
    subprocess.run(['node','tests/claims.cjs'],cwd=root,input=C.PROBE,text=True,check=True)
