// PDF to CAD: small helpers for times, names and the options sent to the engine.
import { formatBytes, plural } from '../bulk-edit/bulkUtils';

export { formatBytes, plural };

export const isActive = (job) => Boolean(job && (job.state === 'running' || job.state === 'stopping'));
export const isFinished = (job) => Boolean(job && !isActive(job));

// "45 s", "1 min 12 s", "1 h 3 min"
export function formatDuration(seconds) {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return s % 60 ? `${m} min ${s % 60} s` : `${m} min`;
  const h = Math.floor(m / 60);
  return m % 60 ? `${h} h ${m % 60} min` : `${h} h`;
}

// A rough length of time: "under a minute", "about 4 min", "about 1 h 20 min".
export function formatAbout(seconds) {
  const s = Number(seconds);
  if (!Number.isFinite(s) || s < 0) return '';
  if (s < 50) return 'under a minute';
  const m = Math.max(1, Math.round(s / 60));
  if (m < 60) return `about ${m} min`;
  const h = Math.floor(m / 60);
  const rest = Math.round((m % 60) / 5) * 5;
  return rest ? `about ${h} h ${rest} min` : `about ${h} h`;
}

// The same, without "about", for a small tile: "under 1 min", "4 min", "1 h 20 min".
export function formatShort(seconds) {
  const text = formatAbout(seconds);
  return text === 'under a minute' ? 'under 1 min' : text.replace(/^about /, '');
}

// Time left during a run: "a few seconds left", "about 30 s left", "about 2 min left".
export function formatLeft(seconds) {
  const s = Number(seconds);
  if (!Number.isFinite(s) || s < 0) return '';
  if (s <= 10) return 'a few seconds left';
  if (s < 50) return `about ${Math.ceil(s / 10) * 10} s left`;
  return `${formatAbout(s)} left`;
}

export const stem = (name) => String(name || 'Drawing').replace(/\.[^.\\/]+$/, '');

// How the DXF files of a file are named (see free_name in engine/pdf_cad.py).
export function dxfNames(name, pages) {
  const base = stem(name);
  if (pages === 1) return [`${base}.dxf`];
  return [`${base} - 1.dxf`, `${base} - 2.dxf`];
}

export function scaleFactorValid(value) {
  const n = Number(String(value).replace(',', '.'));
  return Number.isFinite(n) && n > 0 && n <= 1e6;
}

// The options object pdf_cad_start expects, from the saved choices.
export function buildOptions(s) {
  return {
    output: { mode: s.output.mode, folder: s.output.mode === 'folder' ? s.output.folder : '', keepFolders: s.output.keepFolders },
    colours: s.colours,
    scale: s.scale,
    scaleFactor: s.scale === 'factor' ? Number(String(s.scaleFactor).replace(',', '.')) : 1,
    readScans: s.readScans,
    plottedLettering: s.plottedLettering,
    notesAsParagraphs: s.notesAsParagraphs,
    dimensionObjects: s.dimensionObjects,
    symbolBlocks: s.symbolBlocks,
    smallFiles: s.smallFiles,
    readPen: s.readPen,
  };
}

// Totals for the files about to be converted. Files still being read count as unknown.
export function batchTotals(files, info) {
  let pages = 0; let scanned = 0; let seconds = 0; let unreadable = 0; let pending = 0; let unknown = 0;
  for (const file of files) {
    const i = info[file.path];
    if (!i) { pending += 1; continue; }
    if (i.error) { unreadable += 1; continue; }
    if (i.unknown) { unknown += 1; continue; }
    // a file tried again makes only the pages that were not converted before
    const share = Array.isArray(file.pages) && i.pages ? Math.min(1, file.pages.length / i.pages) : 1;
    pages += Array.isArray(file.pages) ? file.pages.length : (i.pages || 0);
    scanned += Math.round((i.scanned || 0) * share);
    seconds += (i.estimate || 0) * share;
  }
  return { files: files.length - unreadable, pages, scanned, seconds, unreadable, pending, unknown };
}

// What to tell the user about one converted file, from its page details.
export function fileNotes(file, options = {}) {
  const details = file.details || [];
  const unsure = details.reduce((sum, d) => sum + (Number(d.unsure) || 0), 0);
  const comments = details.reduce((sum, d) => sum + (Number(d.comments) || 0), 0);
  const scaleMissing = options.scale === 'drawing'
    ? details.filter((d) => d.drawing_scale === 'not found').map((d) => d.page)
    : [];
  const scales = options.scale === 'drawing'
    ? [...new Set(details.map((d) => d.drawing_scale).filter((v) => v && v !== 'not found'))]
    : [];
  return { unsure, comments, scaleMissing, scales };
}

// "page 3", "pages 3 and 5", "pages 2, 4 and 7"
export function pageList(pages) {
  if (!pages.length) return '';
  if (pages.length === 1) return `page ${pages[0]}`;
  return `pages ${pages.slice(0, -1).join(', ')} and ${pages[pages.length - 1]}`;
}

export const baseName = (path) => String(path || '').split(/[\\/]/).pop();
export const parentFolder = (path) => String(path || '').replace(/[\\/][^\\/]*$/, '');
