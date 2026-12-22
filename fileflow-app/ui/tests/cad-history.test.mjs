import assert from 'node:assert/strict';
import { cadDestination, cadFacts, cadFileLine, cadProblem, cadSentence, cadSettings, cadTitle } from '../src/components/history/cadHistory.js';
import { CAD_COLOURS, CAD_OPTIONS, CAD_SCALES, CODES, FILTER_KEYS, STAGES, activeChips, emptyFilters, filterGroupsFor, label, quickFiltersFor, sortsFor } from '../src/components/admin-logs/logFormat.js';

// A history entry as engine/cad_activity.py records it.
const entry = {
  kind: 'cad', status: 'partial_failure', state: 'done', fileCount: 12,
  totals: {files: 12, done: 11, partial: 0, failed: 1, stopped: 0, pictures: 2, pages: 40, dxfs: 38, pagesFailed: 2, scanned: 3, texts: 900, unsure: 4},
  output: {mode: 'folder', folder: 'C:/Projects/DXF', keepFolders: true},
  options: {colours: 'smart', scale: 'paper', readScans: true, plottedLettering: true, notesAsParagraphs: false, dimensionObjects: false,
    symbolBlocks: false, smallFiles: false, readPen: false},
};

// The sentence the owner asked for, word for word.
assert.equal(cadSentence(entry), 'PDF to CAD · 12 files → 38 DXF files · 3 scanned pages · 1 failed');
assert.equal(cadTitle({...entry, fileCount: 1, totals: {...entry.totals, dxfs: 1}}), '1 file → 1 DXF file');
assert.deepEqual(cadFacts({...entry, totals: {dxfs: 4}}), []);
assert.deepEqual(cadFacts({...entry, state: 'cancelled', totals: {scanned: 1, partial: 2}}), ['1 scanned page', '2 partly converted', 'stopped']);
assert.deepEqual(cadFacts({...entry, totals: {pagesFailed: 2}}), ['2 pages failed']);
assert.equal(cadProblem(entry), true);
assert.equal(cadProblem({...entry, status: 'success', totals: {dxfs: 3}}), false);
assert.equal(cadProblem({status: 'success', state: 'failed', totals: {}}), true);

// Settings: colours and size always, switches only when they differ from the usual ones.
assert.deepEqual(cadSettings(entry), ['Smart colours', 'Paper size']);
assert.deepEqual(cadSettings({options: {colours: 'black', scale: 'factor', scaleFactor: 100, readScans: false, dimensionObjects: true}}),
  ['All black', 'Scale 1:100', 'Scans not read', 'Dimension objects']);
assert.deepEqual(cadSettings({options: {scale: 'factor', scaleFactor: 0.5}}), ['Smart colours', 'Scale 2:1']);
assert.deepEqual(cadSettings({}), ['Smart colours', 'Paper size']);
assert.equal(cadDestination(entry), 'One chosen folder, keeping sub-folders');
assert.equal(cadDestination({output: {mode: 'beside'}}), 'Beside the original files');

// One file line per converted file.
assert.equal(cadFileLine({status: 'done', pages: 3, outputCount: 3, scanned: 1}), '3 pages → 3 DXF files · 1 scanned');
assert.equal(cadFileLine({status: 'partial', pages: 2, outputCount: 1, pagesFailed: 1, renamed: true}), '2 pages → 1 DXF file · 1 page failed · saved under a new name');
assert.equal(cadFileLine({status: 'failed', error: 'The PDF is password-protected.'}), 'The PDF is password-protected.');
assert.equal(cadFileLine({status: 'stopped', pages: 4, outputCount: 0}), '4 pages → 0 DXF files · stopped before the end');
for (const text of [cadSentence({}), ...cadSettings({}), cadFileLine({})]) assert.ok(!/undefined|NaN|null/.test(text), text);
console.log('PDF to CAD history: sentence, facts, settings chips, destination and file lines passed.');

// Admin logs: the cad view has its own filters and sort, with words for every closed value.
assert.ok(CODES.includes('CONVERT_FAILURE') && CODES.includes('FILE_TOO_LARGE') && STAGES.includes('convert'));
assert.deepEqual(quickFiltersFor('cad').map(filter => filter.key), ['hasScans', 'colours', 'status']);
const drawer = filterGroupsFor('cad').flatMap(group => group.filters.map(filter => filter.key));
for (const key of ['cadScale', 'cadOption', 'outputMode', 'code', 'stage', 'actor']) assert.ok(drawer.includes(key), key);
for (const key of ['hasMatches', 'format', 'searchId', 'editType', 'mode']) assert.ok(!drawer.includes(key), key);
for (const key of ['hasScans', 'colours', 'cadScale', 'cadOption', 'outputMode']) assert.ok(FILTER_KEYS.includes(key) && key in emptyFilters(), key);
assert.deepEqual(sortsFor('cad').map(([key]) => key).filter(key => key.startsWith('most_')), ['most_files', 'most_failures', 'most_pages']);
assert.ok(!sortsFor('search').some(([key]) => key === 'most_pages') && !sortsFor('pdf').some(([key]) => key === 'most_pages'));
assert.ok(sortsFor('search').some(([key]) => key === 'most_results') && sortsFor('pdf').some(([key]) => key === 'most_changes'));
for (const value of [...CAD_COLOURS, ...CAD_SCALES, ...CAD_OPTIONS, 'pdf_cad', 'convert', 'CONVERT_FAILURE', 'FILE_TOO_LARGE', 'beside', 'folder'])
  assert.notEqual(label(value), value, `"${value}" needs words`);
assert.deepEqual(activeChips({...emptyFilters(), colours: 'black', hasScans: 'true'}).map(chip => chip.text), ['Scanned pages: Yes', 'Colours: All black']);
console.log('Admin logs PDF to CAD view: filters, sorts and labels passed.');
