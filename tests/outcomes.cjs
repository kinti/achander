const {JSDOM}=require('jsdom'),assert=require('node:assert/strict');
const src=require('fs').readFileSync(0,'utf8');
(async()=>{
for(const mode of ['brief','persistent','absent','duplicate','initial']){
 const w=new JSDOM('<div id="msg" hidden>private text</div><div id="goal" hidden>Done</div>',{runScripts:'outside-only'}).window;
 let now=0;w.performance.now=()=>now;
 const d=w.document,m=d.querySelector('#msg');m.hidden=mode!=='initial';
 const stop=w.eval('('+src+')')({notice:'msg',goal:'goal'});
 if(mode==='duplicate')m.after(m.cloneNode(true));
 if(mode!=='absent')m.hidden=false;
 d.getElementById('goal').hidden=false;
 await Promise.resolve();now=125;
 if(mode==='brief')m.hidden=true;
 await Promise.resolve();now=1500;
 const r=stop();
 assert.equal(r.goal,'reached');
 assert.equal(r.notice,({brief:'expired',persistent:'ongoing',absent:'unseen'})[mode]||'unknown');
 if(mode==='brief')assert.equal(r.shortest_ms,125);
 if(mode==='persistent')assert.equal(r.ongoing_ms,1500);
 assert(!JSON.stringify(r).includes('private text'));
 console.log(mode,r);w.close();
}
})().catch(err=>{console.error(err);process.exitCode=1});
