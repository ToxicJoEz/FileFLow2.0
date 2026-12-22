// Shared helpers for the PDF Editor: fonts, geometry, page pictures and images.
import { getPy } from '../../utils/pywebview';

// The three built-in PDF fonts and the Windows fonts that look the same on screen.
// Their line-height must stay 1.2: the engine places saved text using the same layout.
export const FONTS = [
  { key: 'helvetica', label: 'Sans (Helvetica / Arial)', css: 'Arial, Helvetica, "Liberation Sans", sans-serif' },
  { key: 'times', label: 'Serif (Times)', css: '"Times New Roman", Times, "Liberation Serif", serif' },
  { key: 'courier', label: 'Mono (Courier)', css: '"Courier New", Courier, "Liberation Mono", monospace' },
];
export const fontCss = (key) => (FONTS.find((font) => font.key === key) || FONTS[0]).css;
export const LINE_HEIGHT = 1.2;

export const SWATCHES = ['#111111', '#ffffff', '#e11d48', '#f97316', '#facc15', '#22c55e', '#06b6d4', '#2563eb', '#8b5cf6', '#ec4899'];
export const MARK_COLORS = {
  highlight: ['#ffdd33', '#7ee787', '#7cc4ff', '#ff9bd2', '#ffb35c'],
  underline: ['#2563eb', '#e11d48', '#16a34a', '#111111'],
  strike: ['#dc2626', '#111111', '#2563eb'],
};

// Right-to-left letters (Arabic, Hebrew): typed text is written right to left.
export const hasRtl = (text) => /[֐-ࣿיִ-﷿ﹰ-﻿]/.test(text || '');

export const uid = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;

export const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

// --- page rotation -------------------------------------------------------------

// Pointer position -> point on the (unrotated) page, in PDF points from its top-left.
export function pointerToPage(event, outer, page, zoom) {
  const box = outer.getBoundingClientRect();
  const dx = event.clientX - (box.left + box.width / 2);
  const dy = event.clientY - (box.top + box.height / 2);
  const [x, y] = unrotate(dx, dy, page.rotate || 0);
  return { x: x / zoom + page.width / 2, y: y / zoom + page.height / 2 };
}

// A screen movement -> the same movement on the unrotated page.
export function unrotate(dx, dy, degrees) {
  switch (((degrees % 360) + 360) % 360) {
    case 90: return [dy, -dx];
    case 180: return [-dx, -dy];
    case 270: return [-dy, dx];
    default: return [dx, dy];
  }
}

export const isSideways = (page) => ((page.rotate || 0) / 90) % 2 !== 0;

// Items added while a page is turned on screen are turned back by the same amount, so they
// look upright where the user put them. turn = the page's on-screen turn at that moment.
// An item's x/y is its own top-left corner on the unturned page; w/h are its own size.
export function itemAxes(turn) {
  switch (((turn || 0) % 360 + 360) % 360) {
    case 90: return { u: [0, -1], v: [1, 0] };
    case 180: return { u: [-1, 0], v: [0, -1] };
    case 270: return { u: [0, 1], v: [-1, 0] };
    default: return { u: [1, 0], v: [0, 1] };
  }
}

// An upright-on-screen box drawn on the page (page coordinates) -> the item's own corner and size.
export function boxToItem(box, turn) {
  switch (((turn || 0) % 360 + 360) % 360) {
    case 90: return { x: box.x, y: box.y + box.h, w: box.h, h: box.w };
    case 180: return { x: box.x + box.w, y: box.y + box.h, w: box.w, h: box.h };
    case 270: return { x: box.x + box.w, y: box.y, w: box.h, h: box.w };
    default: return { x: box.x, y: box.y, w: box.w, h: box.h };
  }
}

// Place an item of size w x h (its own frame) centred on a page point.
export function centredItem(point, w, h, turn) {
  const { u, v } = itemAxes(turn);
  return { x: point.x - (u[0] * w + v[0] * h) / 2, y: point.y - (u[1] * w + v[1] * h) / 2, w, h };
}

// --- page pictures ---------------------------------------------------------------

const pictures = new Map();      // `${session}:${src}@${scale}` -> Promise<url>
const pictureBase = new Map();   // session -> local picture address from the engine

// The engine serves page pictures from a local address (fast, no copying through the
// Python bridge). The browser fetches and decodes them in the background.
export function registerSession(session, pageUrl) {
  if (pageUrl) pictureBase.set(session, pageUrl);
}

export const scaleBucket = (scale) => clamp(Math.ceil(scale * 4) / 4, 0.25, 4);

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.decoding = 'async';
    img.onload = () => (img.decode ? img.decode().catch(() => {}) : Promise.resolve()).then(() => resolve(url));
    img.onerror = () => reject(new Error('This page could not be shown.'));
    img.src = url;
  });
}

// `version` changes whenever the page's own content was edited, so a new picture is made.
export function pagePicture(session, src, scale, version = 0) {
  const bucket = scaleBucket(scale);
  const key = `${session}:${src}#${version}@${bucket}`;
  if (!pictures.has(key)) {
    const base = pictureBase.get(session);
    const job = base
      ? loadImage(`${base}&i=${src}&scale=${bucket}&v=${version}`)
      : getPy().then((api) => api.pdf_editor_page(session, src, bucket)).then((result) => {
        if (!result || result.error) throw new Error(result?.error || 'This page could not be shown.');
        return result.url;
      });
    pictures.set(key, job);
    job.then((url) => { job.settled = url; }, () => pictures.delete(key));
    // Keep memory in check: forget the oldest pictures beyond 120.
    if (pictures.size > 120) pictures.delete(pictures.keys().next().value);
  }
  return pictures.get(key);
}

// A picture that is already loaded (any sharpness), to show at once while a sharper one loads.
export function anyLoadedPicture(session, src, version = 0) {
  for (const [key, job] of pictures) {
    if (key.startsWith(`${session}:${src}#${version}@`) && job.settled) return job.settled;
  }
  return null;
}

export function forgetPictures(session) {
  pictureBase.delete(session);
  for (const key of [...pictures.keys()]) if (key.startsWith(`${session}:`)) pictures.delete(key);
  for (const key of [...elementCache.keys()]) if (key.startsWith(`${session}:`)) elementCache.delete(key);
}

// --- what is already on a page -----------------------------------------------------

const elementCache = new Map();
// Text blocks, shapes, pictures and groups already in the PDF (positions in page points).
export function pageElements(session, src) {
  const key = `${session}:${src}`;
  if (!elementCache.has(key)) {
    const job = getPy().then((api) => api.pdf_editor_elements(session, src)).then((result) => {
      if (!result || result.error) throw new Error(result?.error || 'This page could not be read.');
      return result;
    });
    elementCache.set(key, job);
    job.then((value) => { job.settled = value; }, () => elementCache.delete(key));
  }
  return elementCache.get(key);
}
export const loadedElements = (session, src) => elementCache.get(`${session}:${src}`)?.settled || null;

let fontList = null;
// Fonts installed on this PC that the engine can write with (plus the standard PDF fonts).
export function systemFonts() {
  if (!fontList) {
    fontList = getPy().then((api) => api.pdf_editor_fonts()).then((result) => result?.fonts || [])
      .catch(() => []);
  }
  return fontList;
}

// CSS font stack for a font of the PDF (or an installed family name) so on-screen
// editing looks like the page.
const SERIF_HINT = /(times|serif|georgia|cambria|caladea|garamond|book|palatino|minion|roman)/i;
const MONO_HINT = /(mono|courier|consol)/i;
const CSS_ALIASES = { Helvetica: 'Arial, Helvetica', Times: '"Times New Roman", Times', Courier: '"Courier New", Courier', Carlito: 'Carlito, Calibri', Caladea: 'Caladea, Cambria' };
export function fontStack(font) {
  const family = typeof font === 'string' ? font : (font?.family || '');
  const generic = (typeof font === 'object' && font?.mono) || MONO_HINT.test(family) ? 'monospace'
    : (typeof font === 'object' && font?.serif) || SERIF_HINT.test(family) ? 'serif' : 'sans-serif';
  const named = CSS_ALIASES[family] || (family ? `"${family.replace(/"/g, '')}"` : '');
  return [named, generic === 'serif' ? '"Times New Roman"' : generic === 'monospace' ? '"Courier New"' : 'Arial', generic].filter(Boolean).join(', ');
}

const wordCache = new Map();
export function pageWords(session, src) {
  const key = `${session}:${src}`;
  if (!wordCache.has(key)) {
    const job = getPy().then((api) => api.pdf_editor_words(session, src)).then((result) => {
      if (!result || result.error) throw new Error(result?.error || 'Text on this page could not be read.');
      return result.words || [];
    });
    wordCache.set(key, job);
    job.catch(() => wordCache.delete(key));
  }
  return wordCache.get(key);
}

// Words touched by a dragged box -> one rectangle per line (for highlight/underline/strike).
export function wordsToLines(words, box) {
  const hit = words.filter(([x, y, w, h]) => x < box.x + box.w && x + w > box.x && y < box.y + box.h && y + h > box.y);
  const lines = [];
  for (const [x, y, w, h] of hit.sort((a, b) => a[1] - b[1] || a[0] - b[0])) {
    const mid = y + h / 2;
    const line = lines.find((l) => Math.abs(l.y + l.h / 2 - mid) < Math.max(l.h, h) * 0.5);
    if (line) {
      const right = Math.max(line.x + line.w, x + w);
      const bottom = Math.max(line.y + line.h, y + h);
      line.x = Math.min(line.x, x);
      line.y = Math.min(line.y, y);
      line.w = right - line.x;
      line.h = bottom - line.y;
    } else {
      lines.push({ x, y, w, h });
    }
  }
  return lines.map((l) => [l.x, l.y, l.w, l.h]);
}

// --- images ----------------------------------------------------------------------

const MAX_SIDE = 2000;

function toBase64(bytes) {
  let out = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) out += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
  return btoa(out);
}

// A picked image file -> raw pixels the engine can embed (keeps transparency).
export function readImage(file) {
  return new Promise((resolve, reject) => {
    if (!file || !/^image\/(png|jpe?g|gif|webp|bmp)$/i.test(file.type)) {
      reject(new Error('Choose a PNG, JPG, GIF, WebP or BMP image.'));
      return;
    }
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      const ratio = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
      const pw = Math.max(1, Math.round(img.naturalWidth * ratio));
      const ph = Math.max(1, Math.round(img.naturalHeight * ratio));
      const canvas = document.createElement('canvas');
      canvas.width = pw;
      canvas.height = ph;
      const ctx = canvas.getContext('2d');
      ctx.drawImage(img, 0, 0, pw, ph);
      const data = ctx.getImageData(0, 0, pw, ph).data;
      const preview = canvas.toDataURL('image/png');
      URL.revokeObjectURL(url);
      resolve({ pw, ph, rgba: toBase64(new Uint8Array(data.buffer)), preview, name: file.name });
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('That image could not be opened.')); };
    img.src = url;
  });
}

// --- text measuring --------------------------------------------------------------

let measurer = null;
// Size of a text item in points (no wrapping: each line is as wide as its text).
export function measureText(item) {
  if (!measurer) {
    measurer = document.createElement('div');
    Object.assign(measurer.style, { position: 'absolute', visibility: 'hidden', whiteSpace: 'pre', left: '-9999px', top: '0', lineHeight: String(LINE_HEIGHT) });
    document.body.appendChild(measurer);
  }
  measurer.style.fontFamily = fontCss(item.font);
  measurer.style.fontSize = '100px';
  measurer.style.fontWeight = item.bold ? '700' : '400';
  measurer.style.fontStyle = item.italic ? 'italic' : 'normal';
  measurer.textContent = (item.text || ' ') + (String(item.text || '').endsWith('\n') ? ' ' : '');
  const factor = (item.size || 12) / 100;
  return { w: Math.max(4, measurer.offsetWidth * factor), h: Math.max(item.size * LINE_HEIGHT, measurer.offsetHeight * factor) };
}

export const formatBytes = (bytes) => {
  if (!bytes && bytes !== 0) return '';
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};
