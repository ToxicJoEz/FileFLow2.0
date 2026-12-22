import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {transformSync} from 'rolldown/experimental';

function renderModule(file,role,name,props={}) {
  let source=readFileSync(new URL(file,import.meta.url),'utf8');
  const iconImport=source.match(/import\s*\{([^}]+)\}\s*from 'lucide-react'/);
  const icons=iconImport?iconImport[1].split(',').map(item=>item.trim().split(/\s+as\s+/).pop()).filter(Boolean):[];
  source=source.replace(/^import[\s\S]*?from ['"][^'"]+['"];\r?\n/gm,'')
    .replaceAll('import.meta.env.PROD','false')
    .replace('export default function','function');
  const noop=()=>{};
  const context={React:{createElement:(type,props,...children)=>({type,props,children}),useState:()=>[false,noop]},
    useState:()=>[false,noop],useEffect:noop,useReducedMotion:()=>false,useLocation:()=>({pathname:'/'}),useNavigate:()=>noop,
    useAuthStore:selector=>selector({user:{role,name:'Test'},logoutUser:noop}),useSettingsStore:()=>({animatedBackground:false,toggleAnimatedBackground:noop}),
    getAdminNavItems:user=>user?.role==='admin'?[{icon:'Activity',label:'Admin Logs',path:'/admin/logs'}]:[],
    motion:new Proxy({},{get:(_,key)=>'motion.'+String(key)}),AnimatePresence:'AnimatePresence',LayoutGroup:'LayoutGroup',Navigate:'Navigate',
    localStorage:{getItem:()=>null},...Object.fromEntries(icons.map(icon=>[icon,icon]))};
  const transformed=transformSync('component.jsx',source,{jsx:{runtime:'classic'}});
  assert.equal(transformed.errors.length,0);
  vm.runInNewContext(transformed.code+`\nglobalThis.component=${name};`,context);
  return context.component(props);
}

for(const component of ['Sidebar','TopRibbon','FloatingDock']) {
  const file=`../src/components/layout/${component}.jsx`;
  assert.ok(!JSON.stringify(renderModule(file,'user',component)).includes('Admin Logs'),`${component}: user navigation`);
  assert.ok(JSON.stringify(renderModule(file,'admin',component)).includes('Admin Logs'),`${component}: admin navigation`);
}
const denied=renderModule('../src/components/AdminRoute.jsx','user','AdminRoute',{children:'PRIVATE_LOG_PAGE'});
assert.equal(denied.type,'Navigate');assert.equal(denied.props.to,'/');
assert.equal(renderModule('../src/components/AdminRoute.jsx','admin','AdminRoute',{children:'PRIVATE_LOG_PAGE'}),'PRIVATE_LOG_PAGE');
console.log('Admin access: all three nav layouts hide logs for users; direct route requires admin role.');
