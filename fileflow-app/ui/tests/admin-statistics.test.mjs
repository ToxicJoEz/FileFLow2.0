import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {transformSync} from 'rolldown/experimental';

let source=readFileSync(new URL('../src/components/AdminAccountStatistics.jsx',import.meta.url),'utf8');
source=source.replace(/^import.*;\r?\n/gm,'').replace('export default function','function');
const transformed=transformSync('statistics.jsx',source,{jsx:{runtime:'classic'}});
assert.equal(transformed.errors.length,0);
const account={_id:'111111111111111111111111',name:'Example user',handle:'example'};
function render({actor='',stats=null,loading=false,error='',query='',area='search'}={}) {
  // useState order in the component: query, accounts, searchError, searchLoading.
  const state=[query,[account],'',false];let index=0;const selected=[];
  const context={React:{Fragment:'Fragment',createElement:(type,props,...children)=>({type,props,children})},
    useState:()=>[state[index++],()=>{}],useEffect:()=>{},useRef:value=>({current:value}),useRememberedShape:()=>undefined,Skeleton:'Skeleton',
    findLogAccounts:async()=>[],
    // The account totals come from the cached query hook.
    useAdminAccountStatistics:()=>({data:error?undefined:stats,isPending:loading,isError:Boolean(error),refetch(){}})};
  vm.runInNewContext(transformed.code+'\nglobalThis.component=AdminAccountStatistics;',context);
  // Render nested function components (AccountTotals) so the test sees their output.
  const expand=node=>Array.isArray(node)?node.map(expand):node&&typeof node==='object'?
    (typeof node.type==='function'?expand(node.type({...node.props,children:node.children})):{...node,children:expand(node.children)}):node;
  const tree=expand(context.component({area,actor,onSelect:id=>selected.push(id),refresh:0}));
  return {tree,selected};
}
function nodes(tree){
  if(Array.isArray(tree))return tree.flatMap(nodes);
  if(!tree||typeof tree!=='object')return [];
  return [tree,...nodes(tree.children)];
}
const blank=render();
assert.equal(nodes(blank.tree).some(node=>node.type==='button'&&node.props['aria-pressed']!==undefined),false);
const whitespace=render({query:'   '});
assert.equal(nodes(whitespace.tree).some(node=>node.type==='button'&&node.props['aria-pressed']!==undefined),false);
const initial=render({query:'example'});
const picker=nodes(initial.tree).find(node=>node.type==='button'&&node.props['aria-pressed']===false);
picker.props.onClick();assert.deepEqual(initial.selected,[account._id]);
assert.ok(JSON.stringify(initial.tree).includes('Find an account'));
const missing=render({actor:account._id});
assert.ok(JSON.stringify(missing.tree).includes('No totals yet'));
assert.ok(JSON.stringify(render({actor:account._id,error:'Cannot load'}).tree).includes('Unable to load persistent statistics'));
const populated=render({actor:account._id,stats:{trackingSince:'2026-10-29T00:00:00Z',
  totals:{searches:5,filesProcessed:20,keywordCount:7,keywordCountKnownSearches:3},
  statuses:{success:4,cancelled:1},formats:{pdf:{processed:20,matched:2,failed:1,passages:4}},modes:{standard:{content:5}}}});
const text=JSON.stringify(populated.tree);
assert.ok(text.includes('Keyword'));assert.ok(text.includes('PDF'));
assert.ok(text.includes('File attempts across searches, not unique files'));
assert.ok(text.includes('Older clients may omit counts'));
nodes(populated.tree).find(node=>node.type==='button'&&node.children.includes('Clear account filter')).props.onClick();
assert.deepEqual(populated.selected,['']);
console.log('Admin statistics: account selection/clear, empty/error states, numeric totals, formats and count coverage passed.');

// PDF to CAD: its own empty state and lifetime totals, never mixed with the PDF editing view.
const cad={runs:4,failures:1,filesProcessed:9,filesFailed:1,filesWritten:8,pagesIn:30,pagesOut:28,pagesScanned:5,pagesFailed:2,textsOut:400,unsureWords:3,
  durationMs:40000,timed:4,statuses:{success:3,partial_failure:1},colours:{smart:3,black:1},scales:{paper:4},options:{readScans:4}};
const noCad=JSON.stringify(render({actor:account._id,area:'cad',stats:{editing:{trackingSince:'2026-12-01T00:00:00Z',totals:{edits:2}}}}).tree);
assert.ok(noCad.includes('No PDF to CAD totals yet'));
const withCad=JSON.stringify(render({actor:account._id,area:'cad',stats:{editing:{trackingSince:'2026-12-01T00:00:00Z',lastConvertAt:'2026-12-20T00:00:00Z',totals:{},cad}}}).tree);
for(const expected of ['Conversions','DXF files written','Scanned pages read','Smart colours','Read scanned pages','partial failure'])assert.ok(withCad.includes(expected),expected);
assert.ok(withCad.includes('"28"')||withCad.includes('28'));
// An account with conversions only has no PDF editing totals to show.
const editsOnly=JSON.stringify(render({actor:account._id,area:'pdf',stats:{editing:{trackingSince:'2026-12-01T00:00:00Z',totals:{},cad}}}).tree);
assert.ok(editsOnly.includes('No PDF editing totals yet'));
console.log('Admin statistics: PDF to CAD totals and empty states passed.');
