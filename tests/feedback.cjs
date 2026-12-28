const {JSDOM}=require('jsdom'),assert=require('node:assert/strict');
const [collector,probe]=JSON.parse(require('fs').readFileSync(0,'utf8'));
const cases={silent:'review_no_update',unrelated:'review_no_update',wrong:'review_different_text',
 match:'matching_update',busy:'unknown',off:'review_no_update',hidden:'unchanged',
 excluded:'review_no_update',focus:'focus_on_target',same:'unchanged',
 removed:'unknown',duplicate:'unknown',stale:'review_no_update',replaced:'unknown',
 self:'matching_update',long:'unknown',masked:'review_no_update'};
(async()=>{
for(const [k,expected] of Object.entries(cases)){
 const w=new JSDOM('<div id="price" tabindex="-1">Old</div><div role="status" id="notice"></div><div role="status" id="other"></div>',{runScripts:'outside-only'}).window;
 const d=w.document,a=d.querySelector('#price'),b=d.querySelector('#notice');
 if(k==='self')a.setAttribute('role','status');
 if(k==='hidden')a.hidden=true;
 if(k==='off')b.setAttribute('aria-live','off');
 if(k==='busy')b.setAttribute('aria-busy','true');
 if(k==='excluded')a.setAttribute('aria-hidden','true');
 w.eval('('+collector+')')();
 if(k==='stale'){b.textContent='New';await Promise.resolve()}
 const read=w.eval('('+probe+')')({target:'price',region:k==='self'?'price':'notice'});
 if(k!=='same')a.textContent=k==='long'?'x'.repeat(221):'New';
 if(k==='unrelated')d.querySelector('#other').textContent='New';
 if(k==='wrong')b.textContent='Different';
 if(['match','off','busy'].includes(k))b.textContent='New';
 if(k==='masked')b.innerHTML='<span aria-hidden="true">New</span>';
 if(k==='focus')a.focus();
 if(k==='removed')a.remove();
 if(k==='duplicate')a.after(a.cloneNode(true));
 if(k==='replaced')b.replaceWith(b.cloneNode(true));
 await Promise.resolve();
 const result=read();assert.equal(result.status,expected,k);
 assert(!JSON.stringify(result).includes('New'));
 if(k==='unrelated')assert.equal(result.other_updates,1);
 if(k==='excluded')assert(result.excluded);
 if(k==='match')assert(w.__a11yTraceDrain().length===1);
 console.log(k,result.status);w.close();
}
})().catch(err=>{console.error(err);process.exitCode=1});
