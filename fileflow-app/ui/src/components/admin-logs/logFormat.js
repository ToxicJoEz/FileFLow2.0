// Shared vocabulary for the Admin Logs page. Values mirror the backend's closed schema.
export const OUTCOMES = ['success', 'partial_failure', 'failed', 'cancelled', 'interrupted'];
export const KINDS = ['search', 'preview', 'export'];
// PDF editing records are a separate view: one PDF Editor save, or one Bulk Edit run/check.
export const PDF_KINDS = ['pdf_edit', 'pdf_bulk'];
// PDF to CAD records are a third view: one conversion run of PDFs and pictures to DXF files.
export const CAD_KINDS = ['pdf_cad'];
export const AREAS = ['search', 'pdf', 'cad'];
export const CAD_COLOURS = ['smart', 'black', 'white', 'pdf'];
export const CAD_SCALES = ['paper', 'drawing', 'factor'];
export const CAD_OPTIONS = 'readScans plottedLettering notesAsParagraphs dimensionObjects symbolBlocks smallFiles readPen'.split(' ');
export const EDIT_TYPES = 'addText addImage addShape whiteout highlight underline strike editText moveItem resizeItem restyleItem deleteItem rotatePages deletePages addPages reorderPages'.split(' ');
export const RULE_TYPES = 'find replace format move delete'.split(' ');
export const STEP_TYPES = 'text pageNumbers watermark stamp rotate deletePages metadata'.split(' ');
export const MODES = ['standard', 'fuzzy', 'semantic'];
export const FORMATS = 'pdf txt docx doc rtf xlsx xls xlsm xlsb ods csv pptx epub eml msg zip json xml html htm md css py js jsx ts tsx java c cpp cs go rs php rb sh other'.split(' ');
export const CODES = 'PERMISSION_DENIED FILE_MISSING DOCUMENT_ENCRYPTED DOCUMENT_CORRUPT UNSUPPORTED_FORMAT ENCODING_ERROR MEMORY_EXHAUSTED WORKER_CRASH PARSER_FAILURE SEARCH_FAILURE PREVIEW_FAILURE EXPORT_FAILURE INTERRUPTED SEMANTIC_NOT_INSTALLED SEMANTIC_TIMEOUT SEMANTIC_WORKER_FAILED INVALID_INPUT EDIT_FAILURE SAVE_FAILURE FONT_MISSING CONVERT_FAILURE FILE_TOO_LARGE'.split(' ');
export const STAGES = 'discovery metadata prefilter extraction matching worker search preview export edit save convert'.split(' ');
export const EXCEPTIONS = 'PermissionError FileNotFoundError UnicodeDecodeError MemoryError BrokenProcessPool ValueError OSError BadZipFile RuntimeError OtherError ArrowInvalid CalamineError FileDataError PackageNotFoundError'.split(' ');
export const SORTS = [['newest', 'Newest first'], ['oldest', 'Oldest first'], ['slowest', 'Slowest first'], ['fastest', 'Fastest first'],
  ['most_files', 'Most files'], ['most_failures', 'Most failed files'], ['most_results', 'Most results'], ['most_changes', 'Most changes'],
  ['most_pages', 'Most DXF files']];
// Each view only offers the sorts that mean something for its records.
const AREA_SORTS = {search: 'most_results', pdf: 'most_changes', cad: 'most_pages'};
export const sortsFor = area => SORTS.filter(([key]) => !Object.values(AREA_SORTS).includes(key) || AREA_SORTS[area] === key);
export const RANGES = [['1', 'Last 24 hours'], ['7', 'Last 7 days'], ['30', 'Last 30 days'], ['90', 'Last 90 days'], ['', 'All retained']];

const WORDS = {
  partial_failure: 'Partly failed', success: 'Succeeded', failed: 'Failed', cancelled: 'Cancelled', interrupted: 'Interrupted',
  standard: 'Standard', fuzzy: 'Fuzzy', semantic: 'Semantic', name: 'File names', content: 'File contents',
  '24h': 'Past 24 hours', week: 'Past week', month: 'Past month', year: 'Past year', any: 'Any',
  small: 'Small (< 1 MB)', medium: 'Medium (1–10 MB)', large: 'Large (10–100 MB)', huge: 'Huge (> 100 MB)',
  onnx: 'ONNX', 'onnx-int8': 'ONNX int8', torch: 'PyTorch', other: 'Other', cpu: 'CPU', gpu: 'GPU',
  user: 'User', admin: 'Admin', windows: 'Windows', true: 'Yes', false: 'No',
  pdf_edit: 'PDF Editor save', pdf_bulk: 'Bulk edit', run: 'Run (copies saved)', scan: 'Check only',
  addText: 'Added text', addImage: 'Added picture', addShape: 'Added shape', whiteout: 'White-out', highlight: 'Highlight',
  underline: 'Underline', strike: 'Strike-through', editText: 'Edited text', moveItem: 'Moved item', resizeItem: 'Resized item',
  restyleItem: 'Restyled item', deleteItem: 'Deleted item', rotatePages: 'Rotated pages', deletePages: 'Deleted pages',
  addPages: 'Added pages', reorderPages: 'Reordered pages',
  find: 'Find only', replace: 'Replace', format: 'Format text', move: 'Move', delete: 'Delete',
  text: 'Header / footer', pageNumbers: 'Page numbers', watermark: 'Watermark', stamp: 'Stamp picture', rotate: 'Rotate pages', metadata: 'Document properties',
  skip: 'Skip what would overlap', fit: 'Fit what would overlap', keep: 'Keep overlaps',
  EDIT_FAILURE: 'Edit failure', SAVE_FAILURE: 'Save failure', FONT_MISSING: 'Font missing', edit: 'Editing', save: 'Saving',
  pdf_cad: 'PDF to CAD', CONVERT_FAILURE: 'Conversion failure', FILE_TOO_LARGE: 'File too large', convert: 'Converting',
  beside: 'Beside the originals', folder: 'One chosen folder',
  smart: 'Smart colours', black: 'All black', white: 'All white', pdf: 'Colours from the PDF',
  paper: 'Paper size', drawing: 'Drawing scale', factor: 'Custom scale',
  readScans: 'Read scanned pages', plottedLettering: 'Read plotted lettering', notesAsParagraphs: 'Notes as paragraphs',
  dimensionObjects: 'Dimension objects', symbolBlocks: 'Symbols as blocks', smallFiles: 'Smaller files', readPen: 'Read pen marks',
};
export const label = value => value == null || value === '' ? '—' : WORDS[value] ?? String(value).replaceAll('_', ' ').toLowerCase().replace(/^\w/, letter => letter.toUpperCase());
export const formatLabel = value => (value || 'other').toUpperCase();
export const ms = value => value == null ? '—' : value < 1000 ? `${Math.round(value)} ms` : value < 60000 ? `${(value / 1000).toFixed(value < 10000 ? 2 : 1)} s` : `${Math.floor(value / 60000)} m ${Math.round(value % 60000 / 1000)} s`;
export const number = value => (value || 0).toLocaleString();
export const percent = (part, whole) => whole ? `${Math.round(part / whole * 100)}%` : '—';
export const dateTime = value => value ? new Date(value).toLocaleString(undefined, {dateStyle: 'medium', timeStyle: 'short'}) : '—';
export const relative = value => {
  if (!value) return '';
  const seconds = Math.round((Date.now() - new Date(value).getTime()) / 1000);
  if (seconds < 60) return 'just now';
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  return `${Math.floor(seconds / 86400)} d ago`;
};

const yesNo = ['true', 'false'];
// Every filter the backend accepts, grouped as they appear in the filter panel.
export const FILTER_GROUPS = [
  {title: 'Search settings', filters: [
    {key: 'scope', label: 'Searched in', options: ['name', 'content']},
    {key: 'caseSensitive', label: 'Match case', options: yesNo},
    {key: 'wholeWord', label: 'Whole words only', options: yesNo},
    {key: 'matchAll', label: 'Match all keywords', options: yesNo},
    {key: 'hasExclusions', label: 'Used exclusions', options: yesNo},
    {key: 'fuzzyTolerance', label: 'Fuzzy tolerance', options: ['1', '2', '3']},
    {key: 'dateFilter', label: 'File date filter', options: ['any', '24h', 'week', 'month', 'year']},
    {key: 'sizeFilter', label: 'File size filter', options: ['any', 'small', 'medium', 'large', 'huge']},
    {key: 'Keywords', label: 'Number of keywords', range: true, unit: ''},
  ]},
  {title: 'Semantic search', filters: [
    {key: 'semanticBackend', label: 'Model runtime', options: ['onnx', 'onnx-int8', 'torch', 'other']},
    {key: 'semanticDevice', label: 'Ran on', options: ['cpu', 'gpu']},
    {key: 'semanticFallback', label: 'Fell back to CPU', options: yesNo},
    {key: 'warmStart', label: 'Model already loaded', options: yesNo},
    {key: 'usedCache', label: 'Used prepared files', options: yesNo},
  ]},
  {title: 'Results and problems', filters: [
    {key: 'hasMatches', label: 'Found results', options: yesNo},
    {key: 'hasErrors', label: 'Had technical errors', options: yesNo},
    {key: 'code', label: 'Error code', options: CODES},
    {key: 'stage', label: 'Failed while', options: STAGES},
    {key: 'exception', label: 'Error type', options: EXCEPTIONS, raw: true},
    {key: 'format', label: 'File type', options: FORMATS, format: true},
  ]},
  {title: 'Performance', filters: [
    {key: 'DurationMs', label: 'Duration (seconds)', range: true, unit: 's'},
    {key: 'Files', label: 'Files processed', range: true, unit: ''},
  ]},
  {title: 'App and computer', filters: [
    {key: 'version', label: 'App version', facet: 'versions'},
    {key: 'engineVersion', label: 'Engine version', facet: 'engineVersions'},
    {key: 'pythonVersion', label: 'Python version', facet: 'pythonVersions'},
    {key: 'os', label: 'Operating system', options: ['windows', 'other']},
    {key: 'osRelease', label: 'Windows release', facet: 'osReleases'},
  ]},
  {title: 'Account and record', filters: [
    {key: 'role', label: 'Account role', options: ['user', 'admin']},
    {key: 'actor', label: 'Account ID', text: true, pattern: /^[a-fA-F0-9]{24}$/, placeholder: '24-character ID'},
    {key: 'eventId', label: 'Event ID', text: true, pattern: /^[0-9a-fA-F-]{36}$/, placeholder: 'Event UUID'},
    {key: 'searchId', label: 'Related search ID', text: true, pattern: /^[0-9a-fA-F-]{36}$/, placeholder: 'Search UUID'},
  ]},
];
export const QUICK_FILTERS = [
  {key: 'kind', label: 'Operation', options: KINDS},
  {key: 'mode', label: 'Search type', options: MODES},
  {key: 'status', label: 'Outcome', options: OUTCOMES},
];
// The PDF editing view has its own quick filters and filter groups (same outcome, problem and app filters).
export const PDF_QUICK_FILTERS = [
  {key: 'kind', label: 'Operation', options: PDF_KINDS},
  {key: 'bulkRun', label: 'Bulk edit', options: ['run', 'scan']},
  {key: 'status', label: 'Outcome', options: OUTCOMES},
];
const shared = title => FILTER_GROUPS.find(group => group.title === title);
export const PDF_FILTER_GROUPS = [
  {title: 'What was changed', filters: [
    {key: 'editType', label: 'PDF Editor change', options: EDIT_TYPES},
    {key: 'ruleType', label: 'Bulk edit rule', options: RULE_TYPES},
    {key: 'stepType', label: 'Bulk edit page step', options: STEP_TYPES},
    {key: 'overlap', label: 'When text would overlap', options: ['skip', 'fit', 'keep']},
    {key: 'usedPattern', label: 'Used a pattern (regex)', options: yesNo},
    {key: 'hasChanges', label: 'Changed something', options: yesNo},
  ]},
  {title: 'Results and problems', filters: shared('Results and problems').filters.filter(filter => !['hasMatches', 'format'].includes(filter.key))},
  {title: 'Performance', filters: shared('Performance').filters},
  shared('App and computer'),
  {title: 'Account and record', filters: shared('Account and record').filters.filter(filter => filter.key !== 'searchId')},
];
// The PDF to CAD view: conversion settings (fixed names only), plus the shared outcome, problem and app filters.
export const CAD_QUICK_FILTERS = [
  {key: 'hasScans', label: 'Scanned pages', options: yesNo},
  {key: 'colours', label: 'Colours', options: CAD_COLOURS},
  {key: 'status', label: 'Outcome', options: OUTCOMES},
];
export const CAD_FILTER_GROUPS = [
  {title: 'Conversion settings', filters: [
    {key: 'cadScale', label: 'Size of the drawing', options: CAD_SCALES},
    {key: 'cadOption', label: 'Setting switched on', options: CAD_OPTIONS},
    {key: 'outputMode', label: 'Where the DXF files went', options: ['beside', 'folder']},
  ]},
  {title: 'Results and problems', filters: shared('Results and problems').filters.filter(filter => !['hasMatches', 'format'].includes(filter.key))},
  {title: 'Performance', filters: shared('Performance').filters},
  shared('App and computer'),
  {title: 'Account and record', filters: shared('Account and record').filters.filter(filter => filter.key !== 'searchId')},
];
export const quickFiltersFor = area => area === 'cad' ? CAD_QUICK_FILTERS : area === 'pdf' ? PDF_QUICK_FILTERS : QUICK_FILTERS;
export const filterGroupsFor = area => area === 'cad' ? CAD_FILTER_GROUPS : area === 'pdf' ? PDF_FILTER_GROUPS : FILTER_GROUPS;
const ALL_FILTERS = [...QUICK_FILTERS, ...PDF_QUICK_FILTERS, ...CAD_QUICK_FILTERS, ...FILTER_GROUPS.flatMap(group => group.filters),
  ...PDF_FILTER_GROUPS.flatMap(group => group.filters), ...CAD_FILTER_GROUPS.flatMap(group => group.filters)];
const RANGE_KEYS = [...new Set(ALL_FILTERS.filter(filter => filter.range).flatMap(filter => [`min${filter.key}`, `max${filter.key}`]))];
export const FILTER_KEYS = [...new Set(ALL_FILTERS.filter(filter => !filter.range).map(filter => filter.key)), ...RANGE_KEYS];
export const emptyFilters = () => Object.fromEntries(FILTER_KEYS.map(key => [key, '']));
// Quick filters of the other view are not shown, so they are not counted as "advanced" ones either.
export const quickKeysFor = area => quickFiltersFor(area).map(filter => filter.key);

const definitions = Object.fromEntries(ALL_FILTERS.map(filter => [filter.key, filter]));
// Turn the page's filter state into request parameters. Durations are typed in seconds.
export function toParams(filters) {
  const params = {};
  for (const [key, value] of Object.entries(filters)) {
    if (value === '' || value == null) continue;
    params[key] = /DurationMs$/.test(key) ? String(Math.round(Number(value) * 1000)) : value;
  }
  return params;
}
// One removable chip per active filter, with a human sentence.
export function activeChips(filters) {
  return Object.entries(filters).filter(([, value]) => value !== '' && value != null).map(([key, value]) => {
    const range = key.match(/^(min|max)(.+)$/);
    if (range) {
      const filter = definitions[range[2]];
      return {key, text: `${filter?.label || range[2]} ${range[1] === 'min' ? '≥' : '≤'} ${value}${filter?.unit || ''}`};
    }
    const filter = definitions[key];
    const shown = filter?.format ? formatLabel(value) : filter?.raw || filter?.text || filter?.facet ? value : label(value);
    return {key, text: `${filter?.label || key}: ${shown}`};
  });
}
// Initials for the account avatar; never shows anything but the name we already display.
export const initials = name => (name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map(part => part[0].toUpperCase()).join('') || '?';
