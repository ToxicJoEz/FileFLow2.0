import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {transformSync} from 'rolldown/experimental';
let source=readFileSync(new URL('../src/components/DashboardStatistics.jsx',import.meta.url),'utf8').replace(/^import.*;\r?\n/gm,'').replace('export default function','function');
const result=transformSync('dashboard.jsx',source,{jsx:{runtime:'classic'}});assert.equal(result.errors.length,0);
const sample={totals:{filesProcessed:100,timedSearches:10,durationMs:5000},statuses:{success:9},formats:{pdf:{processed:40},xlsx:{processed:25},docx:{processed:15},txt:{processed:10},csv:{processed:6},pptx:{processed:4}}};
function render(data=sample,busy=false){const state=[{actor:'example',data},'',busy,0];let i=0;const context={React:{Fragment:'fragment',createElement:(type,props,...children)=>typeof type==='function'?type({...props,children}):({type,props:props||{},children})},useState:()=>[state[i++],()=>{}],useEffect:()=>{},useAuthStore:fn=>fn({user:{_id:'example'}})};for(const name of ['RefreshCw','Search','Files','Gauge','Clock3','Timer','CircleCheck','CalendarDays','FileText','FileSpreadsheet','Presentation','File'])context[name]=()=>null;vm.runInNewContext(result.code+'\nglobalThis.render=DashboardStatistics;',context);return context.render();}
function nodes(t){if(Array.isArray(t))return t.flatMap(nodes);return t&&typeof t==='object'?[t,...nodes(t.children)]:[];}
function text(t){if(Array.isArray(t))return t.map(text).join(' ');return t&&typeof t==='object'?text(t.children):String(t??'');}
const tree=render(),list=nodes(tree),words=text(tree);assert.equal(list.filter(n=>n.type==='article').length,2);
for(const removed of ['YOUR ACCOUNT ACTIVITY','All recorded activity','File types searched','Search modes','RESULT PASSAGES'])assert.ok(!words.includes(removed));
for(const expected of ['Searches','Matching files','Files searched','PDF','Excel','Word','Text','40.0%','25.0%','15.0%','10.0%','Other formats'])assert.ok(words.includes(expected),expected);
const bar=list.find(n=>n.props.className==='account-stats__bar');assert.equal(nodes(bar).filter(n=>n.props.style?.width).reduce((sum,n)=>sum+parseFloat(n.props.style.width),0),100);
const empty=text(render({totals:{},formats:{}}));assert.ok(!empty.includes('NaN'));assert.ok(empty.includes('No file data yet'));
const loading=nodes(render(sample,true));assert.ok(loading.some(n=>n.props.className==='stat-placeholder'));assert.ok(!loading.some(n=>n.props.style?.width));
console.log('Dashboard: two cards, top-four percentages, remainder, empty/loading states and removed copy passed.');
// Both total and average use seconds, then minutes, then hours.
for (const [durationMs, expected] of [[719,'0.7 s'],[746,'0.7 s'],[1500,'1.5 s'],[60000,'1 min'],[90000,'1.5 min'],[3600000,'1 h'],[5400000,'1.5 h']]) {
  const output=nodes(render({totals:{durationMs,timedSearches:1},formats:{}}))
    .filter(n=>n.props.className==='account-stats__value').map(text);
  assert.equal(output.filter(value=>value===expected).length,2,`Total and average should both show ${expected}`);
}
console.log('Dashboard timing: seconds, minutes and hours passed for total and average.');
