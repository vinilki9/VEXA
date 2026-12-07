// Unit-test the gesture policy and event wiring with mock DOM/React. Not a real browser test.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
let ts;
try { ts = require('../dispatcher/node_modules/typescript'); } catch { ts = require('typescript'); }
let total = 0;
function test(name, fn) { fn(); total++; console.log('PASS', name); }
class Element {
  constructor(parentElement = null, excluded = false, scrollTop = 0) { Object.assign(this,{parentElement,excluded,scrollTop}); }
  closest(selector) { for (let p = this; p; p = p.parentElement) if(p.excluded) return p; return null; }
}
for (const project of ['dispatcher','platform-admin']) {
  const file=path.join(__dirname,'..',project,'src','useListRefresh.ts');
  const {outputText}=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}});
  let now=0; const document={scrollingElement:{scrollTop:0}}; const window={scrollY:0}; const exports={};
  vm.runInNewContext(outputText,{exports,require:(m)=>{assert.equal(m,'react');return {useRef:(v)=>({current:v})}},Element,document,window,Date:{now:()=>now},Math});
  const {isRefreshGesture,useListRefresh}=exports;
  test(`${project}: valid vertical swipe`,()=>assert.equal(isRefreshGesture(5,100,300),true));
  test(`${project}: horizontal swipe rejected`,()=>assert.equal(isRefreshGesture(100,85,300),false));
  test(`${project}: upward swipe rejected`,()=>assert.equal(isRefreshGesture(0,-100,300),false));
  test(`${project}: small and long gestures rejected`,()=>{assert.equal(isRefreshGesture(0,40,300),false);assert.equal(isRefreshGesture(0,100,1600),false)});
  const root=new Element(), list=new Element(root), map=new Element(root,true), mapChild=new Element(map), scrolled=new Element(root,false,40);
  function simulate({target=list,disabled=false,multi=false,cancel=false,scroll=0,id=1,dy=110}={}) {
    let calls=0; const handlers=useListRefresh(()=>calls++,disabled); document.scrollingElement.scrollTop=scroll; now=100;
    const touch={clientX:0,clientY:0,identifier:1};
    handlers.onTouchStart({target,currentTarget:root,touches:[touch]});
    if(multi) handlers.onTouchMove({target,touches:[touch,{identifier:2}]});
    if(cancel) handlers.onTouchCancel();
    now=400; handlers.onTouchEnd({target,currentTarget:root,touches:[],changedTouches:[{clientX:0,clientY:dy,identifier:id}]});
    return calls;
  }
  test(`${project}: list reload once`,()=>assert.equal(simulate(),1));
  test(`${project}: map and descendants excluded`,()=>{assert.equal(simulate({target:map}),0);assert.equal(simulate({target:mapChild}),0)});
  test(`${project}: scrolled document and container excluded`,()=>{assert.equal(simulate({scroll:100}),0);assert.equal(simulate({target:scrolled}),0)});
  test(`${project}: multitouch excluded`,()=>assert.equal(simulate({multi:true}),0));
  test(`${project}: disabled, cancellation, wrong finger`,()=>{assert.equal(simulate({disabled:true}),0);assert.equal(simulate({cancel:true}),0);assert.equal(simulate({id:2}),0)});
}
console.log(`${total} checks passed`);
