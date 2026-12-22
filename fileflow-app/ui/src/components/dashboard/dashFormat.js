// Helpers for the personal dashboard. All inputs are numeric totals from /users/me/statistics.
export const MODES = ['standard', 'fuzzy', 'semantic'];
export const MODE_TEXT = {
  standard: {name: 'Standard', hint: 'Exact words and phrases'},
  fuzzy: {name: 'Fuzzy', hint: 'Forgives typos and spelling variants'},
  semantic: {name: 'Semantic', hint: 'Finds passages by meaning'},
};
// Outcome order runs from good to bad so the stacked bar reads left to right.
export const OUTCOMES = [
  ['success', 'Succeeded'], ['partial_failure', 'Some files could not be read'], ['failed', 'Failed'],
  ['cancelled', 'Cancelled by you'], ['interrupted', 'Interrupted'],
];
const FORMAT_NAMES = {
  pdf: 'PDF', docx: 'Word', doc: 'Word 97–2003', rtf: 'Rich text', xlsx: 'Excel', xls: 'Excel 97–2003', xlsm: 'Excel macro', xlsb: 'Excel binary',
  ods: 'OpenDocument sheet', py: 'Python', js: 'JavaScript', jsx: 'React JSX', ts: 'TypeScript', tsx: 'React TSX', java: 'Java', c: 'C', cpp: 'C++', cs: 'C#', go: 'Go', rs: 'Rust', php: 'PHP', rb: 'Ruby', sh: 'Shell script', css: 'CSS', csv: 'CSV', pptx: 'PowerPoint', txt: 'Text', md: 'Markdown', epub: 'EPUB', eml: 'Email', msg: 'Outlook email',
  zip: 'ZIP archive', json: 'JSON', xml: 'XML', html: 'HTML', htm: 'HTML', other: 'Other',
};
export const formatName = format => FORMAT_NAMES[format] || (format || 'other').toUpperCase();
export const count = value => Math.round(value || 0).toLocaleString();
export const compact = value => {
  const number = value || 0;
  if (number < 10000) return count(number);
  return new Intl.NumberFormat(undefined, {notation: 'compact', maximumFractionDigits: 1}).format(number);
};
export const share = (part, whole) => whole ? part / whole * 100 : 0;
export const percent = (part, whole) => {
  if (!whole) return '—';
  const value = part / whole * 100;
  return `${value > 0 && value < 1 ? '<1' : Math.round(value)}%`;
};
export const duration = value => {
  if (value == null || Number.isNaN(value)) return '—';
  if (value < 1000) return `${Math.round(value)} ms`;
  if (value < 60000) return `${(value / 1000).toFixed(value < 10000 ? 1 : 0)} s`;
  if (value < 3600000) return `${Math.floor(value / 60000)} min ${Math.round(value % 60000 / 1000)} s`;
  return `${Math.floor(value / 3600000)} h ${Math.round(value % 3600000 / 60000)} min`;
};
export const average = (sum, n) => n ? sum / n : null;
export const shortDate = value => value ? new Date(value).toLocaleDateString(undefined, {day: 'numeric', month: 'short', year: 'numeric'}) : '—';
export const relative = value => {
  if (!value) return '';
  const seconds = Math.round((Date.now() - new Date(value).getTime()) / 1000);
  if (seconds < 60) return 'just now';
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  const days = Math.floor(seconds / 86400);
  return days === 1 ? 'yesterday' : days < 30 ? `${days} days ago` : shortDate(value);
};

// Turns the raw totals into the numbers the page shows, tolerating older records that lack fields.
export function digest(data) {
  const totals = data?.totals || {};
  const statuses = data?.statuses || {};
  const modes = data?.modes || {};
  const modeTotals = data?.modeTotals || {};
  const searches = totals.searches || 0;
  const finished = OUTCOMES.reduce((sum, [key]) => sum + (statuses[key] || 0), 0) || searches;
  const modeRows = MODES.map(mode => {
    const scopes = modes[mode] || {};
    const fromScopes = Object.values(scopes).reduce((sum, value) => sum + (value || 0), 0);
    const detail = modeTotals[mode] || {};
    const n = detail.searches || fromScopes;
    return {mode, searches: n, content: scopes.content || 0, name: scopes.name || 0,
      averageMs: average(detail.durationMs, detail.timedSearches), filesPerSearch: average(detail.filesProcessed, detail.searches),
      matchRate: detail.filesProcessed ? share(detail.filesMatched || 0, detail.filesProcessed) : null,
      failures: detail.failures, hasDetail: Boolean(detail.searches)};
  });
  const formats = Object.entries(data?.formats || {}).map(([format, value]) => ({format, processed: value.processed || 0,
    matched: value.matched || 0, failed: value.failed || 0, passages: value.passages || 0, processingMs: value.processingMs || 0}))
    .filter(item => item.processed > 0 || item.failed > 0).sort((a, b) => b.processed - a.processed);
  const cacheTotal = (totals.cacheHits || 0) + (totals.cacheMisses || 0);
  return {
    searches, finished, statuses,
    successRate: finished ? share(statuses.success || 0, finished) : null,
    filesProcessed: totals.filesProcessed || 0, filesMatched: totals.filesMatched || 0, filesFailed: totals.filesFailed || 0,
    passages: totals.passages || 0,
    matchRate: totals.filesProcessed ? share(totals.filesMatched || 0, totals.filesProcessed) : null,
    averageMs: average(totals.durationMs, totals.timedSearches), totalMs: totals.durationMs || 0, timed: totals.timedSearches || 0,
    keywords: average(totals.keywordCount, totals.keywordCountKnownSearches),
    excluded: average(totals.excludedKeywordCount, totals.excludedKeywordCountKnownSearches),
    filesPerSearch: average(totals.filesProcessed, searches), passagesPerSearch: average(totals.passages, searches),
    cacheHits: totals.cacheHits || 0, cacheTotal, reuse: cacheTotal ? share(totals.cacheHits || 0, cacheTotal) : null,
    modeRows, formats, semantic: data?.semantic || {}, semanticSearches: modeRows[2].searches,
    trackingSince: data?.trackingSince, lastSearchAt: data?.lastSearchAt,
  };
}

// One fixed colour per file type, so a type keeps its colour whatever else is on the chart.
const FORMAT_COLORS = {
  pdf: '#f0596e', docx: '#4f8ff7', doc: '#8db4ff', rtf: '#7b83ff', xlsx: '#2fbf71', xls: '#86dfa8', xlsm: '#86dfa8', xlsb: '#86dfa8', ods: '#86dfa8',
  csv: '#b8d335', pptx: '#f28c38', txt: '#b3a6cc', md: '#c58afc', eml: '#22c1c3', msg: '#22c1c3', epub: '#d9a066', zip: '#c9965a',
  py: '#e8c547', js: '#f472b6', jsx: '#f9a8d4', ts: '#38bdf8', tsx: '#7dd3fc', java: '#e07b53', c: '#94a3b8', cpp: '#a5b4fc', cs: '#a78bfa',
  go: '#5eead4', rs: '#d6a07a', php: '#818cf8', rb: '#ef6b6b', sh: '#9be36b', html: '#ff9f6b', htm: '#ff9f6b', css: '#6ec1ff', json: '#cfc36b', xml: '#9fb3c8',
};
export const formatColor = format => FORMAT_COLORS[format] || '#8a7fa0';
export const OTHER_COLOR = '#5f566e';
