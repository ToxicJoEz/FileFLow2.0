// Local history lives only on this PC, per signed-in account, encrypted by the Python engine.
// Nothing here talks to the backend. Never cache these results in localStorage either:
// webview storage is shared by every account on the PC.
const bridge = () => window.pywebview?.api;

const call = async (name, ...args) => {
  const api = bridge();
  if (!api?.[name]) return {error: 'History is only available in the desktop app.', unavailable: true};
  try {
    return (await api[name](...args)) || {error: 'No answer from the app.'};
  } catch {
    return {error: 'Your history could not be read on this PC.'};
  }
};

export const getHistoryStatus = () => call('get_history_status');
export const getHistorySearches = (limit = 50) => call('get_history_searches', limit);
export const getHistorySearch = id => call('get_history_search', id);
export const getHistoryFiles = (limit = 50) => call('get_history_files', limit);
export const getHistoryActivity = (days = 182) => call('get_history_activity', days);
// PDF editing history (PDF Editor saves, Bulk Edit runs and checks), kept apart from searches.
export const getHistoryEdits = (limit = 50) => call('get_history_edits', limit);
export const getHistoryEdit = id => call('get_history_edit', id);
export const getHistoryEditActivity = (days = 182) => call('get_history_edit_activity', days);

export const fileName = path => String(path || '').split(/[\\/]/).filter(Boolean).pop() || path;
export const parentFolder = path => {
  const parts = String(path || '').split(/[\\/]/).filter(Boolean);
  return parts.length > 1 ? parts.slice(-3, -1).join(' › ') : '';
};
export const MODE_NAMES = {standard: 'Standard', fuzzy: 'Fuzzy', semantic: 'Semantic'};
export const describeWhere = (paths = []) => {
  if (!paths.length) return '';
  const first = fileName(paths[0]);
  return paths.length === 1 ? first : `${first} and ${paths.length - 1} more`;
};

// Short, plain labels for the settings that differ from the defaults.
export const describeOptions = (entry = {}) => {
  const o = entry.options || {};
  const mode = o.search_type || 'standard';
  const out = [];
  const exts = entry.extensions || [];
  if (exts.length) {
    const names = [...new Set(exts.map(ext => String(ext).replace('.', '').toUpperCase()))];
    out.push(names.length > 4 ? `${names.slice(0, 4).join(', ')} +${names.length - 4}` : names.join(', '));
  } else out.push('All file types');
  if (mode !== 'semantic') {
    if (o.match_all && (entry.keywords || []).length > 1) out.push('Match all words');
    if (o.case_sensitive && mode === 'standard') out.push('Case sensitive');
    if (o.whole_word && mode === 'standard') out.push('Whole word');
    if (mode === 'fuzzy') out.push(`Tolerance: ${{1: 'Strict', 2: 'Normal', 3: 'Loose'}[o.fuzzy_tolerance] || 'Normal'}`);
    if (o.search_scope === 'name') out.push('File names only');
    if (o.exclude_keywords?.length) out.push(`Excluding ${o.exclude_keywords.map(word => `"${word}"`).join(', ')}`);
  } else if (o.semantic_limit) out.push(`Top ${o.semantic_limit} results`);
  const dates = {'24h': 'Last 24 hours', week: 'Last week', month: 'Last month', year: 'Last year'};
  const sizes = {small: 'Small files', medium: 'Medium files', large: 'Large files', huge: 'Very large files'};
  if (dates[o.date_filter]) out.push(dates[o.date_filter]);
  if (sizes[o.size_filter]) out.push(sizes[o.size_filter]);
  return out;
};
