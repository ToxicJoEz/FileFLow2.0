import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { areas, batchSchema, eventSchema, filterSchema } from '../src/validations/adminLog.validation.js';
import { buildFilter, summarize } from '../src/controllers/adminLog.controller.js';
import { cadIncrementsFor, editIncrementsFor, isCadEvent, isEditEvent } from '../src/services/editStatistics.js';
import AdminLog from '../src/models/AdminLog.js';
import AccountEditStats from '../src/models/AccountEditStats.js';

const environment = {appVersion: '0.0.0', engineVersion: '1.0.0', pythonVersion: '3.11.0', os: 'windows', osRelease: '11', parsers: {}};
// One PDF to CAD run, shaped like engine/cad_activity.py makes it: settings as names, everything else numbers.
const conversion = (extra = {}) => ({eventId: crypto.randomUUID(), schemaVersion: 1, kind: 'pdf_cad', status: 'partial_failure',
  startedAt: new Date().toISOString(), finishedAt: new Date().toISOString(), environment,
  config: {outputMode: 'folder', keepFolders: true, colours: 'smart', cadScale: 'paper', cadOptions: ['plottedLettering', 'readScans']},
  metrics: {durationMs: 12000, filesDiscovered: 4, filesProcessed: 4, filesFailed: 1, filesPartial: 1, filesPending: 0, filesWritten: 3,
    imageFiles: 1, pagesIn: 10, pagesOut: 8, pagesFailed: 1, pagesScanned: 3, textsOut: 220, shapesOut: 900, unsureWords: 6,
    workerCount: 6, processingMs: 30000},
  formats: [{format: 'pdf', processed: 3, failed: 1, matched: 2, passages: 0, processingMs: 20000},
    {format: 'other', processed: 1, failed: 0, matched: 1, passages: 0, processingMs: 10000}],
  errors: [{code: 'CONVERT_FAILURE', stage: 'convert', format: 'pdf', exception: 'ValueError', count: 1},
    {code: 'FILE_TOO_LARGE', stage: 'convert', format: 'pdf', exception: 'OtherError', count: 1}], ...extra});
const edit = () => ({...conversion(), kind: 'pdf_edit', status: 'success', config: {editTypes: ['addText']},
  metrics: {durationMs: 800, filesProcessed: 1, filesWritten: 1, filesChanged: 1, pagesIn: 2, pagesOut: 2, itemsAdded: 1}, errors: []});

test('the desktop app\'s PDF to CAD records are accepted', () => {
  const fixture = JSON.parse(readFileSync(new URL('./fixtures/python-pdf-cad-events.json', import.meta.url), 'utf8'));
  assert.equal(batchSchema.parse(fixture).events[0].kind, 'pdf_cad');
  assert.equal(eventSchema.safeParse(conversion()).success, true);
  assert.ok(AdminLog.schema.path('kind').enumValues.includes('pdf_cad'));
});

test('PDF to CAD records stay closed: no names, folders, drawing text or unknown settings', () => {
  for (const key of ['fileName', 'path', 'folder', 'outputFolder', 'scaleFactor', 'drawingScale', 'text', 'title']) {
    assert.equal(eventSchema.safeParse(conversion({config: {...conversion().config, [key]: 'SECRET'}})).success, false, key);
    assert.equal(eventSchema.safeParse(conversion({metrics: {...conversion().metrics, [key]: 'SECRET'}})).success, false, key);
  }
  assert.equal(eventSchema.safeParse(conversion({config: {...conversion().config, colours: 'SECRET'}})).success, false);
  assert.equal(eventSchema.safeParse(conversion({config: {...conversion().config, cadScale: '1:100'}})).success, false);
  assert.equal(eventSchema.safeParse(conversion({config: {...conversion().config, cadOptions: ['C:/SECRET']}})).success, false);
  assert.equal(eventSchema.safeParse(conversion({config: {...conversion().config, outputMode: 'desktop'}})).success, false);
  assert.equal(eventSchema.safeParse(conversion({metrics: {...conversion().metrics, textsOut: 'many'}})).success, false);
  assert.equal(eventSchema.safeParse(conversion({errors: [{code: 'SECRET', stage: 'convert', format: 'pdf', exception: 'OtherError', count: 1}]})).success, false);
});

test('the cad area shows conversions only, with their own filters and sort', () => {
  assert.deepEqual(areas.cad, ['pdf_cad']);
  assert.ok(!areas.pdf.includes('pdf_cad') && !areas.search.includes('pdf_cad'));
  const {filter, sort} = buildFilter({area: 'cad', colours: 'black', cadScale: 'factor', cadOption: 'readScans', outputMode: 'beside', hasScans: 'true', sort: 'most_pages'});
  const parts = filter.$and;
  assert.deepEqual(parts.find(part => part.kind).kind, {$in: ['pdf_cad']});
  assert.ok(parts.some(part => part['config.colours'] === 'black'));
  assert.ok(parts.some(part => part['config.cadScale'] === 'factor'));
  assert.ok(parts.some(part => part['config.cadOptions'] === 'readScans'));
  assert.ok(parts.some(part => part['config.outputMode'] === 'beside'));
  assert.ok(parts.some(part => part['metrics.pagesScanned']?.$gt === 0));
  assert.deepEqual(sort, {'metrics.pagesOut': -1, 'metrics.pagesIn': -1, _id: -1});
  const none = buildFilter({area: 'cad', hasScans: 'false'}).filter.$and;
  assert.ok(none.some(part => part['metrics.pagesScanned']?.$not));
  assert.equal(filterSchema.safeParse({colours: '{"$ne":1}'}).success, false);
  assert.equal(filterSchema.safeParse({cadOption: 'anything'}).success, false);
  assert.equal(filterSchema.safeParse({area: 'cad'}).success, true);
});

test('summary counts conversions apart from searches and edits', () => {
  const records = [conversion(), conversion({status: 'success', config: {outputMode: 'beside', colours: 'black', cadScale: 'factor', cadOptions: []},
    metrics: {...conversion().metrics, pagesOut: 2, pagesScanned: 0}, errors: []}), edit()]
    .map(event => ({...event, actor: '111111111111111111111111'}));
  const summary = summarize(records);
  assert.equal(summary.searches, 0);
  assert.equal(summary.pdf.edits, 1);                  // the conversion is not an edit
  assert.equal(summary.cad.runs, 2);
  assert.equal(summary.cad.dxfs, 10);
  assert.equal(summary.cad.pages, 20);
  assert.equal(summary.cad.pagesScanned, 3);
  assert.equal(summary.cad.filesFailed, 2);
  assert.equal(summary.cad.texts, 440);
  assert.deepEqual(summary.cad.colours, {smart: 1, black: 1});
  assert.deepEqual(summary.cad.scales, {paper: 1, factor: 1});
  assert.deepEqual(summary.cad.outputModes, {folder: 1, beside: 1});
  assert.equal(summary.cad.options.readScans, 1);
  assert.equal(summary.cad.medianRunMs, 12000);
  assert.equal(summary.cad.medianPerPageMs, 1500);
  assert.equal(summary.timeline[0].conversions, 2);
  assert.equal(summary.timeline[0].edits, 1);
  assert.ok(summary.topErrors.some(error => error.code === 'FILE_TOO_LARGE' && error.stage === 'convert'));
});

test('per-account conversion totals have their own section and never count as edits', () => {
  assert.equal(isCadEvent(conversion()), true);
  assert.equal(isEditEvent(conversion()), false);
  const increments = cadIncrementsFor([conversion(), conversion({status: 'success'}), conversion({status: 'interrupted', metrics: {...conversion().metrics, durationMs: 0}})]);
  assert.equal(increments['cad.runs'], 3);
  assert.equal(increments['cad.failures'], 1);
  assert.equal(increments['cad.statuses.success'], 1);
  assert.equal(increments['cad.statuses.interrupted'], 1);
  assert.equal(increments['cad.pagesOut'], 24);
  assert.equal(increments['cad.pagesScanned'], 9);
  assert.equal(increments['cad.timed'], 2);                    // an interrupted run has no real duration
  assert.equal(increments['cad.durationMs'], 24000);
  assert.equal(increments['cad.colours.smart'], 3);
  assert.equal(increments['cad.options.plottedLettering'], 3);
  assert.ok(Object.keys(increments).every(key => key.startsWith('cad.')));
  assert.ok(Object.values(increments).every(value => typeof value === 'number'));
  // Editing totals and conversion totals never share a key, so one update can carry both.
  const editKeys = Object.keys(editIncrementsFor([edit()]));
  assert.ok(editKeys.every(key => !(key in increments)));
  assert.ok(AccountEditStats.schema.path('cad'));
  assert.ok(AccountEditStats.schema.path('lastConvertAt'));
});

test('real Mongoose casting keeps conversion increments and does not overwrite the cad section on insert', async t => {
  const session = {testSession: true}; let captured;
  t.mock.method(AccountEditStats.collection, 'updateOne', async (filter, update, options) => {
    captured = {filter, update, options}; return {acknowledged: true, upsertedCount: 1};
  });
  await AccountEditStats.updateOne({_id: '111111111111111111111111'}, {
    $inc: cadIncrementsFor([conversion()]), $min: {trackingSince: new Date()},
    $max: {lastReceivedAt: new Date(), lastConvertAt: new Date()},
  }, {upsert: true, session});
  assert.equal(captured.update.$inc['cad.runs'], 1);
  assert.equal(captured.update.$inc['cad.pagesOut'], 8);
  assert.equal(captured.update.$setOnInsert?.cad, undefined);
  assert.ok(captured.update.$max.lastConvertAt instanceof Date);
  assert.deepEqual(captured.options.session, session);
});

test('ingesting a batch with a conversion and an edit updates one editing document with both sections', async t => {
  const {default: mongoose} = await import('mongoose');
  const {default: jwt} = await import('jsonwebtoken');
  const {default: app} = await import('../src/app.js');
  const {default: User} = await import('../src/models/User.js');
  const {default: SearchStatsReceipt} = await import('../src/models/SearchStatsReceipt.js');
  const {default: AccountSearchStats} = await import('../src/models/AccountSearchStats.js');
  process.env.JWT_SECRET = 'cad-test-only-secret';
  const userId = '111111111111111111111111', updates = [], searchUpdates = [];
  t.mock.method(mongoose.connection, 'transaction', async callback => callback({}));
  t.mock.method(AdminLog, 'bulkWrite', async () => ({}));
  t.mock.method(SearchStatsReceipt, 'bulkWrite', async batch => ({upsertedIds: Object.fromEntries(batch.map((_, index) => [index, index]))}));
  t.mock.method(AccountEditStats, 'updateOne', async (filter, update) => { updates.push(update); return {}; });
  t.mock.method(AccountSearchStats, 'updateOne', async (filter, update) => { searchUpdates.push(update); return {}; });
  t.mock.method(User, 'findById', async id => ({id, _id: id, role: 'user'}));
  const server = app.listen(0, '127.0.0.1'); await new Promise(resolve => server.once('listening', resolve));
  try {
    const events = [conversion(), edit()];
    const response = await fetch(`http://127.0.0.1:${server.address().port}/api/admin-logs/batch`, {method: 'POST',
      headers: {Authorization: 'Bearer ' + jwt.sign({id: userId}, process.env.JWT_SECRET), 'Content-Type': 'application/json'},
      body: JSON.stringify({events})});
    assert.equal(response.status, 200);
    assert.deepEqual((await response.json()).accepted.sort(), events.map(event => event.eventId).sort());
    assert.equal(searchUpdates.length, 0);
    assert.equal(updates.length, 1);
    const [update] = updates;
    assert.equal(update.$inc['cad.runs'], 1);
    assert.equal(update.$inc['totals.edits'], 1);           // the edit only
    assert.ok(update.$max.lastConvertAt instanceof Date && update.$max.lastEditAt instanceof Date);
    // A conversion on its own never moves the "last edit" date.
    updates.length = 0;
    await fetch(`http://127.0.0.1:${server.address().port}/api/admin-logs/batch`, {method: 'POST',
      headers: {Authorization: 'Bearer ' + jwt.sign({id: userId}, process.env.JWT_SECRET), 'Content-Type': 'application/json'},
      body: JSON.stringify({events: [conversion()]})});
    assert.equal(updates[0].$max.lastEditAt, undefined);
    assert.equal(updates[0].$inc['totals.edits'], undefined);
  } finally { server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); }
});
