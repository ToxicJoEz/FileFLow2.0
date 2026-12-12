import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { batchSchema, eventSchema, filterSchema } from '../src/validations/adminLog.validation.js';
import { buildFilter, summarize } from '../src/controllers/adminLog.controller.js';
import { editIncrementsFor } from '../src/services/editStatistics.js';
import AdminLog from '../src/models/AdminLog.js';
import AccountEditStats from '../src/models/AccountEditStats.js';

const environment = {appVersion: '0.0.0', engineVersion: '1.0.0', pythonVersion: '3.11.0', os: 'windows', osRelease: '11', parsers: {}};
const single = (extra = {}) => ({eventId: crypto.randomUUID(), schemaVersion: 1, kind: 'pdf_edit', status: 'success',
  startedAt: new Date().toISOString(), finishedAt: new Date().toISOString(), environment,
  config: {editTypes: ['addText', 'editText', 'rotatePages']},
  metrics: {durationMs: 800, filesProcessed: 1, filesFailed: 0, filesChanged: 1, filesWritten: 1, pagesIn: 4, pagesOut: 4, pagesChanged: 2, itemsAdded: 1, itemsChanged: 3},
  formats: [{format: 'pdf', processed: 1, failed: 0, matched: 1, passages: 0, processingMs: 800}], errors: [], ...extra});
const bulk = (extra = {}) => ({...single(), kind: 'pdf_bulk',
  config: {bulkRun: 'run', ruleTypes: ['replace', 'format'], stepTypes: ['pageNumbers'], ruleCount: 2, stepCount: 1, overlap: 'skip', usedPattern: false, keepFolders: true, skipUnchanged: false},
  metrics: {durationMs: 9000, filesDiscovered: 10, filesProcessed: 10, filesFailed: 1, filesPending: 0, filesMatched: 8, filesChanged: 8, filesSkipped: 1, filesWritten: 9,
    pagesIn: 120, pagesChanged: 30, matches: 64, itemsChanged: 40, overlaps: 2, itemsFitted: 1, itemsSkipped: 1, processingMs: 8800},
  errors: [{code: 'DOCUMENT_ENCRYPTED', stage: 'edit', format: 'pdf', exception: 'OtherError', count: 1}], ...extra});

test('the desktop app\'s PDF editing records are accepted', () => {
  const fixture = JSON.parse(readFileSync(new URL('./fixtures/python-pdf-editing-events.json', import.meta.url), 'utf8'));
  assert.equal(batchSchema.parse(fixture).events.length, 2);
  assert.equal(eventSchema.safeParse(single()).success, true);
  assert.equal(eventSchema.safeParse(bulk()).success, true);
});

test('PDF editing records stay closed: no file names, typed words or unknown names', () => {
  for (const key of ['fileName', 'path', 'findText', 'replaceWith', 'text', 'output']) {
    assert.equal(eventSchema.safeParse({...bulk(), config: {...bulk().config, [key]: 'SECRET'}}).success, false, key);
    assert.equal(eventSchema.safeParse({...single(), metrics: {...single().metrics, [key]: 'SECRET'}}).success, false, key);
  }
  assert.equal(eventSchema.safeParse(single({config: {editTypes: ['SECRET words']}})).success, false);
  assert.equal(eventSchema.safeParse(bulk({config: {...bulk().config, ruleTypes: ['rename']}})).success, false);
  assert.equal(eventSchema.safeParse(bulk({config: {...bulk().config, bulkRun: 'something'}})).success, false);
  assert.ok(AdminLog.schema.path('kind').enumValues.includes('pdf_bulk'));
});

test('the area filter separates search records from PDF editing records', () => {
  const pdf = buildFilter({area: 'pdf', editType: 'addText', bulkRun: 'scan', hasChanges: 'true', sort: 'most_changes'});
  const parts = pdf.filter.$and;
  assert.deepEqual(parts.find(part => part.kind).kind, {$in: ['pdf_edit', 'pdf_bulk']});
  assert.ok(parts.some(part => part['config.editTypes'] === 'addText'));
  assert.ok(parts.some(part => part['config.bulkRun'] === 'scan'));
  assert.ok(parts.some(part => part.$or));
  assert.deepEqual(pdf.sort, {'metrics.itemsChanged': -1, 'metrics.matches': -1, _id: -1});
  const search = buildFilter({area: 'search'});
  assert.deepEqual(search.filter.$and[1].kind, {$in: ['search', 'preview', 'export']});
  assert.equal(filterSchema.safeParse({area: 'both'}).success, false);
  assert.equal(filterSchema.safeParse({editType: '{"$ne":1}'}).success, false);
});

test('summary counts PDF editing apart from searches', () => {
  const records = [single(), bulk(), bulk({config: {...bulk().config, bulkRun: 'scan'}, metrics: {...bulk().metrics, filesWritten: 0}})]
    .map(event => ({...event, actor: '111111111111111111111111'}));
  const summary = summarize(records);
  assert.equal(summary.searches, 0);
  assert.equal(summary.pdf.edits, 3);
  assert.equal(summary.pdf.single, 1);
  assert.equal(summary.pdf.runs, 1);
  assert.equal(summary.pdf.checks, 1);
  assert.equal(summary.pdf.filesWritten, 10);          // the check (scan) writes nothing
  assert.equal(summary.pdf.matches, 128);              // finding counts for runs and checks
  assert.equal(summary.pdf.editTypes.addText, 1);
  assert.equal(summary.pdf.ruleTypes.replace, 2);
  assert.equal(summary.pdf.medianSaveMs, 800);
  assert.equal(summary.timeline[0].edits, 3);
  assert.equal(summary.topErrors[0].code, 'DOCUMENT_ENCRYPTED');
});

test('per-account editing totals are numeric and separate from search totals', () => {
  const increments = editIncrementsFor([single(), bulk(), bulk({config: {...bulk().config, bulkRun: 'scan'}, status: 'partial_failure'})]);
  assert.equal(increments['totals.edits'], 3);
  assert.equal(increments['totals.single'], 1);
  assert.equal(increments['totals.runs'], 1);
  assert.equal(increments['totals.checks'], 1);
  assert.equal(increments['totals.filesWritten'], 10);
  assert.equal(increments['bulk.runs'], 1);
  assert.equal(increments['bulk.checks'], 1);
  assert.equal(increments['bulk.failures'], 1);
  assert.equal(increments['single.saves'], 1);
  assert.equal(increments['editTypes.editText'], 1);
  assert.equal(increments['stepTypes.pageNumbers'], 2);
  assert.ok(Object.keys(increments).every(key => !key.startsWith('totals.searches')));
  assert.ok(Object.values(increments).every(value => typeof value === 'number'));
  assert.ok(AccountEditStats.schema.path('editTypes'));
});
