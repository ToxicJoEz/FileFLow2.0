// Size and usage text for the search index settings card.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { transformSync } from 'rolldown/experimental';

const source = readFileSync(new URL('../src/components/TextIndexSettings.jsx', import.meta.url), 'utf8')
  .replace(/^import[\s\S]*?from ['"][^'"]+['"];\r?\n/gm, '')
  .replace(/export default function/, 'function').replace(/export (function|const)/g, '$1');
const { code, errors } = transformSync('settings.jsx', source, { jsx: { runtime: 'classic' } });
assert.equal(errors.length, 0);
const context = vm.createContext({ Number, React: { createElement: () => null }, useState() {}, useEffect() {}, getPy() {} });
vm.runInContext(code + '\nglobalThis.t = {formatBytes, describeIndex, INDEX_LIMITS};', context);
const { formatBytes, describeIndex, INDEX_LIMITS } = context.t;
assert.equal(formatBytes(256 * 1048576), '256 MB');
assert.equal(formatBytes(1073741824), '1 GB');
assert.equal(formatBytes(1.5 * 1073741824), '1.5 GB');
assert.equal(formatBytes(2.5 * 1048576), '2.5 MB');
assert.equal(formatBytes(-1), '—');
assert.equal(describeIndex({files: 1, bytes: 1048576, limitBytes: 1073741824}), '1 file · 1.0 MB of 1 GB used');
assert.equal(describeIndex({files: 1200, bytes: 300 * 1048576, limitBytes: 1073741824}), '1,200 files · 300 MB of 1 GB used');
assert.ok(INDEX_LIMITS.every(limit => limit >= 64 * 1048576 && limit <= 50 * 1073741824), 'every choice is accepted by the engine');
console.log('Search index settings: size text passed.');
