import assert from 'node:assert/strict';
import { readHomeShortcuts } from '../src/utils/homeShortcuts.js';
assert.deepEqual(readHomeShortcuts(null), ['search', 'dashboard', 'profile']);
assert.deepEqual(readHomeShortcuts('not JSON'), ['search', 'dashboard', 'profile']);
assert.deepEqual(readHomeShortcuts('{}'), ['search', 'dashboard', 'profile']);
assert.deepEqual(readHomeShortcuts('["search","reindex","updates"]'), ['search', 'settings']);
assert.deepEqual(readHomeShortcuts('["profile","profile","unknown",null,5,"dashboard"]'), ['profile', 'dashboard']);
assert.deepEqual(readHomeShortcuts('[]'), []);
console.log('Home shortcuts: migration, deduplication, invalid storage and empty preferences passed.');
