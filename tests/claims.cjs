const {JSDOM}=require('jsdom'),assert=require('node:assert/strict')
const src=require('fs').readFileSync(0,'utf8')
function run(kind,change,want) {
 const w=new JSDOM('<p id="m"></p><input id="t" value="Lugo"><p hidden id="r">Listo</p>',{runScripts:'outside-only'}).window
 const probe=w.eval('('+src+')'), o={message:'m',target:'t',ready:'r',kind,text:'OK',expected:'Lugo'}
 let result
 for(const phase of ['before','claim','gate','verify']){
  if(phase==='claim') w.m.textContent='OK'
  if(phase==='verify'){w.r.hidden=false; w.t.replaceWith(w.t.cloneNode());}
  change(w,phase)
  result=probe({...o,phase})
  if(result.result==='unknown') break
 }
 console.log(kind,want,result)
 assert.equal(result.result,want)
 w.close()
}
for(const kind of ['saved','available','completed']){
 for(const bad of [false,true]) run(kind,(w,p)=>{
  if(p!=='verify')return
  if(kind==='saved')w.t.value=bad?'':'Lugo'
  if(kind==='available')w.t.disabled=bad
  if(kind==='completed')w.t.dataset.state=bad?'pending':'completed'
 },bad?'review':'consistent')
}
for(const [phase,f] of [
 ['before',w=>w.m.textContent='OK'],['before',w=>w.t.value='X'],
 ['claim',w=>w.m.textContent='No OK'],['claim',w=>w.m.hidden=true],
 ['gate',w=>w.r.hidden=false],['verify',w=>w.r.hidden=true],
 ['verify',w=>w.t.setAttribute('aria-busy','true')],['verify',w=>w.t.type='password'],
 ['verify',w=>w.t.after(w.t.cloneNode())],['verify',w=>w.t.remove()]
]) run('saved',(w,p)=>{if(p===phase)f(w)},'unknown')
run('available',w=>w.t.setAttribute('aria-disabled','true'),'unknown')
run('completed',()=>{},'unknown')
