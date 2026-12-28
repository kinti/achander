"""Opt-in observations for explicitly designated synthetic test data."""
import re
from urllib.parse import urlsplit

PROBE = r"""o => {
 const nodes=id=>document.querySelectorAll('#'+id);
 const one=id=>{const a=nodes(id);return a.length===1?a[0]:null};
 const busy=e=>!!e.closest('[aria-busy="true" i]');
 const excluded=e=>!!e.closest('[aria-hidden="true" i]');
 function shown(e){
   if(getComputedStyle(e).visibility!=='visible')return false;
   for(let p=e;p;p=p.parentElement){
     const s=getComputedStyle(p);
     if(p.hidden||s.display==='none'||s.opacity==='0'||s.contentVisibility==='hidden')return false;
   }
   return true;
 }
 function field(id){
   const el=one(id);
   if(!el||!(el instanceof HTMLTextAreaElement||el instanceof HTMLInputElement&&
     ['text','search','email','tel','url'].includes(el.type))||
     /password|one-time-code|cc-|webauthn/i.test(el.autocomplete||'')||
     el.matches(':disabled')||el.readOnly||el.closest('[inert]')||busy(el)||!shown(el))return null;
   return {el,form:el.form,type:el.type,name:el.name,value:el.value};
 }
 const first=(o.fields||[]).map(field);
 const fields=()=>first.map((a,i)=>{
   const b=field(o.fields[i]);
   if(!a||!b||a.el!==b.el||a.form!==b.form||a.name!==b.name||a.type!==b.type)return 'unknown';
   if(!a.value.trim())return 'initially_empty';
   return a.value===b.value?'preserved':!b.value?'cleared':!b.value.trim()?'blank':'changed';
 });
 const source=o.notice&&one(o.notice);
 const notice=()=>{
   if(!source||source!==one(o.notice)||busy(source)||source.childElementCount)return null;
   if(!shown(source))return '';
   const text=source.textContent;
   return text.length>512?null:text.trim().replace(/\s+/g,' ');
 };
 const start=o.notice?notice():null;
 let early=null;
 function timing(){
   const end=notice();
   if([start,early,end].includes(null))return 'unknown';
   if(start===early)return end===start?'unchanged':'late';
   return end===start?'reverted':end===early?'early':'revised';
 }
 function panel(){
   const t=one(o.toggle),p=one(o.panel);
   if(nodes(o.panel).length>1||nodes(o.toggle).length>1)return 'duplicate_id';
   if(!t||!p||busy(t)||busy(p)||!shown(t)||excluded(t))return 'unknown';
   if(!(t.getAttribute('aria-controls')||'').trim().split(/\s+/).includes(o.panel))return 'unlinked';
   const state=t.getAttribute('aria-expanded')?.trim().toLowerCase();
   if(state==='false')return shown(p)?'collapsed_visible':'consistent';
   if(state!=='true')return 'unknown';
   return !shown(p)?'expanded_hidden':p.closest('[inert]')?'expanded_inert':
      excluded(p)?'expanded_excluded':'consistent';
 }
 function retry(){
   const r=one(o.retry);
   if(!r||!r.matches('button,input[type=button],input[type=submit]')||busy(r))return 'unknown';
   if(!shown(r))return 'hidden';
   if(r.matches(':disabled')||r.closest('[inert]'))return 'blocked';
   if(excluded(r)||r.closest('[aria-disabled="true" i]'))return 'unknown';
   return 'available';
 }
 const initialPanel=o.panel?panel():null;
 return {early(){if(o.notice)early=notice()},end(){
   return {...(o.fields?{fields:fields()}:{}),...(o.notice?{notice:timing()}:{}),
    ...(o.panel?{initial_panel:initialPanel,panel:panel()}:{}),...(o.retry?{retry:retry()}:{})};
 }};
}"""


def valid(o):
    if not isinstance(o, dict) or set(o)-{'fields','notice','toggle','panel','retry','endpoint','window_ms'}:
        return False
    if ('toggle' in o) != ('panel' in o) or type(o.get('window_ms', 1000)) is not int:
        return False
    if not 250 <= o.get('window_ms', 1000) <= 5000:
        return False
    ids = o.get('fields', [])
    if not isinstance(ids, list) or len(ids)>32 or ('fields' in o and not ids):
        return False
    names = ids + [o[k] for k in ('toggle','panel','retry','notice') if k in o]
    if not names or not all(isinstance(v,str) and re.fullmatch('[a-zA-Z_][a-zA-Z0-9_-]{0,95}',v) for v in names):
        return False
    if 'endpoint' in o and not (isinstance(o['endpoint'], str) and re.fullmatch('/[a-zA-Z0-9_./-]{0,200}',o['endpoint'])):
        return False
    return len(set(names)) == len(names)


class Watch:
    def __init__(self, page, options):
        self.page, self.options = page, options
        self.handle = None
        self.listeners = []
        self.network = 'unobserved'
        self.request = None
        self.reason = 'configuration'
        if not valid(options):
            return
        self.reason = 'capture_lost'
        try:
            self.handle = page.evaluate_handle(PROBE, {k:v for k,v in options.items() if k!='endpoint'})
            if 'endpoint' in options:
                self.origin = urlsplit(page.url).netloc, urlsplit(page.url).scheme
                for event, callback in [('request',self.sent),('response',self.response),
                                        ('requestfailed',self.failed)]:
                    page.on(event,callback)
                    self.listeners.append((event,callback))
        except Exception:
            self.close()

    def sent(self, req):
        u = urlsplit(req.url)
        if ((u.netloc,u.scheme) == self.origin and u.path == self.options['endpoint']
                and req.resource_type in ('fetch','xhr')):
            self.network = 'pending' if self.request is None else 'ambiguous'
            self.request = req

    def response(self, res):
        if res.request is self.request and self.network == 'pending':
            self.network = 'http_error' if res.status >= 400 else 'http_success' if 200 <= res.status < 300 else 'other'

    def failed(self, req):
        if req is self.request and self.network != 'ambiguous':
            self.network = 'transport_error'

    def close(self):
        for event, callback in self.listeners:
            try:
                self.page.remove_listener(event,callback)
            except Exception:
                pass
        self.listeners.clear()
        if self.handle is not None:
            try:
                self.handle.dispose()
            except Exception:
                pass
            self.handle = None

    def finish(self, ok, delay):
        try:
            if not ok or self.handle is None:
                self.page.wait_for_timeout(delay)
                return {'status':'unknown','reason':self.reason if ok else 'action_failed'}
            duration = max(delay, self.options.get('window_ms',1000))
            self.page.wait_for_timeout(200)
            try:
                self.handle.evaluate('p => p.early()')
            except Exception:
                self.page.wait_for_timeout(duration-200)
                return {'status':'unknown','reason':'capture_lost'}
            self.page.wait_for_timeout(duration-200)
            try:
                row = self.handle.evaluate('p => p.end()')
                if not isinstance(row,dict):
                    raise ValueError()
            except Exception:
                return {'status':'unknown','reason':'capture_lost'}
            if 'endpoint' in self.options:
                row['network'] = self.network
            return dict(row,status='observed',window_ms=duration)
        finally:
            self.close()


def compare(runs, mode):
    """Compare controlled traces, keeping insufficient evidence out of agreement."""
    if mode not in ('order','composition') or len(runs)!=2:
        return {'status':'unknown'}
    a,b=runs
    if not all(isinstance(r,dict) and r.get('status')=='observed' for r in runs):
        return {'status':'unknown'}
    keys={'fields','notice','panel','retry','network'}
    observed=keys & a.keys()
    if not observed or observed!=keys & b.keys() or a.get('window_ms')!=b.get('window_ms'):
        return {'status':'unknown'}
    if 'fields' in observed and len(a['fields'])!=len(b['fields']):
        return {'status':'unknown'}
    def uncertain(v):
        return any(uncertain(x) for x in v) if isinstance(v,list) else v in ('unknown','ambiguous','pending','unobserved','initially_empty')
    missing=sorted(k for k in observed if uncertain(a[k]) or uncertain(b[k]))
    changed=sorted(k for k in observed if k not in missing and a[k]!=b[k])
    return {'mode':mode,'status':'review' if changed else 'unknown' if missing else 'same_observations',
            'changed':changed,'inconclusive':missing}


def paired(left, right, mode):
    """Trials must use the same baseline, options and declared action IDs."""
    from collections import Counter
    if not all(isinstance(t,dict) and t.get('baseline') and t.get('options')
               and valid(t['options']) and isinstance(t.get('actions'),list) and t['actions']
               and all(isinstance(x,str) and x for x in t['actions']) for t in (left,right)):
        return {'status':'unknown'}
    if left['baseline']!=right['baseline'] or left['options']!=right['options']:
        return {'status':'unknown'}
    a,b=left['actions'],right['actions']
    if mode=='order':
        if a==b or Counter(a)!=Counter(b) or left.get('layout')!=right.get('layout'):
            return {'status':'unknown'}
    elif mode=='composition':
        if a!=b or left.get('layout')!='isolated' or right.get('layout')!='combined':
            return {'status':'unknown'}
    else:
        return {'status':'unknown'}
    return compare([left.get('result'),right.get('result')],mode)


def recovery(failure, retry):
    """Only transport recovery is confirmed, never success of a business operation."""
    if not all(isinstance(r,dict) and r.get('status')=='observed' for r in (failure,retry)):
        return {'status':'unknown'}
    if failure.get('network') not in ('http_error','transport_error'):
        return {'status':'unknown'}
    if failure.get('retry') in ('hidden','blocked'):
        return {'status':'review','reason':'retry_unavailable'}
    if failure.get('retry')!='available':
        return {'status':'unknown'}
    if retry.get('network') in ('transport_error','http_error'):
        return {'status':'review','reason':'repeated_error'}
    if retry.get('network')!='http_success':
        return {'status':'unknown'}
    return {'status':'response_received','field_evidence':failure.get('fields',[])}
