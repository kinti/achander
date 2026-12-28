const {JSDOM}=require('jsdom'),assert=require('node:assert/strict');
const code=require('fs').readFileSync(0,'utf8');
for(const [expected,change] of [
 ['no_initial_focus',()=>{}],['unchanged',()=>{}],['lost',a=>a.blur()],
 ['moved',(a,b)=>b.focus()],['removed_without_target',a=>a.remove()],
 ['removed_with_target',(a,b)=>{a.remove();b.focus()}]]){
 const w=new JSDOM('<button>A</button><button>B</button>',{runScripts:'outside-only'}).window;
 const [a,b]=w.document.querySelectorAll('button');
 if(expected!=='no_initial_focus')a.focus();
 const read=w.eval('('+code+')')();change(a,b);
 assert.equal(read(),expected);console.log(expected);w.close();
}
const w=new JSDOM('<div></div>',{runScripts:'outside-only'}).window;
const tree=w.document.querySelector('div').attachShadow({mode:'open'});
tree.innerHTML='<button>A</button><button>B</button>';
tree.firstChild.focus();const read=w.eval('('+code+')')();tree.lastChild.focus();
assert.equal(read(),'moved');console.log('Open shadow focus OK');w.close();
