// Behavioral hook tests with a deterministic React-state harness; no browser/API calls.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { transformSync } from 'rolldown/experimental';

const source = readFileSync(new URL('../src/hooks/useSearchEngine.jsx', import.meta.url), 'utf8')
  .replace(/^import[\s\S]*?from ['"][^'"]+['"];\r?\n/gm, '')
  .replace(/^export (const|function) /gm, '$1 ');
const { code, errors } = transformSync('hook.jsx', source, { jsx: { runtime: 'classic' } });
assert.equal(errors.length, 0);

function harness(api) {
  const states = [], refs = [], effects = [];
  let cursor = 0, refCursor = 0, mounted = false;
  const window = { pywebview: { api } };
  const context = vm.createContext({
    console, window, performance, atob, Date, Math, setTimeout, clearTimeout,
    navigator: { clipboard: { writeText: async () => {} } },
    React: { createElement: (...args) => args },
    useState(initial) { const i = cursor++; if (!(i in states)) states[i] = typeof initial === 'function' ? initial() : initial;
      return [states[i], value => { states[i] = typeof value === 'function' ? value(states[i]) : value; }]; },
    useRef(initial) { const i = refCursor++; return refs[i] ||= { current: initial }; },
    useEffect(effect) { if (!mounted) effects.push(effect); },
    useSearchParams: () => [new URLSearchParams(), () => {}],
  });
  vm.runInContext(code + '\nglobalThis.renderHook = useSearchEngine;', context);
  const render = () => { cursor = 0; refCursor = 0; const result = context.renderHook();
    if (!mounted) { mounted = true; effects.forEach(effect => effect()); } return result; };
  return { render, window };
}

let release;
let activeId;
const calls = [];
const api = {
  run_search: (...args) => { activeId = args[4]; calls.push(args); return new Promise(resolve => { release = resolve; }); },
  cancel_search: async () => true,
  open_file: async () => ({error:'Cannot open file'}),
  show_in_explorer: async () => ({error:'Cannot reveal file'}),
  select_folder: async () => ({error:'Folder dialog failed'}),
  select_files: async () => ({error:'File dialog failed'}),
};
const {render, window} = harness(api);
let engine = render();
engine.setKeywords(['alpha']); engine.setTargetPaths(['sample.txt']);
engine = render();
let pending = engine.executeSearch();
assert.equal(calls.length,1);
await render().executeSearch();
assert.equal(calls.length,1, 'double clicks must not start overlapping searches');
const result = {file:'sample.txt',matches:[{keyword:'alpha',context:'alpha',location:'Line 1'}]};
window.addSearchResult(result, false, 'stale-search');
assert.equal(render().results.length,0);
window.addSearchResult(result, false, activeId);
assert.equal(render().results.length,1);
release({files:[result,{file:'broken.docx',error:'Corrupt document'}]});
await pending;
assert.equal(render().results.length,1, 'stream/final reconciliation must not duplicate files');
assert.match(render().errorMsg,/broken.docx.*Corrupt document/);

pending = render().executeSearch();
engine = render(); engine.handleClear();
window.addSearchResult(result,false,activeId);
release({files:[result]}); await pending;
engine = render();
assert.equal(engine.results.length,0);
assert.equal(engine.selectedFile,null);
assert.equal(engine.hasSearched,false);
assert.equal(engine.isSearching,false);
await engine.handleOpenFile('missing.txt');
assert.equal(render().errorMsg,'Cannot open file');
await engine.handleShowInExplorer('missing.txt');
assert.equal(render().errorMsg,'Cannot reveal file');
await engine.handleSelectFolder();
assert.equal(render().errorMsg,'Folder dialog failed');
await engine.handleSelectFiles();
assert.equal(render().errorMsg,'File dialog failed');
assert.equal(Array.isArray(render().targetPaths),true);

// Semantic: streamed snapshots replace the list, keep the selection, and the final ranking wins.
const b64 = files => Buffer.from(unescape(encodeURIComponent(JSON.stringify(files))), 'binary').toString('base64');
const hit = (file, score, text='passage') => ({file, score, matches:[{keyword:'semantic', context:text, location:'Line 1'}]});
engine = render(); engine.setSearchType('semantic'); engine.setKeywords(['replayability']); engine.setTargetPaths(['folder']); render();
const before = calls.length;
pending = render().executeSearch();
assert.equal(calls.length, before + 1, 'semantic search started');
window.replaceSearchResults(b64([hit('a.txt',0.9),hit('b.txt',0.8)]), 'stale-search');
assert.equal(render().results.length,0, 'stale snapshots are ignored');
window.replaceSearchResults(b64([hit('a.txt',0.9,'café ☕'),hit('b.txt',0.8)]), activeId);
engine = render();
assert.deepEqual(JSON.parse(JSON.stringify(engine.results.map(r=>[r.path,r.score]))),[['a.txt',0.9],['b.txt',0.8]]);
assert.equal(engine.results[0].snippet,'café ☕', 'unicode survives base64');
engine.setSelectedFile(engine.results[1]);
window.replaceSearchResults(b64([hit('c.txt',0.95),hit('b.txt',0.85)]), activeId);
engine = render();
assert.deepEqual(JSON.parse(JSON.stringify(engine.results.map(r=>r.path))),['c.txt','b.txt'], 'a snapshot replaces rather than appends');
assert.equal(engine.selectedFile.path,'b.txt', 'selection survives a snapshot');
assert.equal(engine.selectedFile.score,0.85);
release({files:[hit('d.txt',0.7),hit('c.txt',0.96)]}); await pending;
engine = render();
assert.deepEqual(JSON.parse(JSON.stringify(engine.results.map(r=>r.path))),['c.txt','d.txt'], 'final semantic ranking replaces streamed results');
assert.equal(engine.selectedFile.path,'c.txt', 'selection moves to the top result when its file dropped out');
assert.equal(typeof window.replaceSearchResults,'function');
console.log('Search hook: semantic snapshots replace results and keep selection.');
console.log('Search hook: streaming, stale callbacks, double clicks, clear, errors and file actions passed.');
