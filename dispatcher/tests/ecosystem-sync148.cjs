const fs=require('fs'), path=require('path'), assert=require('assert'), ts=require('typescript'), vm=require('vm');
const file=path.resolve(__dirname,'../src/main.tsx');
const ast=ts.createSourceFile(file,fs.readFileSync(file,'utf8'),ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX);
assert.equal(ast.parseDiagnostics.length,0);
const app=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='App');
const logout=app.body.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='logout');
const base=ast.statements.find(n=>ts.isVariableStatement(n)&&n.declarationList.declarations.some(d=>d.name.getText(ast)==='API_BASE')).declarationList.declarations[0].initializer.getText(ast);
for (const [ADMIN_MODE,configured,expected] of [[false,'',''],[false,'https://example.invalid/','https://example.invalid'],[false,'https://example.invalid///','https://example.invalid'],[true,'https://example.invalid/','']]) {
  const calls=[];
  const ctx={ADMIN_MODE,importMeta:{env:{VITE_API_BASE_URL:configured}},liveToken:{current:'test-token'},authEpoch:{current:0},requestEpoch:{current:{orders:0,drivers:0,passengers:0}},window:{location:{}},tokenStorage:{removeItem(){}},TOKEN_KEY:'test',fetch:(url,opts)=>{calls.push([url,opts]);return Promise.resolve({ok:true})}};
  for(const name of ['setLoading','setDriversLoading','setSessionChecking','setActiveSection','setOrderQuery','setDriverQuery','setPassengerQuery','setOrderFilter','setToken','setDispatcher','setOrders','setDrivers','setPassengerLocations','setError','closeDetails'])ctx[name]=()=>{};
  const js=ts.transpileModule(`const API_BASE=${base.replace('import.meta','importMeta')};\n${logout.getText(ast)}\nlogout();`,{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText;
  vm.runInNewContext(js,ctx);assert.equal(calls.length,1);assert.equal(calls[0][0],expected+'/api/v1/auth/sessions/logout');assert.equal(calls[0][1].headers.Authorization,'Bearer test-token');assert.equal(ctx.liveToken.current,null);
}
let menu;
function visit(n){if(ts.isJsxOpeningElement(n)&&n.tagName.getText(ast)==='a'&&n.attributes.properties.some(a=>ts.isJsxAttribute(a)&&a.name.getText(ast)==='href'&&a.initializer?.text==='#legal'))menu=n;ts.forEachChild(n,visit);}
visit(ast);assert(menu);const attr=menu.attributes.properties.find(a=>a.name?.getText(ast)==='className');
const expr=attr.initializer.expression.getText(ast);
for(const section of ['pricing','legal','overview'])assert.equal(vm.runInNewContext(expr,{activeSection:section}),section==='legal'?'active':'');
console.log('7 dispatcher runtime-expression checks passed');
