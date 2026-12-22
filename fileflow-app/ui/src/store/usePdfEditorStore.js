// PDF Editor state. Kept outside the page so switching tools or pages in the app
// does not lose unsaved edits. Every change is a list entry (nothing touches the
// file until Save), so undo/redo is just moving between snapshots of that list.
import { create } from 'zustand';
import { uid } from '../components/pdf-editor/pdfEditorUtils';

const HISTORY_LIMIT = 150;

const initial = {
  doc: null,            // { session, path, name, bytes, signed, hasForm }
  pages: [],            // final page order: { key, src, width, height, rotate }
  items: [],            // added content: text, image, rect, ellipse, whiteout, highlight, underline, strike
  existing: {},         // changes to what is already in the PDF: { [pageKey]: { [elementId]: change } }
  versions: {},         // { [pageKey]: number } picture version of pages whose content changed (not undoable)
  past: [],
  future: [],
  selectedId: null,
  tool: 'select',
  dirty: false,
  lastSaved: null,      // { path, bytes, pages }
  similar: null,        // "Select similar": { source, find, count, pages, matches: { [pageKey]: [elementId] } }
};

export const DEFAULT_STYLE = {
  text: { font: 'helvetica', size: 14, color: '#111111', bold: false, italic: false },
  rect: { fill: '', stroke: '#2563eb', strokeWidth: 2 },
  ellipse: { fill: '', stroke: '#e11d48', strokeWidth: 2 },
  highlight: { color: '#ffdd33' },
  underline: { color: '#2563eb' },
  strike: { color: '#dc2626' },
};

export const usePdfEditorStore = create((set, get) => ({
  ...initial,
  style: structuredClone(DEFAULT_STYLE),

  load(doc) {
    set({
      ...initial,
      doc: { session: doc.session, path: doc.path, name: doc.name, bytes: doc.bytes, signed: doc.signed, hasForm: doc.hasForm },
      pages: doc.pages.map((page) => ({ key: String(page.index), src: page.index, width: page.width, height: page.height, rotate: 0 })),
    });
  },

  reset() { set({ ...initial }); },

  setTool(tool) { set({ tool, selectedId: tool === 'select' ? get().selectedId : null }); },
  select(selectedId) {
    const { similar } = get();
    set({ selectedId, ...(similar && similar.source !== selectedId ? { similar: null } : {}) });
  },
  setSimilar(similar) { set({ similar }); },
  setStyle(kind, patch) { set({ style: { ...get().style, [kind]: { ...get().style[kind], ...patch } } }); },

  // One undoable step.
  commit(change) {
    const { pages, items, existing, past } = get();
    const next = change({ pages, items, existing });
    if (!next || ((next.pages ?? pages) === pages && (next.items ?? items) === items && (next.existing ?? existing) === existing)) return;
    set({
      pages: next.pages ?? pages,
      items: next.items ?? items,
      existing: next.existing ?? existing,
      past: [...past, { pages, items, existing }].slice(-HISTORY_LIMIT),
      future: [],
      dirty: true,
    });
  },

  // Changes to something already in the PDF. `patch` is merged into that element's change;
  // a function gets the current change and returns the new one.
  editExisting(pageKey, id, patch) {
    get().commit(({ existing }) => {
      const page = existing[pageKey] || {};
      const current = page[id] || { id };
      const next = typeof patch === 'function' ? patch(current) : { ...current, ...patch };
      if (!next) {
        const rest = { ...page };
        delete rest[id];
        return { existing: { ...existing, [pageKey]: rest } };
      }
      return { existing: { ...existing, [pageKey]: { ...page, [id]: { ...next, id } } } };
    });
  },
  // Many changes from "Select similar" at once, as one undo step. `byPage` holds the full
  // change for each element (the engine already merged the user's own changes into it).
  applyExistingBatch(byPage) {
    get().commit(({ existing }) => {
      let next = existing;
      for (const [pageKey, list] of Object.entries(byPage || {})) {
        if (!list?.length) continue;
        const page = { ...(next[pageKey] || {}) };
        for (const change of list) if (change?.id) page[change.id] = change;
        next = { ...next, [pageKey]: page };
      }
      return next === existing ? null : { existing: next };
    });
  },
  setVersion(pageKey, version) { set({ versions: { ...get().versions, [pageKey]: version } }); },

  addItem(item) {
    const full = { id: uid(), ...item };
    get().commit(({ items }) => ({ items: [...items, full] }));
    set({ selectedId: full.id });
    return full.id;
  },
  updateItem(id, patch) {
    get().commit(({ items }) => ({ items: items.map((item) => (item.id === id ? { ...item, ...patch } : item)) }));
  },
  removeItem(id) {
    get().commit(({ items }) => ({ items: items.filter((item) => item.id !== id) }));
    if (get().selectedId === id) set({ selectedId: null });
  },
  duplicateItem(id) {
    const item = get().items.find((entry) => entry.id === id);
    if (!item) return;
    const copy = { ...item, id: uid() };
    if ('x' in copy) { copy.x += 12; copy.y += 12; }
    get().commit(({ items }) => ({ items: [...items, copy] }));
    set({ selectedId: copy.id });
  },

  rotatePage(key, by) {
    get().commit(({ pages }) => ({ pages: pages.map((page) => (page.key === key ? { ...page, rotate: (((page.rotate + by) % 360) + 360) % 360 } : page)) }));
  },
  deletePage(key) {
    const { pages } = get();
    if (pages.length <= 1) return false;
    get().commit(({ pages: list, items }) => ({ pages: list.filter((page) => page.key !== key), items: items.filter((item) => item.page !== key) }));
    // Changes to the deleted page's own content stay in the history but are not saved (see buildEdits).
    return true;
  },
  movePage(from, to) {
    get().commit(({ pages }) => {
      if (from === to || from < 0 || to < 0 || from >= pages.length || to >= pages.length) return null;
      const list = [...pages];
      const [moved] = list.splice(from, 1);
      list.splice(to, 0, moved);
      return { pages: list };
    });
  },
  addBlankPage(after) {
    const { pages } = get();
    const reference = pages[after] || pages[pages.length - 1];
    const sideways = reference && (reference.rotate / 90) % 2 !== 0;
    const page = {
      key: `blank-${uid()}`, src: null,
      width: reference ? (sideways ? reference.height : reference.width) : 595.28,
      height: reference ? (sideways ? reference.width : reference.height) : 841.89,
      rotate: 0,
    };
    get().commit(({ pages: list }) => {
      const next = [...list];
      next.splice(after + 1, 0, page);
      return { pages: next };
    });
    return page.key;
  },

  undo() {
    const { past, future, pages, items, existing } = get();
    if (!past.length) return;
    const previous = past[past.length - 1];
    set({ ...previous, past: past.slice(0, -1), future: [{ pages, items, existing }, ...future], dirty: true, selectedId: null, similar: null });
  },
  redo() {
    const { past, future, pages, items, existing } = get();
    if (!future.length) return;
    const [next, ...rest] = future;
    set({ ...next, past: [...past, { pages, items, existing }], future: rest, dirty: true, selectedId: null, similar: null });
  },

  markSaved(result) { set({ dirty: false, lastSaved: result }); },
}));

// What the engine needs to write the file.
export function buildEdits({ pages, items, existing }) {
  const kept = new Set(pages.map((page) => page.key));
  const changes = {};
  for (const [key, entries] of Object.entries(existing || {})) {
    const list = Object.values(entries || {});
    if (kept.has(key) && !key.startsWith('blank-') && list.length) changes[key] = list;
  }
  return {
    pages: pages.map((page) => ({ key: page.key, rotate: page.rotate, width: page.width, height: page.height })),
    items: items.map(({ id: _id, preview: _preview, name: _name, ...rest }) => rest),
    existing: changes,
  };
}

// Selection of something already in the PDF is stored as "x:<pageKey>:<elementId>".
export const existingKey = (pageKey, id) => `x:${pageKey}:${id}`;
export function parseExistingKey(value) {
  if (typeof value !== 'string' || !value.startsWith('x:')) return null;
  const rest = value.slice(2);
  const cut = rest.lastIndexOf(':');
  return { page: rest.slice(0, cut), id: rest.slice(cut + 1) };
}

// Number of changes (added items + changed existing elements), for the top bar.
export function countChanges({ items, existing }) {
  let count = items.length;
  for (const entries of Object.values(existing || {})) count += Object.keys(entries || {}).length;
  return count;
}
