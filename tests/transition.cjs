const {JSDOM}=require('jsdom'),assert=require('node:assert/strict')
const probe=require('fs').readFileSync(0,'utf8')
const rows=[]
function record(area,id,got,expected){
 assert.deepEqual(got,expected,id);rows.push({area,id,got,expected})
}
const html='<form><input id="city" value="Lugo"><button type="button" aria-controls="panel" aria-expanded="false" id="toggle">Mostrar</button><div id="panel" hidden>Datos</div><div id="notice"></div><button id="retry" type="button" hidden>Reintentar</button></form>'
const opt={fields:['city'],notice:'notice',toggle:'toggle',panel:'panel',retry:'retry'}
function trial(action,late=()=>{},markup=html){
 const w=new JSDOM(markup,{runScripts:'outside-only'}).window
 try{
 const get=id=>w.document.getElementById(id)
 const measure=w.eval('('+probe+')')(opt)
 action(get,w);measure.early();late(get,w);const result=measure.end()
 assert(!/Lugo|Madrid|privado/.test(JSON.stringify(result)))
 return result
 }finally{w.close()}
}
const noop=()=>{}
for(const [id,act,expect] of [
 ['same',noop,'preserved'],['silent',g=>g('city').value='Madrid','changed'],
 ['clear',g=>g('city').value='','cleared'],['spaces',g=>g('city').value='  ','blank'],
 ['replace',g=>g('city').replaceWith(g('city').cloneNode()),'unknown'],
 ['duplicate',g=>g('city').after(g('city').cloneNode()),'unknown'],
 ['password',g=>g('city').type='password','unknown']])
 record('fields',id,trial(act).fields[0],expect)
const msg=g=>g('notice').textContent='privado'
for(const [id,a,b,e] of [['late',noop,msg,'late'],['stable',msg,noop,'early'],
 ['lost',msg,g=>g('notice').textContent='','reverted'],['none',noop,noop,'unchanged'],
 ['two',msg,g=>g('notice').textContent='nuevo','revised'],
 ['busy',noop,g=>g('notice').setAttribute('aria-busy','true'),'unknown']])
 record('timing',id,trial(a,b).notice,e)
function open(g){g('toggle').setAttribute('aria-expanded','true');g('panel').hidden=false}
for(const [id,a,e] of [['closed',noop,'consistent'],['open',open,'consistent'],
 ['stale',g=>g('panel').hidden=false,'collapsed_visible'],
 ['masked',g=>g('toggle').setAttribute('aria-expanded','true'),'expanded_hidden'],
 ['inert',g=>{open(g);g('panel').inert=true;g('panel').setAttribute('inert','')},'expanded_inert'],
 ['aria',g=>{open(g);g('panel').setAttribute('aria-hidden','true')},'expanded_excluded'],
 ['broken',g=>g('toggle').setAttribute('aria-controls','other'),'unlinked']])
 record('state',id,trial(a).panel,e)
for(const [id,a,e] of [['retry',g=>g('retry').hidden=false,'available'],
 ['disabled',g=>{g('retry').hidden=false;g('retry').disabled=true},'blocked'],
 ['missing',g=>g('retry').remove(),'unknown'],['hidden',noop,'hidden']])
 record('recovery',id,trial(a).retry,e)
function order(reverse,broken){
 return trial((g,w)=>{
 const edits=[()=>g('city').value='Madrid',()=>{if(broken)g('city').value='';open(g)}]
 for(const edit of reverse?edits.reverse():edits)edit()
 }).fields[0]
}
record('order','independent',[order(false,false),order(true,false)],['changed','changed'])
record('order','dependent',[order(false,true),order(true,true)],['cleared','changed'])
for(const [id,other,e] of [['alone','','consistent'],['unique','<aside id="second"></aside>','consistent'],
 ['collision','<aside id="panel"></aside>','duplicate_id'],['nested','<section inert>','expanded_inert']]){
 const body=id==='nested'?html.replace('<div id="panel"',other+'<div id="panel"').replace('Datos</div>','Datos</div></section>'):html+other
 record('composition',id,trial(open,noop,body).panel,e)
}
console.log(JSON.stringify(rows,null,1))
