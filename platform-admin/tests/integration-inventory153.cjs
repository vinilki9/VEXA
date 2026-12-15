const fs=require('fs'), path=require('path'), assert=require('assert/strict'), ts=require('typescript'), vm=require('vm');
const src=path.resolve(__dirname,'../src');
for(const file of ['App.tsx','Integrations.tsx','integrationInventory.ts']) {
 const ast=ts.createSourceFile(file,fs.readFileSync(path.join(src,file),'utf8'),ts.ScriptTarget.Latest,true,file.endsWith('.tsx')?ts.ScriptKind.TSX:ts.ScriptKind.TS);
 assert.equal(ast.parseDiagnostics.length,0,file);
}
const text=fs.readFileSync(path.join(src,'integrationInventory.ts'),'utf8');
const mod={exports:{}};
vm.runInNewContext(ts.transpileModule(text,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS}}).outputText,{exports:mod.exports});
const parse=mod.exports.parseIntegrationInventory;
const ids=['map','routing','payments','payouts','sms','push','documents','analytics'];
const good={schema_version:'vexa.integration-inventory.v1',read_only:true,items:ids.map((id,i)=>({id,title:id,preparation:i<2?'local_candidate':i<5?'deferred':'unverified',activation_deferred:i>=2&&i<5,management_enabled:false,live_status:'not_verified'}))};
let count=0;
assert.equal(parse(good).length,8); count++;
const extra=structuredClone(good);extra.items[0].secret='test-only';assert.equal('secret' in parse(extra)[0],false);count++;
for(const mutate of [x=>x.read_only=false,x=>x.schema_version='unknown',x=>x.items.pop(),x=>x.items[1].id='map',x=>x.items[0].management_enabled=true,x=>x.items[0].live_status='connected',x=>x.items[2].activation_deferred=false,x=>x.items[0].preparation='deferred',x=>x.items[0].title={}]) {
 const bad=structuredClone(good);mutate(bad);assert.throws(()=>parse(bad));count++;
}
const ui=fs.readFileSync(path.join(src,'Integrations.tsx'),'utf8');assert(ui.includes('method: \'GET\''));assert(ui.includes('controller.abort()'));assert(!/method:\s*['"](?:POST|PUT|PATCH|DELETE)/.test(ui));count++;
console.log(`${count} checks passed; TSX parsed, no browser/React build asserted`);
