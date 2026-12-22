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

const helpers = new Function('ctx', code.replace(/\bfunction useSearchEngine[\s\S]*$/, '') + '\nreturn { matchPage, previewTerms, mapFailure, FILE_TYPE_FILTERS };');
const { matchPage, previewTerms, mapFailure, FILE_TYPE_FILTERS } = helpers();

// Matching page for PDF previews.
assert.equal(matchPage({ location: 3 }), 3);
assert.equal(matchPage({ location: '7' }), 7);
assert.equal(matchPage({ location: 'Pages 4-5' }), 4);
assert.equal(matchPage({ location: 'Line 2' }), null);
assert.equal(matchPage({ page: 2 }), 2);

// Highlights: the text each match really hit, fuzzy spellings and semantic passages.
const terms = previewTerms({ allMatches: [
  { keyword: 'invoice', context: 'the [HIGHLIGHT]Invoice[/HIGHLIGHT] and [HIGHLIGHT]invoice[/HIGHLIGHT]' },
  { keyword: 'invoice', context: 'an [FUZZY_HIGHLIGHT]invioce[/FUZZY_HIGHLIGHT] here' },
  { keyword: 'late payments', context: 'Customers paid after the due date', semantic: true },
  { keyword: 'total', context: 'no markers' },
] });
assert.deepEqual(JSON.parse(JSON.stringify(terms)), [
  { text: 'Invoice', kind: 'exact' }, { text: 'invioce', kind: 'fuzzy' },
  { text: 'Customers paid after the due date', kind: 'semantic' }, { text: 'total', kind: 'exact' }]);

assert.deepEqual(JSON.parse(JSON.stringify(mapFailure({ file: 'C:\\docs\\scan.pdf', error: 'no text layer', reason: 'scan' }, 0))),
  { id: 'failed-0', name: 'scan.pdf', path: 'C:\\docs\\scan.pdf', folder: false, reason: 'scan', message: 'no text layer' });
assert.equal(mapFailure({ file: '/x/y.doc', error: 'odd', reason: 'something-new' }, 1).reason, 'unreadable');
assert.ok(FILE_TYPE_FILTERS.some(f => f.exts?.includes('.msg')) && FILE_TYPE_FILTERS.some(f => f.exts?.includes('.zip')));

// Failed tab is filled from the final response and cleared by the next search.
let release, activeId;
const calls = [], opened = [], revealed = [];
const api = {
  run_search: (...args) => { activeId = args[4]; calls.push(args); return new Promise(resolve => { release = resolve; }); },
  cancel_search: async () => true,
  open_file: async (p) => { opened.push(p); return {}; },
  show_in_explorer: async (p) => { revealed.push(p); return {}; },
  select_export_path: async () => null,
};
const { render, window } = harness(api);
let engine = render();
engine.setKeywords(['alpha']); engine.setTargetPaths(['folder']);
let pending = render().executeSearch();
assert.equal(calls[0][3].skip_junk, true, 'junk folders are skipped unless the setting is off');
const hit = (file) => ({ file, matches: [{ keyword: 'alpha', context: '[HIGHLIGHT]alpha[/HIGHLIGHT]', location: 2 }] });
release({ files: [hit('a.txt'), hit('b.txt'), { file: 'C:\\x\\scan.pdf', error: 'This PDF is a scan with no text layer', reason: 'scan' },
  { file: 'C:\\locked', error: 'access denied', reason: 'access', folder: true }] });
await pending;
engine = render();
assert.equal(engine.failures.length, 2);
assert.equal(engine.failures[0].reason, 'scan');
assert.equal(engine.failures[1].folder, true);
assert.match(engine.errorMsg, /1 file and 1 folder could not be read.*Failed tab/);

// Dropped files or folders become the target.
window.__fileflowDrop({ paths: ['C:\\Users\\me\\Reports'] });
engine = render();
assert.deepEqual([...engine.targetPaths], ['C:\\Users\\me\\Reports']);
assert.match(engine.dropNotice, /Ready to search Reports/);
window.__fileflowDrop({ paths: [], error: 'FileFlow couldn\'t read where the dropped items are.' });
assert.match(render().errorMsg, /couldn't read/);
window.__fileflowDrop({ paths: ['a', 'b', 'c'] });
assert.match(render().dropNotice, /3 items/);

// Keyboard: arrows move through results, Enter opens, Ctrl+Shift+C copies, Ctrl+Shift+E reveals.
const key = (props) => { const e = { target: {}, preventDefault() { this.prevented = true; }, ...props }; render().handleShortcut(e); return e; };
engine = render();
engine.setSelectedFile(engine.getSortedResults()[0]);
key({ key: 'ArrowDown' });
assert.equal(render().selectedFile.path, 'b.txt');
key({ key: 'ArrowDown' });
assert.equal(render().selectedFile.path, 'b.txt', 'stays on the last result');
key({ key: 'ArrowUp' });
assert.equal(render().selectedFile.path, 'a.txt');
key({ key: 'Enter' });
assert.deepEqual(opened, ['a.txt']);
assert.equal(key({ key: 'Enter', target: { tagName: 'INPUT' } }).prevented, undefined, 'Enter in a text box is left alone');
key({ key: 'E', ctrlKey: true, shiftKey: true });
assert.deepEqual(revealed, ['a.txt']);
key({ key: 'ArrowRight' });
assert.equal(render().rightPaneTab, 'preview');
key({ key: '?' });
assert.equal(render().showShortcuts, true);
key({ key: 'Escape' });
assert.equal(render().showShortcuts, false);
engine = render();
engine.showMatchInPreview({ location: 5 });
assert.equal(render().previewPage, 5);

// A new search clears the Failed tab.
pending = render().executeSearch();
assert.equal(render().failures.length, 0);
assert.equal(calls.length, 2, 'Ctrl+Enter path uses the same search');
release({ files: [] }); await pending;
console.log('Search features: failed tab, drop, shortcuts, PDF page and highlight terms passed.');
