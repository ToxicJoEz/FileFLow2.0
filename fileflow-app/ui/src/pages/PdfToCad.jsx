// PDF to CAD: drawings in PDFs, scans and photos become DXF files, one per page.
// Files on the left, settings in the middle, progress and results on the right (stacked on
// narrow windows). The run happens in the engine (engine/pdf_cad.py); this page starts it,
// follows it and shows what came out. Leaving the page never loses a run: it carries on and
// the page picks it up again when it opens.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { CheckCircle2, FolderInput, Loader2, TriangleAlert, X } from 'lucide-react';
import CadFilesPanel from '../components/pdf-cad/CadFilesPanel';
import CadSettingsPanel from '../components/pdf-cad/CadSettingsPanel';
import CadRunPanel from '../components/pdf-cad/CadRunPanel';
import CadPreview from '../components/pdf-cad/CadPreview';
import { batchTotals, buildOptions, formatLeft, isActive, parentFolder, plural, scaleFactorValid } from '../components/pdf-cad/cadUtils';
import { usePdfCadStore } from '../store/usePdfCadStore';
import { getPy } from '../utils/pywebview';

const POLL_MS = 400;
const INSPECT_BATCH = 3;
const norm = (path) => String(path).replaceAll('/', '\\').toLowerCase();
const store = usePdfCadStore.getState;
const entryFrom = (f) => ({ path: f.path, name: f.name, kind: f.kind, folder: parentFolder(f.path), relative: f.relative || '', root: '', bytes: 0 });
// A finished run the user put away: the engine forgets it too, so it does not come back when the
// window reloads.
function dismissRun(id) {
  if (id) getPy().then((api) => api.pdf_cad_dismiss?.(id)).catch(() => {});
}

// The pages of a file still to make after a run: none left means the whole file goes again.
function pagesLeft(f) {
  const all = f.only?.length ? f.only : Array.from({ length: f.pages || 0 }, (_, i) => i + 1);
  const made = new Set((f.details || []).map((d) => d.page));
  return made.size ? all.filter((n) => !made.has(n)) : [];
}

// Page counts are read a few files at a time in the background, so the list fills in as it goes.
// One loop for the whole app (the page can close and open again meanwhile). It pauses while a run
// is shown: the run reads the files itself.
let pumping = false;
async function pumpInspect() {
  if (pumping) return;
  pumping = true;
  try {
    for (;;) {
      const state = store();
      if (state.job) break;
      const todo = state.files.filter((f) => !state.info[f.path]).slice(0, INSPECT_BATCH).map((f) => f.path);
      if (!todo.length) break;
      const patch = {};
      try {
        const api = await getPy();
        const result = await api.pdf_cad_inspect(todo);
        if (!result || result.error) throw new Error(result?.error);
        const found = new Map(Object.entries(result.files || {}).map(([path, value]) => [norm(path), value]));
        todo.forEach((path) => { patch[path] = found.get(norm(path)) || { unknown: true }; });
      } catch {
        // Counting failed, not the file: it can still be converted, the count just stays unknown.
        todo.forEach((path) => { patch[path] = { unknown: true }; });
      }
      const alive = new Set(store().files.map((f) => f.path));
      store().mergeInfo(Object.fromEntries(Object.entries(patch).filter(([path]) => alive.has(path))));
    }
  } finally {
    pumping = false;
  }
}

// A status reply with changedOnly lists just the files that changed: they replace their old
// copies by index, and every other file keeps its object (so its row does not redraw).
function merge(previous, snapshot) {
  if (!snapshot.changedOnly) return snapshot;
  if (!previous || previous.job !== snapshot.job) return null;
  const files = previous.files.slice();
  for (const file of snapshot.files || []) files[file.index] = file;
  return { ...snapshot, files };
}

// Keeps the time left steady: small corrections from the engine are absorbed by the countdown,
// so the number does not flicker up and down with every update.
function withSteadyEta(previous, snapshot) {
  const now = Date.now();
  const next = { ...snapshot, _at: now };
  if (!previous || previous.job !== snapshot.job || previous.eta == null || snapshot.eta == null || !previous._at) return next;
  const counting = Math.max(0, previous.eta - (now - previous._at) / 1000);
  if (counting > 0 && Math.abs(snapshot.eta - counting) < Math.max(8, counting * 0.15)) next.eta = counting;
  return next;
}

function useNotice() {
  const [notice, setNotice] = useState(null);
  const timer = useRef(null);
  const show = useCallback((text, tone = 'info') => {
    clearTimeout(timer.current);
    setNotice({ text, tone, id: Date.now() });
    // Problems stay until closed; good news goes away by itself.
    if (tone !== 'error') timer.current = setTimeout(() => setNotice(null), 6000);
  }, []);
  const hide = useCallback(() => { clearTimeout(timer.current); setNotice(null); }, []);
  useEffect(() => () => clearTimeout(timer.current), []);
  return [notice, show, hide];
}

// What a screen reader hears: only when the stage or the tens of percent change.
function announcement(job) {
  if (!job) return '';
  if (job.state === 'stopping') return 'Stopping after the pages in progress.';
  if (job.state === 'running') {
    if (job.phase === 'reading') return `Getting files ready, ${Math.floor(((job.filesRead || 0) / Math.max(job.total, 1)) * 4) * 25} percent.`;
    return `Converting, ${Math.floor((job.progress || 0) * 10) * 10} percent done.`;
  }
  if (job.state === 'failed') return `The conversion stopped. ${job.error || ''}`;
  if (job.state === 'cancelled') return `Stopped. ${plural(job.dxfs, 'DXF file')} made.`;
  const failedFiles = job.counts?.failed || 0;
  const failedPages = (job.files || []).filter((f) => f.status !== 'failed').reduce((sum, f) => sum + (f.pagesFailed || 0), 0);
  const problems = [failedFiles ? `${plural(failedFiles, 'file')} could not be converted` : '', failedPages ? `${plural(failedPages, 'page')} could not be converted` : ''].filter(Boolean);
  return `Finished. ${plural(job.dxfs, 'DXF file')} made${problems.length ? `. ${problems.join(', ')}` : ''}.`;
}

export default function PdfToCad() {
  const files = usePdfCadStore((s) => s.files);
  const info = usePdfCadStore((s) => s.info);
  const job = usePdfCadStore((s) => s.job);
  const output = usePdfCadStore((s) => s.output);
  const scale = usePdfCadStore((s) => s.scale);
  const scaleFactor = usePdfCadStore((s) => s.scaleFactor);
  const recursive = usePdfCadStore((s) => s.recursive);
  const reduced = useReducedMotion();

  const [adding, setAdding] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [starting, setStarting] = useState(false);
  const [preview, setPreview] = useState(null);   // { index, page } of the file in the preview
  const [notice, showNotice, hideNotice] = useNotice();
  const runRef = useRef(null);

  const active = isActive(job);
  const finished = Boolean(job) && !active;
  const locked = Boolean(job);
  const jobId = job?.job;

  // --- adding files ----------------------------------------------------------------------
  const addPaths = useCallback(async (paths, how = 'files', prefix = '') => {
    if (!paths?.length) return;
    setAdding(how);
    try {
      const api = await getPy();
      const result = await api.pdf_cad_list(paths, store().recursive);
      if (!result || result.error) throw new Error(result?.error || 'Those files could not be read.');
      const added = store().addFiles(result.files || []);
      const left = result.skipped ? ` ${plural(result.skipped, 'item')} ${result.skipped === 1 ? 'was not a PDF or picture and was' : 'were not PDFs or pictures and were'} left out.` : '';
      const capped = result.capped ? ' Only the first 2,000 files were taken.' : '';
      if (!result.files?.length) showNotice(`${prefix}No PDFs or pictures there.${left}`, 'error');
      else if (!added) showNotice(`${prefix}Those files are already on the list.${left}`);
      else showNotice(`${prefix}Added ${plural(added, 'file')}.${left}${capped}`);
    } catch (error) {
      showNotice(error.message, 'error');
    } finally {
      setAdding(null);
    }
  }, [showNotice]);

  const pickFiles = async () => {
    try {
      const api = await getPy();
      const result = await api.select_cad_files();
      if (result?.error) { showNotice(result.error, 'error'); return; }
      if (result?.length) addPaths(result, 'files');
    } catch (error) { showNotice(error.message, 'error'); }
  };
  const pickFolder = async () => {
    try {
      const api = await getPy();
      const result = await api.select_folder();
      if (result?.error) { showNotice(result.error, 'error'); return; }
      if (result) addPaths([result], 'folder');
    } catch (error) { showNotice(error.message, 'error'); }
  };
  const chooseOutputFolder = async () => {
    try {
      const api = await getPy();
      const result = await api.select_folder();
      if (result?.error) showNotice(result.error, 'error');
      else if (result) store().setOutput({ folder: result });
    } catch (error) { showNotice(error.message, 'error'); }
  };

  // Files dropped anywhere on the window come here while this page is open (see main.py).
  useEffect(() => {
    window.__fileflowDropTarget = ({ paths = [], error } = {}) => {
      setDragging(false);
      if (error) { showNotice(error, 'error'); return; }
      const current = store().job;
      if (isActive(current)) { showNotice('Wait for this conversion to finish, or stop it, then add more files.', 'error'); return; }
      if (current) {
        setPreview(null);
        store().startOver();
        dismissRun(current.job);
        addPaths(paths, 'files', 'Started a new batch. ');
        return;
      }
      addPaths(paths, 'files');
    };
    let depth = 0;
    const hasFiles = (event) => Array.from(event.dataTransfer?.types || []).includes('Files');
    const enter = (event) => { if (hasFiles(event)) { depth += 1; setDragging(true); } };
    const leave = (event) => { if (hasFiles(event)) { depth = Math.max(0, depth - 1); if (!depth) setDragging(false); } };
    const drop = () => { depth = 0; setDragging(false); };
    document.addEventListener('dragenter', enter);
    document.addEventListener('dragleave', leave);
    document.addEventListener('drop', drop);
    return () => {
      delete window.__fileflowDropTarget;
      document.removeEventListener('dragenter', enter);
      document.removeEventListener('dragleave', leave);
      document.removeEventListener('drop', drop);
    };
  }, [addPaths, showNotice]);

  // --- page opens: warm up the helpers and pick up a run that is going or just ended ----------
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const api = await getPy();
        Promise.resolve(api.pdf_cad_warm?.()).catch(() => {});
        const result = await api.pdf_cad_active?.();
        const snapshot = result?.job;
        if (!alive || !snapshot || result.error) return;
        const state = store();
        const show = isActive(snapshot) || (snapshot.job !== state.dismissed && (!state.job || state.job.job === snapshot.job));
        if (!show) return;
        // The list this run was started from is gone after the app window reloads: rebuild it.
        if (!state.files.length) state.setFiles(snapshot.files.map(entryFrom));
        state.setJob(withSteadyEta(state.job, snapshot));
      } catch { /* the page works without it */ }
    })();
    return () => { alive = false; };
  }, []);

  useEffect(() => { pumpInspect(); }, [files, jobId]);

  // --- following a run -----------------------------------------------------------------------
  useEffect(() => {
    if (!jobId || !active) return undefined;
    let alive = true;
    let timer = null;
    let misses = 0;
    const tick = async () => {
      try {
        const current = store().job;
        const since = current?.job === jobId && current.files?.length === current.total ? current.version : undefined;
        const api = await getPy();
        let snapshot = await api.pdf_cad_status(jobId, since);
        if (!alive) return;
        if (!snapshot || snapshot.error) throw new Error(snapshot?.error || 'The conversion stopped answering.');
        misses = 0;
        const latest = store().job;
        // Nothing changed since the last look: skip the redraw.
        if (latest && latest.job === snapshot.job && latest.version === snapshot.version && latest.state === snapshot.state) {
          if (isActive(snapshot)) timer = setTimeout(tick, POLL_MS);
          return;
        }
        let merged = merge(latest, snapshot);
        if (!merged) {
          // The changes cannot be placed (the run shown was swapped meanwhile): ask for everything.
          snapshot = await api.pdf_cad_status(jobId);
          if (!alive) return;
          if (!snapshot || snapshot.error) throw new Error(snapshot?.error || 'The conversion stopped answering.');
          merged = snapshot;
        }
        store().setJob(withSteadyEta(latest, merged));
        if (isActive(snapshot)) timer = setTimeout(tick, POLL_MS);
      } catch (error) {
        if (!alive) return;
        misses += 1;
        const gone = /no longer available/i.test(error.message || '');
        if (!gone) {
          // A busy moment (a big preview, the window waking up): keep asking, a little less often.
          if (misses === 8) showNotice('The conversion is taking a while to answer. It keeps going; this page will catch up.');
          timer = setTimeout(tick, Math.min(5000, POLL_MS * 2 ** Math.min(misses, 4)));
          return;
        }
        const current = store().job;
        if (current) store().setJob({ ...current, state: 'failed', error: error.message, eta: null });
        showNotice(error.message, 'error');
      }
    };
    timer = setTimeout(tick, POLL_MS);
    return () => { alive = false; clearTimeout(timer); };
  }, [jobId, active, showNotice]);

  // --- starting, stopping and starting over --------------------------------------------------
  const totals = useMemo(() => batchTotals(files, info), [files, info]);
  const inspecting = !job && files.some((f) => !info[f.path]);
  const factorBad = scale === 'factor' && !scaleFactorValid(scaleFactor);
  let blocked = '';
  if (!files.length) blocked = 'Add PDFs, scans or photos first.';
  else if (!totals.files) blocked = 'None of these files can be read. Add other files.';
  else if (output.mode === 'folder' && !output.folder) blocked = 'Choose the folder for the DXF files first.';
  else if (factorBad) blocked = 'Enter a number above 0 to multiply the size by.';
  const sample = files.find((f) => !info[f.path]?.error)?.name || 'Plan A.pdf';

  const start = async () => {
    if (blocked || starting || store().job) return;
    setStarting(true);
    hideNotice();
    try {
      const state = store();
      const runnable = state.files.filter((f) => !state.info[f.path]?.error);
      const api = await getPy();
      const snapshot = await api.pdf_cad_start(runnable, buildOptions(state));
      if (!snapshot || snapshot.error) throw new Error(snapshot?.error || 'The conversion could not start.');
      store().setJob(withSteadyEta(null, snapshot));
      // On narrow windows the progress sits under the settings: bring it into view.
      requestAnimationFrame(() => {
        const box = runRef.current?.getBoundingClientRect();
        if (box && box.top > window.innerHeight * 0.6) runRef.current.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
      });
    } catch (error) {
      showNotice(error.message, 'error');
    } finally {
      setStarting(false);
    }
  };

  const stop = async () => {
    const current = store().job;
    if (!current?.job) return;
    try {
      const api = await getPy();
      const result = await api.pdf_cad_cancel(current.job);
      if (result?.error) throw new Error(result.error);
      const latest = store().job;
      if (latest?.state === 'running') store().setJob({ ...latest, state: 'stopping' });
    } catch (error) {
      showNotice(error.message, 'error');
    }
  };

  const startOver = () => {
    const finishedId = store().job?.job;
    setPreview(null);
    store().startOver();
    hideNotice();
    dismissRun(finishedId);
  };

  // Files with pages that made nothing (failed, or not reached because of Stop) can go round again:
  // only those pages, under the names they would have had, so nothing already made is repeated.
  const retryable = useMemo(() => (finished ? job.files.filter((f) => ['failed', 'partial', 'stopped'].includes(f.status)) : []), [finished, job]);
  const retry = () => {
    const byPath = new Map(store().files.map((f) => [norm(f.path), f]));
    let some = 0;
    const entries = retryable.map((f) => {
      const { pages: _old, ...entry } = byPath.get(norm(f.path)) || entryFrom(f);
      const left = pagesLeft(f);
      if (left.length) some += 1;
      return left.length ? { ...entry, pages: left } : entry;
    });
    setPreview(null);
    startOver();
    store().addFiles(entries);
    showNotice(`Put ${plural(entries.length, 'file')} back on the list${some ? ', with only the pages still to convert' : ''}. Press Convert to try again.`);
  };

  const openFolder = async () => {
    try {
      const result = await (await getPy()).open_file(store().job?.output?.folder);
      if (result?.error) showNotice(result.error, 'error');
    } catch (error) { showNotice(error.message, 'error'); }
  };
  const onRowError = useCallback((text) => showNotice(text, 'error'), [showNotice]);
  const openPreview = useCallback((file, page) => setPreview({ index: file.index, page }), []);
  const previewPage = useCallback((page) => setPreview((p) => (p ? { ...p, page } : p)), []);
  const scrollToRun = () => runRef.current?.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });

  const percent = Math.round((job?.progress || 0) * 100);
  // The preview follows the live file, so pages that finish while it is open appear in it.
  const previewFile = preview && job ? job.files[preview.index] : null;

  return (
    <div className="be pc">
      <header className="be-top pc-top">
        <div className="be-top__title">
          <h1>PDF to CAD</h1>
          <p>Turn drawings in PDFs, scans and photos into DXF files, one per page. Your originals are never changed.</p>
        </div>
        {active && (
          <button type="button" className="pc-top__status" onClick={scrollToRun}>
            <Loader2 size={14} className="animate-spin" aria-hidden="true" />
            {job.phase === 'reading' ? `Getting files ready… ${job.filesRead ?? 0} of ${job.total}` : `${percent}%${job.eta != null ? ` · ${formatLeft(job.eta)}` : ''}`}
          </button>
        )}
        <AnimatePresence initial={false}>
          {notice && (
            <motion.div key={notice.id} className={`pc-notice pc-notice--${notice.tone}`} role={notice.tone === 'error' ? 'alert' : 'status'}
              initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}>
              {notice.tone === 'error' ? <TriangleAlert size={16} /> : <CheckCircle2 size={16} />}
              <span>{notice.text}</span>
              <button type="button" className="ui-icon-button" aria-label="Dismiss" onClick={hideNotice}><X size={14} /></button>
            </motion.div>
          )}
        </AnimatePresence>
      </header>


      <p className="sr-only" aria-live="polite">{announcement(job)}</p>

      <div className="pc-grid">
        <CadFilesPanel onAddFiles={pickFiles} onAddFolder={pickFolder} adding={adding} dragging={dragging} locked={locked} finished={finished} />
        <CadSettingsPanel locked={active} finished={finished} totals={totals} inspecting={inspecting} blocked={blocked} sample={sample}
          onChooseFolder={chooseOutputFolder} onStart={start} starting={starting} onStartOver={startOver} />
        <CadRunPanel job={job} onStop={stop} onOpenFolder={openFolder} onRetry={retry} retryCount={retryable.length} onError={onRowError}
          onPreview={openPreview} panelRef={runRef} />
      </div>

      <AnimatePresence>
        {dragging && (
          <motion.div className="be-dropzone" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }}>
            <div className="be-dropzone__card">
              <FolderInput size={34} />
              {active
                ? <><strong>A conversion is running</strong><span>Add more files when it has finished.</span></>
                : <><strong>Drop to add drawings</strong><span>PDFs and pictures. Folders are searched{recursive ? ', subfolders too' : ''}.{finished ? ' This starts a new batch.' : ''}</span></>}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <CadPreview file={previewFile} page={preview?.page || 1} onPage={previewPage} onClose={() => setPreview(null)} onError={onRowError} />
    </div>
  );
}
