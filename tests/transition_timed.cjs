const {JSDOM}=require('jsdom'),assert=require('node:assert/strict')
const probe=require('fs').readFileSync(0,'utf8')
async function run(broken){
 const w=new JSDOM('<label>Ciudad<input id="city" value="Lugo"></label><button id="submit">Guardar</button><button id="retry" hidden>Reintentar</button><div id="notice"></div>',{runScripts:'outside-only'}).window
 const get=id=>w.document.getElementById(id)
 try{
 const start=w.eval('('+probe+')')
 const results=[]
 for(const failed of [true,false]){
 const control=get(failed?'submit':'retry')
 assert(!control.hidden)
 const session=start({notice:'notice',retry:'retry',fields:['city']})
 const now=Date.now()
 const done=new Promise(resolve=>{
 control.addEventListener('click',()=>w.setTimeout(()=>{
  if(failed&&broken)get('city').value=''
  get('notice').textContent=failed?'Servicio temporalmente no disponible':'Solicitud registrada'
  get('retry').hidden=!failed
  resolve(Date.now()-now)
 },370),{once:true})})
 control.click()
 await new Promise(resolve=>w.setTimeout(resolve,200))
 session.early()
 const earlyAt=Date.now()-now
 const deliveredAt=await done
 await new Promise(resolve=>w.setTimeout(resolve,100))
 const row=session.end()
 assert.equal(row.notice,'late')
 assert.equal(row.retry,failed?'available':'hidden')
 assert.equal(row.fields[0],broken?(failed?'cleared':'initially_empty'):'preserved')
 results.push({broken,failed,earlyAt,deliveredAt,row})
 }
 return results
 }finally{w.close()}
}
Promise.all([run(true),run(false)]).then(rows=>console.log(JSON.stringify(rows.flat(),null,2))).catch(e=>{console.error(e);process.exitCode=1})
