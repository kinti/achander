"""Offline Playwright experiment. Only synthetic HTML and intercepted responses."""
import sys,json,time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from a11y_toolkit import a11ytrace as trace,a11ytransition as t
from a11y_toolkit.a11ydom import check_browser_launch
HTML="""<!doctype html><html lang="es"><title>Interacción</title>
<label>Ciudad<input id="city" value="Lugo"></label>
<button id="edit" onclick="city.value='Madrid'">Editar</button>
<button id="filter" onclick="city.value=''">Filtrar</button>
<button id="open" aria-expanded="false" aria-controls="panel"
 onclick="this.setAttribute('aria-expanded','true');document.querySelector('#panel').hidden=false">Abrir</button>
<div id="panel" hidden>Datos</div>
<button id="save" onclick="saveCity()">Guardar</button>
<button id="retry" hidden onclick="saveCity()">Reintentar</button>
<div role="status" id="notice"></div>
<script>
async function saveCity(){
 const res=await fetch('/save',{method:'POST'});
 document.querySelector('#retry').hidden=res.ok;
 setTimeout(()=>document.querySelector('#notice').textContent=res.ok?'Guardado':'Error de red',450)
}
</script></html>"""
URL='https://example.test/'
def exercise(browser):
 page=browser.new_page(service_workers='block')
 statuses=[503,200]
 def intercept(route):
  req=route.request
  if req.url==URL and req.resource_type=='document':
   route.fulfill(status=200,content_type='text/html',body=HTML)
  elif req.url==URL+'save' and req.method=='POST' and statuses:
   route.fulfill(status=statuses.pop(0),body='{}',content_type='application/json')
  else:route.abort()
 page.route('**/*',intercept)
 def reset():
  page.goto(URL)
  page.evaluate(trace._COLLECTOR)
 def trial(actions,layout):
  reset()
  if layout=='combined':page.evaluate("document.body.insertAdjacentHTML('beforeend','<aside id=panel></aside>')")
  if layout=='masked':page.evaluate("const p=document.querySelector('#panel');const w=document.createElement('div');w.setAttribute('aria-hidden','true');p.before(w);w.appendChild(p)")
  options=dict(fields=['city'],panel='panel',toggle='open',window_ms=400)
  observer=t.Watch(page,options)
  try:
   for target in actions:page.locator('#'+target).click(timeout=2500)
   result=observer.finish(True,200)
  finally:observer.close()
  return dict(actions=actions,layout='combined' if layout=='masked' else layout,options=options,result=result,baseline='fixture-1')
 order=[trial(['edit','filter'],'isolated'),trial(['filter','edit'],'isolated')]
 comp=[trial(['open'],'isolated'),trial(['open'],'combined')]
 comp2=[trial(['open'],'isolated'),trial(['open'],'masked')]
 reset()
 opts=dict(fields=['city'],notice='notice',retry='retry',endpoint='/save',window_ms=1100)
 steps=[dict(kind='click',selector='#'+key,watch_transition=opts) for key in ['save','retry']]
 walk,_=trace._run_script(page,steps)
 first,last=[s['transition'] for s in walk]
 recovery=t.recovery(first,last)
 o=t.paired(*order,'order')
 c=t.paired(*comp,'composition')
 c2=t.paired(*comp2,'composition')
 checks={'order':o.get('changed')==['fields'],'composition':c.get('changed')==['panel'],
         'composition_masked':c2.get('changed')==['panel'] and comp2[1]['result'].get('panel')=='expanded_excluded',
         'fields':first.get('fields')==['preserved'],'late':first.get('notice')=='late',
         'panel':comp[0]['result'].get('panel')=='consistent',
         'network':first.get('network')=='http_error' and recovery['status']=='response_received'}
 return dict(version=browser.version,checks=checks,order=order,composition=comp,
             failed=first,retry=last,recovery=recovery)
def main():
 from playwright.sync_api import sync_playwright
 result={}
 try:
  check_browser_launch()
  with sync_playwright() as pw:
   for name in ['chromium','firefox','webkit']:
    try:
     b=getattr(pw,name).launch()
     try: result[name]=exercise(b)
     finally:b.close()
    except Exception as exc:result[name]={'unmeasured':type(exc).__name__}
 except Exception as exc:result={'unmeasured':str(exc)}
 file=root/('transition-replay-'+str(time.time_ns())+'.json')
 file.write_text(json.dumps(result,indent=2))
 print(file,result)
 return 0 if len(result)==3 and all(r.get('checks') and all(r['checks'].values()) for r in result.values()) else 1
if __name__=='__main__':sys.exit(main())
