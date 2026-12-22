const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = readFileSync(process.argv[2] || require('node:path').join(__dirname, '../src/store/useAuthStore.js'), 'utf8').replace(/^import .*;\r?\n/gm, '').replace('export const useAuthStore', 'const useAuthStore');
async function scenario(response, error) {
  const tokens = new Map();
  let deleted = 0, store;
  const context = { console, window:{addEventListener(){}}, localStorage:{setItem:(k,v)=>tokens.set(k,v),removeItem:k=>tokens.delete(k)},
    create:(fn)=>{let state; const set=patch=>Object.assign(state,patch); const get=()=>state; state=fn(set,get); store=state; return {getState:get};},
    getPy:async()=>({get_auth_token:async()=>'saved-token',delete_auth_token:async()=>{deleted++;}}),
    getMe:async()=>{if(error)throw error;return {data:response};} };
  vm.runInNewContext(source, context);
  await store.initAuth();
  return {store,deleted,tokens};
}
(async()=>{
  let result=await scenario(null);
  assert.equal(result.store.isAuthenticated,false);assert.equal(result.deleted,1);
  result=await scenario({name:'Person'});
  assert.equal(result.store.isAuthenticated,true);assert.equal(result.deleted,0);
  for(const error of [new Error('offline'), {response:{status:500}}, {response:{status:429}}]) {
    result=await scenario(null,error);
    assert.equal(result.deleted,0);assert.equal(result.tokens.get('token'),'saved-token');
    assert.equal(result.store.isAuthenticated,false);
  }
  for(const status of [401,403]) {
    result=await scenario(null,{response:{status}});assert.equal(result.deleted,1);
  }
  console.log('Desktop auth: 7 session scenarios passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
