"""Opt-in checks of explicit task promises in scripted traces."""

PROBE = r"""o => {
 const unknown = reason => ({result:'unknown',reason});
 const norm = s => String(s || '').trim().replace(/\s+/g,' ');
 const ids=[o.message,o.target,o.ready];
 if(!ids.every(x=>typeof x==='string' && norm(x)) || new Set(ids).size!==3 ||
    typeof o.text!=='string' || !norm(o.text) ||
    !['saved','available','completed'].includes(o.kind)) return unknown('configuration');
 const nodes=Array.from(document.querySelectorAll('[id]'));
 const groups=ids.map(id=>nodes.filter(n=>n.id===id));
 if(groups.some(g=>g.length>1)) return unknown('duplicate');
 const [m,t,r]=groups.map(g=>g[0]);
 function shown(n){
   for(let p=n;p;p=p.parentElement){
     const s=getComputedStyle(p);
     if(p.hidden || s.display==='none' || s.visibility!=='visible' || s.opacity==='0') return false;
   }
   return !!n;
 }
 const field = t && (t.matches('textarea') || (t.matches('input') && t.type==='text'))
   && typeof o.expected==='string' && !!norm(o.expected);
 if([m,t,r].some(n=>n?.closest('[aria-busy="true" i]'))) return unknown('busy');
 const matches=shown(m) && norm(m.innerText ?? m.textContent)===norm(o.text);
 if(o.phase==='before'){
   if(matches) return unknown('stale');
   if(o.kind==='saved' && !(field && shown(t) && t.value===o.expected)) return unknown('baseline');
   return {result:'armed'};
 }
 if(o.phase==='claim') return matches ? {result:'observed'} : unknown('message');
 if(o.phase==='gate') return shown(r) ? unknown('stale-ready') : {result:'waiting'};
 if(o.phase!=='verify' || !shown(r) || !shown(t)) return unknown('not-ready');
 const verdict=(ok,reason)=>({result:ok?'consistent':'review',reason});
 if(o.kind==='saved') return field ? verdict(t.value===o.expected,'value-match-after-reopen') : unknown('field');
 if(o.kind==='completed'){
   const state=t.getAttribute('data-state');
   return ['pending','completed'].includes(state) ? verdict(state==='completed',state) : unknown('state');
 }
 if(!t.matches('button,input,select,textarea') || t.type==='hidden') return unknown('control');
 if(t.matches(':disabled') || t.closest('[inert]')) return verdict(false,'disabled-or-inert');
 if(t.closest('[aria-disabled="true" i]')) return unknown('aria-only');
 return verdict(true,'native-enabled');
}"""


def sample(page, options, phase):
    try:
        return page.evaluate(PROBE, dict(options, phase=phase))
    except Exception:  # navigation or unavailable execution context
        return {'result': 'unknown', 'reason': 'context'}
