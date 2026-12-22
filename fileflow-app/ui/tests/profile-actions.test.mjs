import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { transformSync } from 'rolldown/experimental';

let source = readFileSync(new URL('../src/pages/Profile.jsx', import.meta.url), 'utf8')
  .replace(/^import[\s\S]*?from ['"][^'"]+['"];\r?\n/gm, '')
  .replace('export default function Profile', 'function Profile');
// Expose the component's existing actions without rendering its presentation tree.
source = source.slice(0, source.indexOf('  const initial =')) +
  '\nreturn {handleRemoveAvatar,handleDeleteAccount,loading,messages};\n}';
const {code,errors} = transformSync('Profile.jsx',source,{jsx:{runtime:'classic'}});
assert.equal(errors.length,0);
let cursor=0;
const states=[];
const context=vm.createContext({
  useState(initial){const i=cursor++;if(!(i in states))states[i]=initial;return[states[i],value=>{states[i]=typeof value==='function'?value(states[i]):value;}];},
  useRef:()=>({current:null}),useEffect:()=>{},useLocation:()=>({hash:''}),
  useAuthStore:()=>({user:{name:'Test'},deleteAvatar:async()=>({success:false,message:'Avatar deletion failed'}),deleteAccount:async()=>({success:false,message:'Account deletion failed'})}),
});
vm.runInContext(code+'\nglobalThis.renderProfile=Profile;',context);
const render=()=>{cursor=0;return context.renderProfile();};
await render().handleRemoveAvatar();
assert.equal(render().messages.avatar.type,'error');
assert.equal(render().messages.avatar.text,'Avatar deletion failed');
await render().handleDeleteAccount();
assert.equal(render().loading.delete,false);
assert.equal(render().messages.delete.text,'Account deletion failed');
console.log('Profile actions: avatar/account failures remain visible and loaders reset.');
