// Stand-in diagnostics for the very first load on a PC (later loads draw the skeleton from the last real data).
const day = offset => new Date(Date.now() - offset * 86400000).toISOString().slice(0, 10);
const event = index => ({
  eventId: `sample-${index}`, kind: index % 5 === 4 ? 'preview' : 'search', status: index % 7 === 3 ? 'failed' : 'success',
  startedAt: new Date(Date.now() - index * 3600000).toISOString(), actorRole: 'user',
  actor: { _id: `actor-${index % 4}`, name: 'Account name', handle: 'handle' },
  config: { mode: ['standard', 'fuzzy', 'semantic'][index % 3], scope: 'content' }, errors: [],
  metrics: { durationMs: 1200 + index * 90, filesProcessed: 240, filesMatched: 18, filesFailed: 0, passages: 64 },
});

export const SAMPLE_LOGS = {
  summary: {
    total: 1240, sampleSize: 1240, counts: { success: 1180, failed: 30, partial_failure: 20, interrupted: 10 },
    kinds: { search: 1100, preview: 120, export: 20 }, failedFiles: 140, medianMs: 1800, p95Ms: 9400,
    files: 286000, matchedFiles: 12400, passages: 98000, cacheHits: 180000, cacheMisses: 106000,
    timeline: Array.from({ length: 7 }, (_, index) => ({ day: day(6 - index), events: 150 + index * 10, failures: 6, searches: 140 })),
    modes: [{ mode: 'standard', scope: 'content', searches: 900, medianMs: 1500, failures: 20 }, { mode: 'fuzzy', scope: 'content', searches: 120, medianMs: 2600, failures: 4 },
      { mode: 'semantic', scope: 'content', searches: 80, medianMs: 5200, failures: 2 }],
    semantic: { searches: 80, medianModelLoadMs: 900, medianPrepareMs: 4200, medianFirstResultMs: 1600, cacheHits: 3000, cacheMisses: 1200,
      passagesPrepared: 52000, passagesScored: 210000, warmStarts: 60, fallbacks: 1, runtimes: [{ backend: 'onnx', device: 'cpu', searches: 80, medianMs: 5200, p95Ms: 12000 }] },
    topErrors: [], versions: [{ version: '2.0.0', events: 1240, failures: 60, medianMs: 1800, p95Ms: 9400 }],
    formats: [{ format: 'pdf', processed: 120000, failed: 80, processingMs: 2400000 }, { format: 'docx', processed: 80000, failed: 30, processingMs: 900000 },
      { format: 'xlsx', processed: 50000, failed: 20, processingMs: 700000 }],
  },
  logs: { total: 1240, data: Array.from({ length: 25 }, (_, index) => event(index)) },
};

// Stand-in for the PDF editing view's first load.
const editEvent = index => ({
  eventId: `sample-edit-${index}`, kind: index % 3 === 2 ? 'pdf_bulk' : 'pdf_edit', status: index % 7 === 3 ? 'failed' : 'success',
  startedAt: new Date(Date.now() - index * 3600000).toISOString(), actorRole: 'user',
  actor: { _id: `actor-${index % 4}`, name: 'Account name', handle: 'handle' },
  config: index % 3 === 2 ? { bulkRun: 'run', ruleTypes: ['replace'], stepTypes: [] } : { editTypes: ['addText', 'editText'] }, errors: [],
  metrics: { durationMs: 900 + index * 120, filesProcessed: index % 3 === 2 ? 24 : 1, filesChanged: index % 3 === 2 ? 20 : 1, itemsChanged: 6, matches: 12 },
});

export const SAMPLE_EDIT_LOGS = {
  summary: {
    total: 320, sampleSize: 320, counts: { success: 300, failed: 12, partial_failure: 8 }, kinds: { pdf_edit: 240, pdf_bulk: 80 },
    failedFiles: 0, medianMs: null, p95Ms: null, files: 0, matchedFiles: 0, passages: 0, cacheHits: 0, cacheMisses: 0,
    timeline: Array.from({ length: 7 }, (_, index) => ({ day: day(6 - index), events: 40 + index * 3, failures: 2, searches: 0, edits: 40 + index * 3 })),
    modes: [], semantic: { searches: 0, runtimes: [] }, topErrors: [], versions: [{ version: '2.0.0', events: 320, failures: 20, medianMs: null, p95Ms: null }],
    formats: [{ format: 'pdf', processed: 2400, failed: 20, processingMs: 2400000 }],
    pdf: { edits: 320, single: 240, runs: 60, checks: 20, files: 2400, filesChanged: 1900, filesWritten: 1700, filesFailed: 20, pages: 24000, pagesChanged: 6000,
      matches: 12000, itemsAdded: 900, itemsChanged: 8000, overlaps: 120, itemsFitted: 60, itemsSkipped: 40,
      editTypes: { addText: 120, editText: 180, moveItem: 60, whiteout: 40, rotatePages: 30, deletePages: 20 },
      ruleTypes: { replace: 50, format: 30, delete: 10 }, stepTypes: { pageNumbers: 20, watermark: 12 },
      medianSaveMs: 900, p95SaveMs: 4000, medianRunMs: 22000, p95RunMs: 90000, medianPerFileMs: 700 },
  },
  logs: { total: 320, data: Array.from({ length: 25 }, (_, index) => editEvent(index)) },
};

// Stand-in for the PDF to CAD view's first load.
const cadEvent = index => ({
  eventId: `sample-cad-${index}`, kind: 'pdf_cad', status: index % 6 === 3 ? 'partial_failure' : 'success',
  startedAt: new Date(Date.now() - index * 3600000).toISOString(), actorRole: 'user',
  actor: { _id: `actor-${index % 4}`, name: 'Account name', handle: 'handle' },
  config: { outputMode: 'beside', colours: 'smart', cadScale: 'paper', cadOptions: ['plottedLettering', 'readScans'] }, errors: [],
  metrics: { durationMs: 8000 + index * 900, filesProcessed: 4, filesFailed: 0, pagesIn: 12, pagesOut: 12, pagesScanned: index % 3 },
});

export const SAMPLE_CAD_LOGS = {
  summary: {
    total: 180, sampleSize: 180, counts: { success: 170, partial_failure: 8, failed: 2 }, kinds: { pdf_cad: 180 },
    failedFiles: 0, medianMs: null, p95Ms: null, files: 0, matchedFiles: 0, passages: 0, cacheHits: 0, cacheMisses: 0,
    timeline: Array.from({ length: 7 }, (_, index) => ({ day: day(6 - index), events: 22 + index * 2, failures: 1, searches: 0, edits: 0, conversions: 22 + index * 2 })),
    modes: [], semantic: { searches: 0, runtimes: [] }, topErrors: [], versions: [{ version: '2.0.0', events: 180, failures: 10, medianMs: null, p95Ms: null }],
    formats: [{ format: 'pdf', processed: 700, failed: 6, processingMs: 2400000 }],
    pdf: {},
    cad: { runs: 180, files: 720, filesFailed: 6, filesPartial: 8, filesWritten: 714, imageFiles: 40, pages: 2200, dxfs: 2160, pagesFailed: 12,
      pagesScanned: 300, texts: 88000, shapes: 640000, unsure: 900, colours: { smart: 150, black: 30 }, scales: { paper: 160, drawing: 20 },
      options: { readScans: 170, plottedLettering: 165, dimensionObjects: 20 }, outputModes: { beside: 120, folder: 60 },
      medianRunMs: 9000, p95RunMs: 60000, medianPerPageMs: 1400 },
  },
  logs: { total: 180, data: Array.from({ length: 25 }, (_, index) => cadEvent(index)) },
};
