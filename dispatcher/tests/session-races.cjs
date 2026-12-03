const fs = require('fs'), vm = require('vm'), assert = require('assert');
const path = require('path'), ts = require('typescript');
const filename = path.resolve(__dirname, '../src/main.tsx');
const source = fs.readFileSync(filename, 'utf8');
const ast = ts.createSourceFile(filename, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
const app = ast.statements.find(node => ts.isFunctionDeclaration(node) && node.name.text === 'App');
const declarations = app.body.statements.filter(node => ts.isVariableStatement(node) &&
  node.declarationList.declarations.some(part => ['loadOrders','loadDriverLocations'].includes(part.name.text)));
const errorClass = ast.statements.find(node => ts.isClassDeclaration(node) && node.name.text === 'ApiError');
const snippet = [errorClass, ...declarations].map(node => node.getText(ast)).join('\n')
  + '\nglobalThis.testLoadOrders=loadOrders;globalThis.testLoadDrivers=loadDriverLocations;globalThis.TestError=ApiError;';
const js = ts.transpileModule(snippet, {compilerOptions: {target:ts.ScriptTarget.ES2020,
  module:ts.ModuleKind.CommonJS}}).outputText;
function context() {
  const calls = [], writes = [], liveToken = {current:'a'}, requestEpoch = {current:{orders:0,drivers:0}};
  const ctx = {CITY_CODE:'city',liveToken,requestEpoch,useCallback: fn=>fn,
    apiRequest: () => new Promise((resolve,reject) => calls.push({resolve,reject})),
    logout: () => {liveToken.current = null;writes.push(['logout']);}};
  for (const name of ['setOrders','setDrivers','setLoading','setDriversLoading','setError','setDriversError','setSessionError']) {
    ctx[name] = value => writes.push([name,value]);
  }
  vm.runInNewContext(js,ctx);
  return {ctx,calls,writes,liveToken};
}
(async () => {
  {
    const {ctx,calls,writes} = context();
    const first = ctx.testLoadOrders('a'), second = ctx.testLoadOrders('a');
    calls[1].resolve([{id:'new'}]); await second;
    calls[0].resolve([{id:'old'}]); await first;
    assert.deepStrictEqual(writes.filter(row=>row[0]==='setOrders'),[['setOrders',[{id:'new'}]]]);
  }
  {
    const {ctx,calls,writes,liveToken} = context();
    const pending = ctx.testLoadOrders('a');
    liveToken.current='b';const before=writes.length;
    calls[0].resolve([{id:'old-account'}]);await pending;
    assert.equal(writes.length,before);
  }
  {
    const {ctx,calls,writes,liveToken} = context();
    const pending=ctx.testLoadDrivers('a');
    liveToken.current='b';const before=writes.length;
    calls[0].reject(new ctx.TestError(403,'old denial'));await pending;
    assert.equal(writes.length,before);
  }
  {
    const {ctx,calls,writes} = context();
    const pending=ctx.testLoadOrders('a');
    calls[0].reject(new ctx.TestError(401,'expired'));await pending;
    assert(writes.some(row=>row[0]==='logout'));
  }
  console.log('4 support-panel races checked on transformed actual callbacks');
})().catch(error=>{console.error(error);process.exit(1)});
