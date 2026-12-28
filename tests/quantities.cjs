const {JSDOM}=require('jsdom'),assert=require('node:assert/strict');
const [collector,probe]=JSON.parse(require('fs').readFileSync(0,'utf8'));
const cases=[
 ['125,50 €','125.50 EUR','same_quantities'],
 ['150 euros en 2 horas','El importe es 150 € en 120 minutos','same_quantities'],
 ['150 € en 24 horas','Total 150 €','review','not_found'],
 ['150 €','150 USD','review','different_unit'],
 ['150 €','El precio es 1150 €','review','different_value'],
 ['150 €','Revisado','review','not_found'],
 ['15 %','15%','same_quantities'],
 ['15 %','15 % en 2 días','review'],
 ['-50 €','50 €','review','different_value'],
 ['30 minutos','2 horas','review','different_value'],
 ['1 día','24 horas','review','different_unit'],
 ['150 €','No son 150 €','unknown'],
 ['150 €','150 € o 175 €','unknown'],
 ['150 €','150','unknown'],
 ['1.000 €','1000 €','unknown'],
 ['100 €','100 $','unknown'],
 ['150 €','', 'unknown'],
 ['150 €','150 €','unknown',null,'busy'],
 ['150 €','150 €','unknown',null,'stale'],
 ['150 €','150 €','unknown',null,'other'],
 ['Total variable','150 €','unknown'],
 ['0,05 €','0,5 €','review','different_value'],
 ['12 EUR','12,00 euros','same_quantities'],
 ['12 €','12 € en 3-4 días','unknown']
];
(async()=>{
for(const [v,a,status,detail,mode] of cases){
 const w=new JSDOM('<div id="target">Inicio</div><div role="status" id="live"></div><div role="status" id="other"></div>',{runScripts:'outside-only'}).window;
 const d=w.document,get=id=>d.getElementById(id);
 w.eval('('+collector+')')();
 const read=w.eval('('+probe+')')({target:'target',region:'live',facts:true});
 get('target').textContent=v;
 if(mode==='busy')get('live').setAttribute('aria-busy','true');
 get(mode==='other'?'other':'live').textContent=a;
 await Promise.resolve();
 if(mode==='stale'){get('live').textContent='125 €';await Promise.resolve()}
 const result=read(),q=result.quantities;
 if(mode==='stale')assert.equal(result.status,'unknown');
 assert.equal(q.status,status,v+' | '+a);
 if(detail)assert(q.checks.some(c=>c.status===detail));
 assert(!JSON.stringify(q).match(/[0-9]/));
 console.log(v,'|',a,'|',mode||'',JSON.stringify(q));w.close()
}
})().catch(e=>{console.error(e);process.exitCode=1});
