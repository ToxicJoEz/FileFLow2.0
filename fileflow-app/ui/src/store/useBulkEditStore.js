// Bulk PDF Edit state. Lives outside the page so switching tools keeps everything, and the
// whole workspace (files, rules, steps, output choices, where you were) is kept between app
// starts too; files that were moved or deleted meanwhile are dropped when the page opens.
import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import { newAction, newRule, uid } from '../components/bulk-edit/bulkUtils';

const SAVED_KEY = 'fileflow_bulk_recipes';

export const useBulkEditStore = create(persist((set, get) => ({
  files: [],             // { path, name, folder, bytes, root, relative }
  selected: null,        // path of the file shown in the preview
  recursive: true,
  rules: [],             // { id, title, off, open, find, act }
  actions: [],           // { id, kind, off, open, ...settings }
  overlap: 'skip',       // 'skip' | 'fit'
  output: { folder: '', pattern: '{name} (edited)', keepFolders: true, skipUnchanged: false },
  page: 0,               // preview page (0-based, in the selected file)
  scan: null,            // last "Check all files" result { job, state, results: {path: result}, totals }
  inventory: null,       // styles found in the files

  // --- files
  addFiles(list) {
    const known = new Set(get().files.map((f) => f.path.toLowerCase()));
    const fresh = list.filter((f) => !known.has(f.path.toLowerCase()));
    if (!fresh.length) return 0;
    const files = [...get().files, ...fresh];
    set({ files, selected: get().selected || files[0]?.path || null, inventory: null });
    return fresh.length;
  },
  removeFile(path) {
    const files = get().files.filter((f) => f.path !== path);
    const selected = get().selected === path ? (files[0]?.path || null) : get().selected;
    set({ files, selected, page: get().selected === path ? 0 : get().page, inventory: null });
  },
  clearFiles() { set({ files: [], selected: null, page: 0, scan: null, inventory: null }); },
  select(path) { if (path !== get().selected) set({ selected: path, page: 0 }); },
  setPage(page) { set({ page: Math.max(0, page) }); },
  setRecursive(recursive) { set({ recursive }); },
  setInventory(inventory) { set({ inventory }); },
  setScan(scan) { set({ scan }); },

  // --- rules
  addRule(template = 'blank', patch = {}) {
    const rule = { ...newRule(template), ...patch };
    set({ rules: [...get().rules.map((r) => ({ ...r, open: false })), rule], scan: null });
    return rule.id;
  },
  updateRule(id, fn) {
    set({ rules: get().rules.map((r) => (r.id === id ? (typeof fn === 'function' ? fn(r) : { ...r, ...fn }) : r)), scan: null });
  },
  setFind(id, patch) { get().updateRule(id, (r) => ({ ...r, find: { ...r.find, ...patch } })); },
  // Changing what a rule does takes it back to "find only" until Apply is pressed again.
  setAct(id, patch) { get().updateRule(id, (r) => ({ ...r, act: { ...r.act, ...patch }, applied: false })); },
  // lastApplied: the rule applied most recently; the preview highlights only what it changed.
  lastApplied: null,
  applyRule(id, applied = true) {
    get().updateRule(id, { applied });
    if (applied) set({ lastApplied: id });
    else if (get().lastApplied === id) set({ lastApplied: null });
  },
  removeRule(id) { set({ rules: get().rules.filter((r) => r.id !== id), scan: null }); },
  duplicateRule(id) {
    const list = get().rules;
    const index = list.findIndex((r) => r.id === id);
    if (index < 0) return;
    const copy = { ...structuredClone(list[index]), id: uid(), open: true };
    const rules = [...list];
    rules.splice(index + 1, 0, copy);
    set({ rules, scan: null });
  },
  moveRule(id, by) { set({ rules: move(get().rules, id, by), scan: null }); },

  // --- page steps
  addAction(kind) {
    const action = newAction(kind);
    set({ actions: [...get().actions.map((a) => ({ ...a, open: false })), action], scan: null });
    return action.id;
  },
  updateAction(id, patch) {
    set({ actions: get().actions.map((a) => (a.id === id ? { ...a, ...(typeof patch === 'function' ? patch(a) : patch) } : a)), scan: null });
  },
  removeAction(id) { set({ actions: get().actions.filter((a) => a.id !== id), scan: null }); },
  moveAction(id, by) { set({ actions: move(get().actions, id, by), scan: null }); },

  setOverlap(overlap) { set({ overlap, scan: null }); },
  setOutput(patch) { set({ output: { ...get().output, ...patch } }); },
  clearRecipe() { set({ rules: [], actions: [], scan: null }); },
  loadRecipe(recipe) {
    const fresh = (list, maker) => (list || []).map((entry) => ({ ...maker(entry), id: uid(), open: false }));
    set({
      rules: fresh(recipe.rules, (r) => ({ ...newRule('blank'), ...r, find: { ...newRule('blank').find, ...r.find }, act: { ...newRule('blank').act, ...r.act } })),
      actions: fresh(recipe.actions, (a) => ({ ...newAction(a.kind), ...a })),
      overlap: recipe.overlap === 'fit' ? 'fit' : 'skip',
      scan: null,
    });
  },
}), {
  name: 'fileflow_bulk_edit',
  storage: createJSONStorage(() => localStorage),
  version: 1,
  // Stamp pictures live in the engine only while the app runs: the small preview copy is kept
  // and handed to the engine again when the page opens (restoreWorkspace in BulkEdit.jsx).
  partialize: (s) => ({
    files: s.files,
    selected: s.selected,
    page: s.page,
    lastApplied: s.lastApplied,
    rules: s.rules,
    actions: s.actions.map((a) => (a.kind === 'stamp' ? { ...a, image: '' } : a)),
    overlap: s.overlap,
    output: s.output,
    recursive: s.recursive,
  }),
}));

function move(list, id, by) {
  const index = list.findIndex((entry) => entry.id === id);
  const target = index + by;
  if (index < 0 || target < 0 || target >= list.length) return list;
  const next = [...list];
  const [item] = next.splice(index, 1);
  next.splice(target, 0, item);
  return next;
}

export function recipeIsEmpty(state) {
  return !state.rules.some((r) => !r.off) && !state.actions.some((a) => !a.off);
}

// --- saved recipes (this PC only) -------------------------------------------------
export function savedRecipes() {
  try {
    const list = JSON.parse(localStorage.getItem(SAVED_KEY) || '[]');
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

export function saveRecipe(name, state) {
  const list = savedRecipes().filter((entry) => entry.name.toLowerCase() !== name.toLowerCase());
  const recipe = {
    name,
    savedAt: new Date().toISOString(),
    rules: state.rules.map(({ id: _id, open: _open, ...rest }) => rest),
    actions: state.actions.map(({ id: _id, open: _open, preview: _preview, image: _image, ...rest }) => rest),
    overlap: state.overlap,
  };
  const next = [recipe, ...list].slice(0, 40);
  localStorage.setItem(SAVED_KEY, JSON.stringify(next));
  return next;
}

export function deleteSavedRecipe(name) {
  const next = savedRecipes().filter((entry) => entry.name !== name);
  localStorage.setItem(SAVED_KEY, JSON.stringify(next));
  return next;
}
