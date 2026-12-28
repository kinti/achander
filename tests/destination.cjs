const {JSDOM}=require('jsdom'),assert=require('node:assert/strict');
const src=require('fs').readFileSync(0,'utf8');
const markup='<section><button id="a">Edit</button><button id="b">Edit</button><button id="c">Edit</button></section><button id="goal">Continue</button>';
function test(name,steps,status,init=()=>{},change=()=>{}){
 const w=new JSDOM(markup,{runScripts:'outside-only'}).window,d=w.document;
 init(d);const read=w.eval('('+src+')')('goal');let r;
 for(const [i,id] of steps.entries()){
  if(i)change(d);
  if(id)d.getElementById(id).focus();
  r=read();if(i<steps.length-1)assert.equal(r.status,'pending',name);
 }
 assert.equal(r.status,status,name);console.log(name,JSON.stringify(r));w.close();return r;
}
const loop=['a','b','a','b','a'];
assert.equal(test('two laps',loop,'repeated').period,2);
assert.equal(test('one stop',['a','a','a'],'repeated').period,1);
assert.equal(test('same labels',['a','b','c','goal'],'reached').distinct,4);
test('late arrival',['a','b','a','b','goal'],'reached');
test('already there',['goal'],'reached');
test('no focus',[null],'unknown');
test('hidden',['a'],'unknown',d=>d.querySelector('#goal').hidden=true);
test('disabled',['a'],'unknown',d=>d.querySelector('#goal').disabled=true);
test('ambiguous',['a'],'unknown',d=>d.body.append(d.querySelector('#goal').cloneNode(true)));
test('replaced',['a','b'],'unknown',undefined,d=>d.querySelector('#goal').outerHTML='<button id="goal">New</button>');
function modal(d){const m=d.querySelector('section');m.setAttribute('role','dialog');m.setAttribute('aria-modal','true');return m}
test('outside dialog',['a'],'different_modal_scope',modal);
test('inside dialog',['a','b','goal'],'reached',d=>modal(d).append(d.querySelector('#goal')));
test('dialog loop',loop,'repeated',d=>modal(d).append(d.querySelector('#goal')));
