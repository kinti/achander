"""Experimental correlation of a short visible status and its feedback channel."""
import re

PROBE = r"""({target, region, facts=false}) => {
  const unknown=reason=>({status:'unknown',reason});
  const get=id=>{
    const nodes=document.querySelectorAll('#'+id);
    return nodes.length===1 ? nodes[0] : null;
  };
  const clean=s=>s.replace(/\s+/g,' ').trim();
  // Compare explicit quantities, never infer meaning from token overlap.
  const quantities = text => {
    const s=clean(text.normalize('NFKC').toLowerCase()).replace(/−/g,'-');
    // Reject ranges, negations, repeated units and unsupported numeric context.
    if(!s || s.length>=220 || /\b(no|not|never|sin|menos|excepto|except|antes|after|before|desde|hasta|from|under|over|aprox|about)\b|[<>~$£()]|\d\s*[-–—/]/u.test(s))return null;
    const out={};
    const rest=s.replace(/(?<![\p{L}\d.,+\-])([+-]?\d{1,12}(?:[.,]\d{1,2})?)\s*(euros?|eur|usd|dólares?|dollars?|€|%|horas?|hours?|hrs?|h|minutos?|minutes?|mins?|días?|days?)(?![\p{L}\d])/gu,
      (_,number,u)=>{
        const kind=/^(€|eur|usd|dól|doll)/.test(u)?'amount':u==='%'?'percent':'duration';
        const unit=kind==='amount'?(/^(€|eur)/.test(u)?'EUR':u==='usd'?'USD':'ambiguous'):
          kind==='percent'?'percent':/^(d|día)/.test(u)?'day':/^h/.test(u)?'hour':'minute';
        if(out[kind]||unit==='ambiguous')out.invalid=true;
        const [whole,frac='']=number.replace(',','.').split('.');
        out[kind]={unit,value:Number(whole+frac.padEnd(2,'0'))};
        return ' ';
      });
    if(out.invalid||/[\d€%+−-]|\b(eur|usd|euros?|dólares?|dollars?)\b/u.test(rest))return null;
    return out;
  };
  const compare = (visible,events,busy) => {
    const a=quantities(visible);
    if(!a||!Object.keys(a).length)return {status:'unknown',reason:'source_ambiguous'};
    if(busy)return {status:'unknown',reason:'busy'};
    if(!events.length)return {status:'unknown',reason:'no_eligible_event'};
    const messages=new Set(events.map(e=>clean(e.text)));
    if(messages.size!==1)return {status:'unknown',reason:'multiple_updates'};
    const b=quantities([...messages][0]);
    if(!b)return {status:'unknown',reason:'message_ambiguous'};
    const checks=Object.keys(a).map(kind=>{
      const x=a[kind],y=b[kind];
      if(!y)return {kind,status:'not_found'};
      if(x.unit!==y.unit){
        if(kind==='duration' && x.unit!=='day' && y.unit!=='day'){
          const minutes=z=>z.value*(z.unit==='hour'?60:1);
          return {kind,status:minutes(x)===minutes(y)?'equal':'different_value'};
        }
        return {kind,status:'different_unit'};
      }
      return {kind,status:x.value===y.value?'equal':'different_value'};
    });
    const extra=Object.keys(b).filter(k=>!a[k]);
    return {status:checks.every(x=>x.status==='equal')&&!extra.length?'same_quantities':'review',checks,extra};
  };
  const read=el=>{
    if(!el)return null;
    const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);
    let text='', excluded=false, count=0;
    for(let n=walker.nextNode();n;n=walker.nextNode()){
      if(++count>128)return null;
      if(!n.data.trim()||n.parentElement.closest('script,style,template,noscript'))continue;
      let hidden=false;
      for(let p=n.parentElement;p;p=p.parentElement){
        const s=getComputedStyle(p);
        if(p.hidden||s.display==='none'||s.visibility==='hidden'||s.visibility==='collapse'||s.opacity==='0'){
          hidden=true;break;
        }
      }
      if(hidden)continue;
      if(n.parentElement.closest('[inert],[aria-hidden="true" i]'))excluded=true;
      text+=' '+n.data;
      if(text.length>2048)return null;
    }
    return {text:clean(text),excluded};
  };
  const targetNode=get(target), before=read(targetNode), focused=document.activeElement;
  const live=get(region), uid=window.__a11yRegionUid?.('#'+region);
  const mark=window.__a11yFeedbackEvents?.().length;
  return ()=>{
    if(!before||get(target)!==targetNode)return unknown('target_missing_or_replaced');
    const after=read(targetNode);
    if(!after||after.text.length>=220)return unknown('text_limit');
    if(before.text===after.text)return {status:'unchanged'};
    if(!after.text)return unknown('text_removed');
    const events=window.__a11yFeedbackEvents?.();
    if(!events||mark===undefined||events.length>=500||events.length<mark)return unknown('collector');
    if(!live||get(region)!==live)return unknown('region_missing_or_replaced');
    const updates=events.slice(mark);
    const mine=uid ? updates.filter(e=>e._uid===uid) : [];
    const related=mine.filter(e=>e._region===uid);
    const matched=related.some(e=>clean(e.text)===after.text);
    const moved=focused!==document.activeElement && targetNode===document.activeElement && !after.excluded;
    const busy=mine.some(e=>e._why==='busy')||!!live.closest('[aria-busy="true" i]');
    const conflicting=facts && new Set(related.map(e=>clean(e.text))).size>1;
    const status=conflicting||facts&&busy?'unknown':matched?'matching_update':moved?'focus_on_target':busy?'unknown':
       related.length?'review_different_text':'review_no_update';
    return {status,...(facts?{quantities:compare(after.text,related,busy)}:{}),
      excluded:after.excluded,focus_on_target:moved,eligible_updates:related.length,
      other_updates:updates.filter(e=>e._region&&e._region!==uid).length,
      ...(status==='unknown'?{reason:conflicting?'multiple_updates':'busy'}:{})};
  };
}"""


def begin(page, action):
    if not isinstance(action, dict) or 'watch_feedback' not in action:
        return None
    opt = action['watch_feedback']
    if (not isinstance(opt, dict) or set(opt) - {'facts'} != {'target', 'region'}
            or type(opt.get('facts', False)) is not bool
            or not all(isinstance(v, str) and re.fullmatch('[a-zA-Z_][a-zA-Z0-9_-]{0,95}', v)
                       for v in (opt['target'], opt['region']))):
        return False
    try:
        return page.evaluate_handle(PROBE, opt)
    except Exception:
        return False


def finish(handle, ok):
    try:
        if handle and ok:
            return handle.evaluate('probe => probe()')
    except Exception:
        pass
    finally:
        if handle:
            try:
                handle.dispose()
            except Exception:
                pass
    return {'status': 'unknown', 'reason': 'capture_lost' if ok else 'action_failed'}
