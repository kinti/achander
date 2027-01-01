"""Local panel with separate evidence channels and conservative target matching."""
import csv
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import re
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from bench.panel import read_panel
from a11y_toolkit.a11yaudit import audit_html,explicit_finding,completed_report_pages
from a11y_toolkit.a11ydom import audit_dom_url
from scripts.act_report import _ServidorClon,REGLA_SEÑALES


def level(items):
    return 'D' if any(map(explicit_finding,items)) else 'R' if items else '-'


def paths(items, signal):
    return {re.sub(r' \(\d+px\)$','',v) for f in items if f['signal']==signal
            for v in f.get('examples',[]) if isinstance(v,str)}


def compatibility(chrome,webkit):
    return paths(chrome,'scroll_region_native_focus') & paths(webkit,'scroll_region_unfocusable')


def target(rule,items,expected):
    if not items:
        return 'no_signal'
    signals=REGLA_SEÑALES.get(rule,())
    hits=[f for f in items if f['signal'] in signals]
    if not hits:
        return 'different_rule' if all(any(f['signal'] in v for v in REGLA_SEÑALES.values()) for f in items) else 'unknown_rule'
    if not expected:
        return 'unknown_target'
    on_target=[f for f in hits if expected in f.get('paths',[]) or expected in paths([f],f['signal'])]
    return level(on_target) if on_target else 'unverified_target'


def main(root,out,archive=None):
    rows=read_panel()
    out.mkdir(exist_ok=True)
    locked=Path(__file__).with_name('targets.json')
    targets=json.loads(locked.read_text()) if locked.exists() else {}
    server=None if archive else _ServidorClon(str(root))
    stats=Counter()
    errors=[]
    try:
        with (out/'panel.csv').open('w') as stream:
            w=csv.writer(stream)
            w.writerow(['url','rule','status','expected','historical','historical_media_adjustment','static','dom','combined','compatibility','rule_target','signals','paired_paths'])
            for i,r in enumerate(rows):
                url=r['example']
                path=url.split('/WAI/')[1]
                raw=(root/path).read_bytes()
                assert hashlib.sha256(raw).hexdigest()==r['sha256']
                def get(browser):
                    if archive:
                        if browser=='webkit':return None
                        return json.loads((archive/f'{i}-dom.json').read_text())
                    rep=audit_dom_url(server.origen+'/WAI/'+path,browser=browser,timeout=45,lang='en')
                    (out/f'{i}-{browser}.json').write_text(json.dumps(rep,indent=2))
                    return rep
                def matches(rep,browser=None):
                    if completed_report_pages(rep)[1] or rep.get('coverage_truncated') or (browser and rep.get('browser')!=browser):
                        raise ValueError('incomplete report')
                    if browser and not rep['url'].endswith('/WAI/'+path):raise ValueError('URL mismatch')
                    return [f for f in rep['findings'] if f['criterion'].split()[0]==r['criterion']]
                s=matches(audit_html(raw.decode(),url=url,lang='en'))
                hist=r['achander']
                adjusted='R' if hist in ('D/video_autoplay','D/video_captions') else hist[0]
                shared=set()
                c=[]
                dom=combined=compat="?"
                try:
                    cr=get('chromium')
                    c=matches(cr,'chromium')
                    dom=level(c)
                    combined=level(s+c)
                    compat=combined
                    if r['criterion']=='2.1.1':
                        compat='?'
                        if not archive:
                            wk=get('webkit')
                            if any(rep.get('act_skipped',{}).get('0ssw9k') for rep in (cr,wk)):raise ValueError('scroll unresolved')
                            shared=compatibility(c,matches(wk,'webkit')) & {targets.get(url)}
                            compat='D' if shared else combined
                except Exception as exc:
                    errors.append([i,str(exc)[:300]])

                t=target(r['act_rule'],s+c,targets.get(url)) if combined!='?' else 'unmeasured'
                fields=[hist[0],adjusted,level(s),dom,combined,compat]
                w.writerow([url,r['act_rule'],r['status'],r['expected'],*fields,t,','.join(f['signal'] for f in s+c),'|'.join(sorted(shared))])
                for name,value in zip(('historical','adjusted','static','dom','combined','compatibility'),fields):
                    if archive and name=='compatibility':continue
                    stats[name+(' failure ' if r['expected']=='failed' else ' control ')+value]+=1
                stream.flush()
                if i%20==0:print(i+1,flush=True)
    finally:
        if server:server.cerrar()
    (out/'summary.json').write_text(json.dumps(dict(counts=stats,errors=errors),indent=2))
    print(stats)
    if errors:raise SystemExit(2)


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
