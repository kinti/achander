"""Experimental, opt-in observations of task completion and transient notices."""

# Observe DOM exposure, not speech, attention or pixel visibility.
PROBE = r"""({notice, goal}) => {
 const state = id => {
   if (!id) return false;
   const nodes=document.querySelectorAll('#'+id);
   if(nodes.length>1) return null;
   const el=nodes[0];
   if(!el || !el.textContent.trim()) return false;
   for(let p=el;p;p=p.parentElement){
     if(p.hidden) return false;
     const s=getComputedStyle(p);
     if(s.display==='none'||s.visibility==='hidden'||s.visibility==='collapse'||s.opacity==='0')return false;
   }
   return true;
 };
 const initial=state(goal);
 let open=null, invalid=false, count=0, shortest=null;
 function sample(){
   const seen=state(notice), now=performance.now();
   if(seen===null){invalid=true;return}
   if(seen && open===null)open=now;
   if(!seen && open!==null){
     const ms=now-open;
     shortest=shortest===null?ms:Math.min(shortest,ms);
     count++;open=null;
   }
 }
 const observer=new MutationObserver(sample);
 if(notice)observer.observe(document.documentElement,{subtree:true,attributes:true,
   attributeFilter:['id','class','style','hidden'],childList:true,characterData:true});
 const already=state(notice);
 sample();
 const timer=setTimeout(()=>{invalid=true;observer.disconnect()},30000);
 return ()=>{
   observer.disconnect();clearTimeout(timer);sample();
   const end=state(goal);
   return {
     goal:!goal?'unused':initial!==false||end===null?'unknown':end?'reached':'not_reached',
     notice:!notice?'unused':invalid||already!==false?'unknown':count?'expired':open!==null?'ongoing':'unseen',
     completed:count, shortest_ms:shortest===null?null:Math.round(shortest),
     ongoing_ms:open===null?null:Math.floor(performance.now()-open)
   };
 };
}"""


def begin(page, act):
    import re
    if not isinstance(act, dict) or 'observe_task' not in act:
        return None
    opt = act['observe_task']
    if (not isinstance(opt, dict) or not opt or set(opt) - {'goal', 'notice', 'window_ms', 'min_ms'}
            or not ('goal' in opt or 'notice' in opt)
            or any(not isinstance(opt[k], str) or not re.fullmatch('[A-Za-z_][A-Za-z0-9_-]{0,95}', opt[k])
                   for k in ('goal', 'notice') if k in opt)
            or any(type(opt.get(k, 200)) is not int or not 1 <= opt.get(k, 200) <= 10000
                   for k in ('window_ms', 'min_ms'))):
        return {}, None
    if opt.get('window_ms', 200) < 200:
        return {}, None
    try:
        return opt, page.evaluate_handle(PROBE, {k: opt.get(k) for k in ('goal', 'notice')})
    except Exception:
        return opt, None


def finish(page, session, ok, step):
    opt, handle = session
    unknown = {'status': 'unknown'}
    try:
        if not ok or handle is None:
            return unknown
        result = handle.evaluate('probe => probe()')
        result.update(status='observed', config=opt)
        signals = []
        if step.get('field_loss', {}).get('cleared', 0):
            signals.append('cleared')
        if step.get('focus_transition') in ('lost', 'removed_without_target'):
            signals.append('focus_lost')
        if (result['notice'] == 'expired' and 'min_ms' in opt
                and result['shortest_ms'] < opt['min_ms']):
            signals.append('short_notice')
        result.update(signals=signals, combined_review=len(signals) >= 2)
        return result
    except Exception:
        return unknown
    finally:
        if handle is not None:
            try:
                handle.dispose()
            except Exception:
                pass


def cost(keyboard, pointer):
    """Compare pure scripted journeys to the same explicit terminal marker."""
    counts = []
    goals = []
    for trace, kind in ((keyboard, 'press:'), (pointer, 'click:')):
        steps = trace.get('steps') or []
        if not steps or trace.get('error') or any(
                s.get('action_succeeded') is not True or not s.get('action','').startswith(kind)
                for s in steps):
            return {'status': 'unknown'}
        last = steps[-1].get('task_observation', {})
        goal = last.get('config', {}).get('goal')
        if not goal or last.get('goal') != 'reached':
            return {'status': 'unknown'}
        goals.append(goal)
        counts.append(len(steps))
    if goals[0] != goals[1] or not keyboard.get('url') or keyboard['url'] != pointer.get('url'):
        return {'status': 'unknown'}
    return dict(status='measured', presses=counts[0], clicks=counts[1],
                ratio=round(counts[0]/counts[1], 2))


def verify(before, after):
    """Conservative paired comparison of the last watched action."""
    unknown = {'status': 'unknown'}
    if not before.get('url') or before['url'] != after.get('url'):
        return unknown
    paths = []
    for trace in (before, after):
        steps = trace.get('steps') or []
        if not steps or trace.get('error') or any(s.get('action_succeeded') is not True for s in steps):
            return unknown
        paths.append([s.get('action') for s in steps])
    if paths[0] != paths[1]:
        return unknown
    a,b = [t['steps'][-1] for t in (before, after)]
    x,y = [s.get('task_observation', {}) for s in (a,b)]
    if not x.get('config') or x['config'] != y.get('config') or y.get('goal') != 'reached':
        return unknown
    for s, obs in ((a,x),(b,y)):
        if (obs.get('status') != 'observed' or obs.get('goal') == 'unknown'
                or s.get('focus_transition') in ('unknown','no_initial_focus')
                or s.get('field_loss',{}).get('unknown')):
            return unknown
        if 'notice' in obs['config']:
            minimum = obs['config'].get('min_ms')
            if not minimum or obs['notice'] not in ('expired','ongoing'):
                return unknown
            if obs.get('ongoing_ms') is not None and obs['ongoing_ms'] < minimum:
                return unknown
    if ('focus_transition' in a) != ('focus_transition' in b) or a.get('watched_fields') != b.get('watched_fields'):
        return unknown
    if [r['status']=='not_applicable' for r in a.get('field_retention',[])] != [
            r['status']=='not_applicable' for r in b.get('field_retention',[])]:
        return unknown
    old,new = set(x['signals']),set(y['signals'])
    return dict(status='remaining' if new else 'resolved' if old else 'no_baseline_signal',
                removed=sorted(old-new), added=sorted(new-old), remaining=sorted(new))


# Compare physical DOM nodes rather than labels. No synthetic keyboard events.
ROUTE = r"""id => {
 const seen=new WeakMap(), history=[];
 let count=0, target=null, scope;
 const modal=el=>{
   for(let p=el;p;p=p.parentElement || p.getRootNode().host){
     if(p.matches('[aria-modal="true"][role="dialog"],[aria-modal="true"][role="alertdialog"]')
        || (p.localName==='dialog' && p.matches(':modal')))return p;
   }
   return null;
 };
 const read=()=>{
   const matches=document.querySelectorAll('#'+id);
   if(matches.length!==1)return {status:'unknown',reason:'target_count'};
   const goal=matches[0];
   if(target && target!==goal)return {status:'unknown',reason:'target_replaced'};
   target=goal;
   if(goal.matches(':disabled') || goal.closest('[inert],[hidden]'))
     return {status:'unknown',reason:'target_unavailable'};
   for(let p=goal;p;p=p.parentElement){
     const style=getComputedStyle(p);
     if(style.display==='none'||style.visibility==='hidden'||style.visibility==='collapse')
       return {status:'unknown',reason:'target_hidden'};
   }
   let el=document.activeElement;
   while(el && el.shadowRoot && el.shadowRoot.activeElement)el=el.shadowRoot.activeElement;
   if(!el||el===document.body||el===document.documentElement||el.localName==='iframe')
     return {status:'unknown',reason:'focus_unavailable'};
   const current=modal(el);
   if(current!==modal(goal))return {status:'different_modal_scope'};
   if(scope!==undefined && scope!==current)return {status:'unknown',reason:'scope_changed'};
   scope=current;
   if(!seen.has(el))seen.set(el,++count);
   history.push(seen.get(el));
   const n=history.length;
   const result={steps:n-1,distinct:count,revisits:n-count,modal:!!current};
   if(el===goal)return {...result,status:'reached'};
   // A,B,A,B,A confirms two complete laps. Never infer a trap.
   for(let k=1;k<=Math.min(64,(n-1)/2);k++){
     let same=true;
     for(let j=n-1-k;j>=n-1-2*k;j--){
       if(history[j]!==history[j+k]){same=false;break}
     }
     if(same)return {...result,status:'repeated',period:k,from_step:n-1-2*k};
   }
   return {...result,status:'pending'};
 };
 return read;
}"""


def route(page, target, key='Tab', limit=30, settle_ms=100):
    """Run on a caller-owned test page. Stop on arrival or two repeated laps."""
    import re
    if (not isinstance(target, str) or not re.fullmatch('[a-zA-Z_][a-zA-Z0-9_-]{0,95}', target)
            or key not in ('Tab', 'Shift+Tab') or type(limit) is not int or not 1 <= limit <= 256
            or type(settle_ms) is not int or not 0 <= settle_ms <= 2000):
        raise ValueError('Invalid keyboard route')
    handle = None
    attempts = 0
    try:
        start = page.url
        handle = page.evaluate_handle(ROUTE, target)
        for i in range(limit + 1):
            if page.url != start:
                return dict(status='unknown', reason='navigation', attempts=attempts)
            row = handle.evaluate('read => read()')
            if row['status'] != 'pending':
                return dict(row, direction=key, attempts=attempts)
            if i == limit:
                return dict(row, status='limit', direction=key, attempts=attempts)
            attempts += 1
            page.keyboard.press(key)
            page.wait_for_timeout(settle_ms)
    except Exception:
        return dict(status='unknown', reason='capture_lost', attempts=attempts)
    finally:
        if handle is not None:
            try:
                handle.dispose()
            except Exception:
                pass
