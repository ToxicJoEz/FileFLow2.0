// PDF to CAD state. Lives outside the page so switching tools keeps the file list and a run.
// Only the user's choices (where files go, colours, size, switches) are kept between app starts;
// the file list, page counts and the run are not.
import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';

export const DEFAULT_SETTINGS = {
  recursive: true,
  output: { mode: 'beside', folder: '', keepFolders: true },
  colours: 'smart',
  scale: 'paper',
  scaleFactor: '100',       // kept as typed, so the box can be empty while editing
  readScans: true,
  plottedLettering: true,
  notesAsParagraphs: false,
  dimensionObjects: false,
  symbolBlocks: false,
  smallFiles: false,
  readPen: false,
  moreOpen: false,
};

const SETTING_KEYS = Object.keys(DEFAULT_SETTINGS);
const key = (path) => String(path).replaceAll('/', '\\').toLowerCase();

export const usePdfCadStore = create(persist((set, get) => ({
  ...DEFAULT_SETTINGS,
  files: [],          // entries from pdf_cad_list: { path, name, folder, bytes, root, relative, kind }
  info: {},           // path -> { pages, scanned, estimate } | { error } | { unknown: true }
  job: null,          // last snapshot of the run shown on the page
  dismissed: null,    // id of a finished run the user put away with "Convert more"

  // --- files
  addFiles(list) {
    const known = new Set(get().files.map((f) => key(f.path)));
    const fresh = [];
    for (const file of list || []) {
      const k = key(file.path);
      if (known.has(k)) continue;
      known.add(k);
      fresh.push(file);
    }
    if (fresh.length) set({ files: [...get().files, ...fresh] });
    return fresh.length;
  },
  removeFile(path) {
    const info = { ...get().info };
    delete info[path];
    set({ files: get().files.filter((f) => f.path !== path), info });
  },
  clearFiles() { set({ files: [], info: {} }); },
  setFiles(files) { set({ files, info: {} }); },
  mergeInfo(patch) { set({ info: { ...get().info, ...patch } }); },

  // --- settings
  setOption(name, value) { set({ [name]: value }); },
  setOutput(patch) { set({ output: { ...get().output, ...patch } }); },

  // --- run
  setJob(job) { set({ job }); },
  // "Convert more": the finished run is put away and the list starts empty again.
  startOver() {
    const job = get().job;
    set({ job: null, dismissed: job?.job || get().dismissed, files: [], info: {} });
  },
}), {
  name: 'fileflow_pdf_cad',
  version: 1,
  storage: createJSONStorage(() => localStorage),
  partialize: (s) => Object.fromEntries(SETTING_KEYS.map((k) => [k, s[k]])),
  merge: (saved, current) => ({
    ...current,
    ...(saved || {}),
    output: { ...DEFAULT_SETTINGS.output, ...(saved?.output || {}) },
  }),
}));
