// Plain-language lines for a PDF to CAD entry in the local history (kind 'cad', see engine/cad_activity.py).
// No imports, so the wording can be tested on its own.
const plural = (n, one, many = `${one}s`) => `${(n || 0).toLocaleString()} ${n === 1 ? one : many}`;

export const CAD_WORDS = {
  smart: 'Smart colours', black: 'All black', white: 'All white', pdf: 'Colours from the PDF',
  paper: 'Paper size', drawing: 'Drawing scale', factor: 'Custom scale',
  readScans: 'Read scanned pages', plottedLettering: 'Read plotted lettering', notesAsParagraphs: 'Notes as paragraphs',
  dimensionObjects: 'Dimension objects', symbolBlocks: 'Symbols as blocks', smallFiles: 'Smaller files', readPen: 'Read pen marks',
};
// Switches that are on unless the user turns them off: only their being off is worth a word.
const ON_BY_DEFAULT = ['readScans', 'plottedLettering'];
const OFF_BY_DEFAULT = ['notesAsParagraphs', 'dimensionObjects', 'symbolBlocks', 'smallFiles', 'readPen'];
const NOT_READ = {readScans: 'Scans not read', plottedLettering: 'Plotted lettering not read'};

const ratio = factor => {
  const value = Number(factor);
  if (!Number.isFinite(value) || value <= 0) return '';
  return value >= 1 ? `1:${+value.toFixed(3)}` : `${+(1 / value).toFixed(3)}:1`;
};

// "12 files → 38 DXF files"
export function cadTitle(item) {
  const totals = item.totals || {};
  return `${plural(item.fileCount ?? totals.files ?? 0, 'file')} → ${plural(totals.dxfs || 0, 'DXF file')}`;
}

// "3 scanned pages · 1 failed · stopped": only the facts worth reading, in that order.
export function cadFacts(item) {
  const totals = item.totals || {};
  const facts = [];
  if (totals.scanned) facts.push(plural(totals.scanned, 'scanned page'));
  if (totals.failed) facts.push(`${(totals.failed).toLocaleString()} failed`);
  if (totals.partial) facts.push(`${(totals.partial).toLocaleString()} partly converted`);
  if (totals.pagesFailed && !totals.failed && !totals.partial) facts.push(`${plural(totals.pagesFailed, 'page')} failed`);
  if (item.state === 'cancelled') facts.push('stopped');
  if (item.state === 'failed') facts.push('did not finish');
  return facts;
}

// "PDF to CAD · 12 files → 38 DXF files · 3 scanned pages · 1 failed"
export const cadSentence = item => ['PDF to CAD', cadTitle(item), ...cadFacts(item)].join(' · ');

export const cadProblem = item => item.status === 'failed' || item.status === 'partial_failure' || item.state === 'failed'
  || (item.totals?.failed || 0) > 0 || (item.totals?.partial || 0) > 0;

// The settings of the run as short chips: colours, size, and switches that differ from the usual ones.
export function cadSettings(item) {
  const options = item.options || {};
  const chips = [CAD_WORDS[options.colours] || CAD_WORDS.smart];
  chips.push(options.scale === 'factor' && ratio(options.scaleFactor) ? `Scale ${ratio(options.scaleFactor)}` : CAD_WORDS[options.scale] || CAD_WORDS.paper);
  for (const key of ON_BY_DEFAULT) if (options[key] === false) chips.push(NOT_READ[key]);
  for (const key of OFF_BY_DEFAULT) if (options[key] === true) chips.push(CAD_WORDS[key]);
  return chips;
}

// Where the DXF files went, in words.
export function cadDestination(item) {
  const output = item.output || {};
  if (output.mode === 'folder') return output.keepFolders === false ? 'One chosen folder' : 'One chosen folder, keeping sub-folders';
  return 'Beside the original files';
}

// One file of a run: "3 pages → 3 DXF files · 1 scanned" or its problem.
export function cadFileLine(file) {
  if (file.status === 'failed') return file.error || 'Could not be converted';
  const parts = [`${plural(file.pages || 0, 'page')} → ${plural(file.outputCount ?? file.pagesDone ?? 0, 'DXF file')}`];
  if (file.scanned) parts.push(`${file.scanned.toLocaleString()} scanned`);
  if (file.pagesFailed) parts.push(`${plural(file.pagesFailed, 'page')} failed`);
  if (file.status === 'stopped') parts.push('stopped before the end');
  if (file.renamed) parts.push('saved under a new name');
  return parts.join(' · ');
}
