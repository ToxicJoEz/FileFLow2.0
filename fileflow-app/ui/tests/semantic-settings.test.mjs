// Status text for background preparation; the component logic itself is plain API calls.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { transformSync } from 'rolldown/experimental';

const source = readFileSync(new URL('../src/components/SemanticPerformanceSettings.jsx', import.meta.url), 'utf8')
  .replace(/^import[\s\S]*?from ['"][^'"]+['"];\r?\n/gm, '')
  .replace(/export default function/, 'function').replace(/export function/g, 'function');
const { code, errors } = transformSync('settings.jsx', source, { jsx: { runtime: 'classic' } });
assert.equal(errors.length, 0);
const context = vm.createContext({ Date, React: { createElement: () => null }, useState() {}, useEffect() {}, useCallback(f) { return f; }, getPy() {} });
vm.runInContext(code + '\nglobalThis.describe = describeBackground;', context);
const describe = context.describe;
assert.equal(describe(null), '');
assert.equal(describe({state: 'waiting'}), 'Waiting until the PC is idle');
assert.equal(describe({state: 'preparing', filesDone: 3, filesTotal: 10}), 'Preparing files · 3/10 files');
assert.equal(describe({state: 'preparing', filesDone: 0, filesTotal: 0}), 'Preparing files');
assert.match(describe({state: 'ready', lastFinished: 1762500000}), /^Up to date · last checked /);
assert.equal(describe({state: 'ready', lastFinished: null}), 'Up to date');
assert.equal(describe({state: 'paused'}), 'Paused while you search');
console.log('Semantic settings: background status text passed.');
