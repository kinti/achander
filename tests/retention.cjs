const {JSDOM}=require('jsdom'),assert=require('node:assert/strict');
const probe=require('fs').readFileSync(0,'utf8');
const markup='<html lang="en"><title>Booking</title><body><main><h1>Booking</h1><form><label for="city">City</label><input id="city"><button type="button">Next</button></form></main></body></html>';
const dom=new JSDOM(markup,{runScripts:'outside-only'}),w=dom.window,d=w.document;
const take=w.eval('('+probe+')');
const cases=[
 ['cleared',e=>e.form.reset()],['still_populated',e=>{}],
 ['still_populated',e=>e.value='changed'],['cleared',e=>e.outerHTML=e.outerHTML],
 ['unknown',e=>e.remove()],['unknown',e=>e.disabled=true],
 ['unknown',e=>e.name='other'],['unknown',e=>e.type='password'],
 ['unknown',e=>e.insertAdjacentHTML('afterend',e.outerHTML)],
 ['unknown',e=>e.autocomplete='one-time-code'],['unknown',e=>e.readOnly=true],
 ['unknown',e=>e.form.outerHTML=e.form.outerHTML]
];
for(const [expected,change] of cases){
 d.body.innerHTML='<form><input id="city"></form>';
 const el=d.querySelector('input');el.value='synthetic_private';
 const read=take(['city']);change(el);
 const row=read()[0];assert.equal(row.status,expected);
 assert(!JSON.stringify(row).includes('synthetic_private'));
}
d.body.innerHTML='<textarea id="city"></textarea>';
assert.equal(take(['city'])()[0].status,'not_applicable');
console.log('DOM scenarios passed:',cases.length+1);
(async()=>{
 const axe=require('axe-core');
 for(const reset of [true,false]){
  const win=new JSDOM(markup,{runScripts:'outside-only'}).window;
  const doc=win.document,el=doc.querySelector('input');
  el.value='Lugo';
  doc.querySelector('button').onclick=()=>{if(reset)el.form.reset()};
  const check=win.eval('('+probe+')')(['city']);
  const audit=async()=>{const r=await axe.run(doc.documentElement,{runOnly:{type:'rule',values:['label','button-name','aria-valid-attr-value']}});
   return ['violations','incomplete','passes'].map(k=>r[k].map(a=>a.id))};
  const before=await audit();doc.querySelector('button').click();
  const after=await audit();assert.deepEqual(before,after);
  const observed=check()[0].status;assert.equal(observed,reset?'cleared':'still_populated');
  console.log(JSON.stringify({reset,before,after,observed}));win.close()
 }
})().catch(err=>{console.error(err);process.exitCode=1});
