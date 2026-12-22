// Bulk PDF Edit: one recipe for many PDFs, or for every matching piece of text inside them.
// Files on the left, the recipe in the middle, the real result on the right. Nothing is
// written until "Run", and then only as new copies in a folder the user picks.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { BookmarkPlus, CheckCircle2, ChevronDown, FolderInput, Layers, ListChecks, Loader2, Play, RotateCcw, Save, Trash2, TriangleAlert, X } from 'lucide-react';
import FilesPanel from '../components/bulk-edit/FilesPanel';
import RecipePanel from '../components/bulk-edit/RecipePanel';
import PreviewPanel from '../components/bulk-edit/PreviewPanel';
import StyleFinder, { findFromStyle } from '../components/bulk-edit/StyleFinder';
import RunPanel from '../components/bulk-edit/RunPanel';
import { engineRecipe, hasChange, plural } from '../components/bulk-edit/bulkUtils';
import { deleteSavedRecipe, recipeIsEmpty, saveRecipe, savedRecipes, useBulkEditStore } from '../store/useBulkEditStore';
import { getPy } from '../utils/pywebview';
import { readImage } from '../components/pdf-editor/pdfEditorUtils';

// The last preview, so coming back from another tool shows it at once (it refreshes quietly).
let lastPreview = null;
// The saved workspace is checked once per app start: files still there, stamp pictures reloaded.
let restored = false;
async function restoreWorkspace(store, showNotice) {
  if (restored) return;
  restored = true;
  const api = await getPy();
  const { files } = store();
  if (files.length) {
    try {
      const result = await api.pdf_bulk_list(files.map((f) => f.path), false);
      if (result && !result.error) {
        const alive = new Set((result.files || []).map((f) => f.path.toLowerCase()));
        const gone = files.filter((f) => !alive.has(f.path.toLowerCase()));
        gone.forEach((f) => store().removeFile(f.path));
        if (gone.length) showNotice(`${plural(gone.length, 'file')} from last time ${gone.length === 1 ? 'is' : 'are'} no longer there and ${gone.length === 1 ? 'was' : 'were'} taken off the list.`, 'error');
      }
    } catch { /* keep the list; the preview will say if a file is missing */ }
  }
  for (const action of store().actions) {
    if (action.kind !== 'stamp' || action.image || !action.preview) continue;
    try {
      const blob = await (await fetch(action.preview)).blob();
      const image = await readImage(new File([blob], action.imageName || 'stamp.png', { type: blob.type || 'image/png' }));
      const result = await api.pdf_bulk_put_image(image.rgba, image.pw, image.ph, action.imageName || image.name);
      if (result?.image) store().updateAction(action.id, { image: result.image });
    } catch { /* the card asks for the picture again */ }
  }
}

const PREVIEW_DELAY = 450;

function useNotice() {
  const [notice, setNotice] = useState(null);
  const timer = useRef(null);
  const show = useCallback((text, tone = 'info') => {
    clearTimeout(timer.current);
    setNotice({ text, tone, id: Date.now() });
    timer.current = setTimeout(() => setNotice(null), tone === 'error' ? 7000 : 4200);
  }, []);
  useEffect(() => () => clearTimeout(timer.current), []);
  return [notice, show, () => setNotice(null)];
}

// Polls a running job until it ends. Results arrive in pieces (since = how many we have).
function useJob() {
  const [job, setJob] = useState(null);
  const timer = useRef(null);
  const stop = () => clearTimeout(timer.current);
  useEffect(() => stop, []);
  const follow = useCallback((first, onDone) => {
    stop();
    let all = [...(first.results || [])];
    setJob({ ...first, allResults: all });
    const tick = async () => {
      try {
        const api = await getPy();
        const status = await api.pdf_bulk_status(first.job, all.length);
        if (!status || status.error) throw new Error(status?.error || 'The run stopped answering.');
        all = [...all, ...(status.results || [])];
        const next = { ...status, allResults: all };
        setJob(next);
        if (status.state === 'running') timer.current = setTimeout(tick, 350);
        else onDone?.(next);
      } catch (error) {
        setJob((current) => (current ? { ...current, state: 'failed', error: error.message } : current));
      }
    };
    timer.current = setTimeout(tick, 250);
  }, []);
  return [job, follow, setJob];
}

function SavedMenu({ onNotice }) {
  const [open, setOpen] = useState(false);
  const [list, setList] = useState(savedRecipes);
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState('');
  const ref = useRef(null);
  const state = useBulkEditStore();
  const empty = recipeIsEmpty(state);
  useEffect(() => {
    if (!open) return undefined;
    const close = (event) => { if (!ref.current?.contains(event.target)) setOpen(false); };
    document.addEventListener('pointerdown', close);
    return () => document.removeEventListener('pointerdown', close);
  }, [open]);
  const doSave = () => {
    const clean = name.trim();
    if (!clean) return;
    setList(saveRecipe(clean, useBulkEditStore.getState()));
    setNaming(false);
    setName('');
    onNotice(`Saved the recipe “${clean}”.`);
  };
  return (
    <div className="be-menu" ref={ref}>
      <button type="button" className="ui-button ui-button--sm ui-button--ghost" onClick={() => { setOpen(!open); setList(savedRecipes()); }} aria-expanded={open}>
        <Layers size={15} /> Recipes <ChevronDown size={14} className={`be-menu__chev${open ? ' is-open' : ''}`} />
      </button>
      <AnimatePresence>
        {open && (
          <motion.div className="be-menu__list be-menu__list--right be-saved" initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.16 }}>
            {naming ? (
              <div className="be-saved__name">
                <input className="be-input" autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="Name, e.g. Monthly reports"
                  onKeyDown={(e) => { if (e.key === 'Enter') doSave(); if (e.key === 'Escape') setNaming(false); }} />
                <button type="button" className="ui-button ui-button--sm ui-button--gold" onClick={doSave} disabled={!name.trim()}><Save size={14} /> Save</button>
              </div>
            ) : (
              <button type="button" className="be-menu__item" style={{ '--c': '#f7c51e' }} onClick={() => setNaming(true)} disabled={empty}>
                <span className="be-menu__icon"><BookmarkPlus size={16} /></span>
                <span><strong>Save this recipe</strong><em>{empty ? 'Add a rule or step first' : 'Use it again next time'}</em></span>
              </button>
            )}
            {list.length > 0 && <div className="be-saved__title">Saved on this PC</div>}
            {list.map((recipe) => (
              <div key={recipe.name} className="be-saved__row">
                <button type="button" className="be-saved__load" onClick={() => { useBulkEditStore.getState().loadRecipe(recipe); setOpen(false); onNotice(`Loaded “${recipe.name}”.`); }}>
                  <strong>{recipe.name}</strong>
                  <em>{plural(recipe.rules?.length || 0, 'rule')}, {plural(recipe.actions?.length || 0, 'step')}</em>
                </button>
                <button type="button" className="ui-icon-button be-danger" title="Delete this saved recipe" onClick={() => setList(deleteSavedRecipe(recipe.name))}><Trash2 size={14} /></button>
              </div>
            ))}
            {!empty && (
              <button type="button" className="be-menu__item be-menu__item--quiet" style={{ '--c': '#f87171' }} onClick={() => { useBulkEditStore.getState().clearRecipe(); setOpen(false); }}>
                <span className="be-menu__icon"><RotateCcw size={15} /></span><span><strong>Start a new recipe</strong></span>
              </button>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export default function BulkEdit() {
  const files = useBulkEditStore((s) => s.files);
  const selected = useBulkEditStore((s) => s.selected);
  const rules = useBulkEditStore((s) => s.rules);
  const actions = useBulkEditStore((s) => s.actions);
  const overlap = useBulkEditStore((s) => s.overlap);
  const recursive = useBulkEditStore((s) => s.recursive);
  const scan = useBulkEditStore((s) => s.scan);
  const inventory = useBulkEditStore((s) => s.inventory);
  const store = useBulkEditStore.getState;

  const [adding, setAdding] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [preview, setPreviewState] = useState(() => (lastPreview?.key?.startsWith(`${useBulkEditStore.getState().selected}|`) ? lastPreview : null));
  const setPreview = useCallback((value) => { lastPreview = value; setPreviewState(value); }, []);
  const [previewError, setPreviewError] = useState('');
  const [previewLoading, setPreviewLoading] = useState(false);
  // First page of the file on the right (kept while a new preview loads), for placing stamps.
  const pagePictureRef = useRef(null);
  if (preview?.before) pagePictureRef.current = preview.before;
  const pagePicture = files.length ? pagePictureRef.current : null;
  const [stylesOpen, setStylesOpen] = useState(false);
  const [stylesLoading, setStylesLoading] = useState(false);
  const [runOpen, setRunOpen] = useState(false);
  const [notice, showNotice, hideNotice] = useNotice();
  const [scanJob, followScan, setScanJob] = useJob();
  const [runJob, followRun, setRunJob] = useJob();

  const recipe = useMemo(() => engineRecipe({ rules, actions, overlap }), [rules, actions, overlap]);
  const recipeKey = useMemo(() => JSON.stringify(recipe), [recipe]);
  const lastApplied = useBulkEditStore((s) => s.lastApplied);
  const previewKey = useMemo(() => JSON.stringify(engineRecipe({ rules, actions, overlap }, lastApplied)), [rules, actions, overlap, lastApplied]);
  const empty = !recipe.rules.length && !recipe.actions.length;
  const activeRules = rules.filter((r) => !r.off);
  const appliedCount = activeRules.filter((r) => r.applied && hasChange(r)).length;
  const unappliedCount = activeRules.length - appliedCount;

  // --- adding files -----------------------------------------------------------------
  const addPaths = useCallback(async (paths, how = null) => {
    if (!paths?.length) return;
    setAdding(how || 'files');
    try {
      const api = await getPy();
      const result = await api.pdf_bulk_list(paths, store().recursive);
      if (!result || result.error) throw new Error(result?.error || 'Those files could not be read.');
      const added = store().addFiles(result.files);
      if (!result.files.length) showNotice('No PDF files there.', 'error');
      else if (!added) showNotice('Those PDFs are already in the list.');
      else showNotice(`Added ${plural(added, 'PDF')}${result.capped ? ' (the first 5,000)' : ''}.`);
    } catch (error) {
      showNotice(error.message, 'error');
    } finally {
      setAdding(null);
    }
  }, [showNotice, store]);

  const pickFiles = async () => {
    const api = await getPy();
    const result = await api.select_pdf_files();
    if (result?.error) { showNotice(result.error, 'error'); return; }
    if (result?.length) addPaths(result, 'files');
  };
  const pickFolder = async () => {
    const api = await getPy();
    const result = await api.select_folder();
    if (result?.error) { showNotice(result.error, 'error'); return; }
    if (result) addPaths([result], 'folder');
  };

  // Files dropped anywhere on the window come here while this page is open (see main.py).
  useEffect(() => {
    window.__fileflowDropTarget = ({ paths = [], error } = {}) => {
      setDragging(false);
      if (error) { showNotice(error, 'error'); return; }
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

  // --- text styles (for the rule builder) --------------------------------------------
  const loadInventory = useCallback(async () => {
    const list = store().files;
    if (!list.length) return;
    setStylesLoading(true);
    try {
      const api = await getPy();
      // The selected file first, so its styles are always included.
      const chosen = [store().selected, ...list.map((f) => f.path).filter((p) => p !== store().selected)].filter(Boolean);
      const result = await api.pdf_bulk_inventory(chosen);
      if (!result || result.error) throw new Error(result?.error || 'The text styles could not be read.');
      store().setInventory(result);
    } catch (error) {
      showNotice(error.message, 'error');
    } finally {
      setStylesLoading(false);
    }
  }, [showNotice, store]);

  useEffect(() => { if (files.length && !inventory && !stylesLoading) loadInventory(); }, [files.length, inventory]); // eslint-disable-line react-hooks/exhaustive-deps

  const pickStyle = (style, template) => {
    const id = store().addRule(template);
    store().updateRule(id, (rule) => {
      const act = { ...rule.act };
      return { ...rule, find: { ...rule.find, lines: 'any', bold: null, ...findFromStyle(style) }, act, title: `${style.font} ${style.size} pt${style.bold ? ' bold' : ''}` };
    });
    setStylesOpen(false);
    showNotice('Added a rule for that style. Check the preview on the right.');
  };

  // --- live preview -------------------------------------------------------------------
  const previewSeq = useRef(0);
  const refreshPreview = useCallback(async () => {
    const path = store().selected;
    if (!path) { setPreview(null); return; }
    const token = ++previewSeq.current;
    setPreviewLoading(true);
    try {
      const api = await getPy();
      // Page 1 gives the page count and the summary; the panel then loads each page as it scrolls into view.
      const result = await api.pdf_bulk_preview(path, JSON.parse(previewKey), 0, 1.1);
      if (token !== previewSeq.current) return;
      if (!result || result.error) {
        setPreviewError(result?.error || 'The preview could not be made.');
        // Keep the old pictures; just say what is wrong.
        return;
      }
      setPreviewError('');
      setPreview({ ...result, key: `${path}|${previewKey}` });
    } catch (error) {
      if (token === previewSeq.current) setPreviewError(error.message);
    } finally {
      if (token === previewSeq.current) setPreviewLoading(false);
    }
  }, [previewKey, store]);

  useEffect(() => {
    const timer = setTimeout(refreshPreview, PREVIEW_DELAY);
    return () => clearTimeout(timer);
  }, [refreshPreview, selected]);

  // Live progress of the preview's engine run (finding, then applying), polled while it works.
  const [progress, setProgress] = useState(null);
  useEffect(() => {
    if (!previewLoading) { setProgress(null); return undefined; }
    let alive = true;
    const tick = async () => {
      try {
        const api = await getPy();
        const status = await api.pdf_bulk_preview_status?.();
        if (alive && status && status.busy) setProgress({ phase: status.phase, done: status.done, total: status.total });
      } catch { /* the bar is a nicety */ }
    };
    const timer = setInterval(tick, 200);
    tick();
    return () => { alive = false; clearInterval(timer); };
  }, [previewLoading]);

  // One page of the scrolling preview (same engine run, cached, so only the first page waits).
  const loadPage = useCallback(async (index) => {
    const path = store().selected;
    if (!path) return null;
    const api = await getPy();
    const result = await api.pdf_bulk_preview(path, JSON.parse(previewKey), index, 1.1);
    if (!result || result.error) throw new Error(result?.error || 'This page could not be shown.');
    return result;
  }, [previewKey, store]);

  // Another file picked: clear the old preview (not on the first draw, which keeps the last one).
  const shownFile = useRef(selected);
  useEffect(() => {
    if (shownFile.current === selected) return;
    shownFile.current = selected;
    setPreview(null); setPreviewError('');
  }, [selected]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { restoreWorkspace(store, showNotice); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // --- check all files (no writing) ----------------------------------------------------
  const scanning = scanJob?.state === 'running';
  const checkAll = async () => {
    if (!files.length || scanning) return;
    try {
      const api = await getPy();
      const first = await api.pdf_bulk_start('scan', files, recipe, null);
      if (!first || first.error) throw new Error(first?.error || 'The check could not start.');
      store().setScan(null);
      followScan(first, (done) => {
        const results = {};
        const perRule = [];
        for (const result of done.allResults) {
          results[result.path] = result;
          (result.perRule || []).forEach((n, i) => { perRule[i] = (perRule[i] || 0) + n; });
        }
        store().setScan({ results, totals: done.totals, perRule, state: done.state, key: recipeKey });
        const t = done.totals;
        showNotice(`${plural(t.changed, 'file')} will change, ${t.unchanged} unchanged${t.failed ? `, ${t.failed} can't be edited` : ''}.`, t.failed ? 'error' : 'info');
        setTimeout(() => setScanJob(null), 600);
      });
    } catch (error) {
      showNotice(error.message, 'error');
    }
  };

  // --- run ---------------------------------------------------------------------------------
  const openRun = () => {
    if (!files.length) { showNotice('Add some PDFs first.', 'error'); return; }
    if (empty) { showNotice('Add a rule or a page step first.', 'error'); return; }
    if (!appliedCount && !actions.some((a) => !a.off)) {
      showNotice('Nothing is applied yet. Open a rule, choose the change and press Apply change first.', 'error');
      return;
    }
    const out = store().output;
    if (!out.folder && files[0]) store().setOutput({ folder: `${files[0].root || files[0].folder}${(files[0].root || files[0].folder).includes('/') ? '/' : '\\'}Edited PDFs` });
    setRunJob(null);
    setRunOpen(true);
  };
  const chooseFolder = async () => {
    const api = await getPy();
    const result = await api.select_folder();
    if (result?.error) showNotice(result.error, 'error');
    else if (result) store().setOutput({ folder: result });
  };
  const startRun = async () => {
    try {
      const api = await getPy();
      const first = await api.pdf_bulk_start('run', files, recipe, store().output);
      if (!first || first.error) throw new Error(first?.error || 'The run could not start.');
      followRun(first);
    } catch (error) {
      showNotice(error.message, 'error');
    }
  };
  const cancel = async (job) => { if (job?.job) (await getPy()).pdf_bulk_cancel(job.job); };

  const scanFresh = scan && scan.key === recipeKey ? scan : null;
  const scanTotals = scanFresh ? { perRule: scanFresh.perRule } : null;

  return (
    <div className="be">
      <header className="be-top">
        <div className="be-top__title">
          <h1>Bulk PDF Edit</h1>
          <p>Change many PDFs at once, or every matching piece of text inside them. Originals are never changed.</p>
        </div>
        <div className="be-top__actions">
          <SavedMenu onNotice={showNotice} />
          <button type="button" className="ui-button ui-button--sm" onClick={checkAll} disabled={!files.length || empty || scanning}
            title="Count what changes in every file, without saving anything">
            {scanning ? <Loader2 size={15} className="animate-spin" /> : <ListChecks size={15} />}
            {scanning ? `Checking ${scanJob.done}/${scanJob.total}…` : 'Check all files'}
          </button>
          <button type="button" className="ui-button ui-button--gold be-run-btn" onClick={openRun} disabled={!files.length || empty}>
            <Play size={15} /> {files.length ? `Run on ${plural(files.length, 'file')}` : 'Run'}
          </button>
        </div>
      </header>

      <AnimatePresence>
        {scanFresh && (
          <motion.div className="be-scanbar" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }}>
            <CheckCircle2 size={15} />
            <span>
              Checked {plural(Object.keys(scanFresh.results).length, 'file')}: <strong>{scanFresh.totals.changed}</strong> will change ({plural(scanFresh.totals.matches, 'match', 'matches')}),
              {' '}{scanFresh.totals.unchanged} unchanged{scanFresh.totals.failed ? <>, <strong className="be-bad">{scanFresh.totals.failed} can't be edited</strong></> : null}
              {scanFresh.totals.skipped ? <>, {scanFresh.totals.skipped} pieces left unchanged to avoid overlaps</> : null}.
            </span>
            <button type="button" className="ui-icon-button" aria-label="Hide" onClick={() => store().setScan(null)}><X size={14} /></button>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="be-grid">
        <FilesPanel onAddFiles={pickFiles} onAddFolder={pickFolder} adding={adding} dragging={dragging} />
        <RecipePanel progress={previewLoading ? (progress || { phase: 'find', done: 0, total: 0 }) : null} report={preview?.report} scanTotals={scanTotals} onOpenStyles={() => { setStylesOpen(true); if (!inventory) loadInventory(); }}
          onError={(text) => showNotice(text, 'error')} filesCount={files.length} pagePicture={pagePicture} />
        <PreviewPanel progress={previewLoading ? progress : null} preview={preview} loading={previewLoading} error={previewError} onRescan={refreshPreview} loadPage={loadPage} />
      </div>

      <AnimatePresence>
        {dragging && (
          <motion.div className="be-dropzone" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }}>
            <div className="be-dropzone__card"><FolderInput size={34} /><strong>Drop to add PDFs</strong><span>Folders are searched for PDFs{recursive ? ', subfolders too' : ''}.</span></div>
          </motion.div>
        )}
      </AnimatePresence>

      <StyleFinder open={stylesOpen} onClose={() => setStylesOpen(false)} inventory={inventory} loading={stylesLoading} onReload={loadInventory} onPick={pickStyle} />
      <RunPanel unapplied={unappliedCount} open={runOpen} onClose={() => { setRunOpen(false); setRunJob(null); }} job={runJob} onStart={startRun} onCancel={() => cancel(runJob)}
        onChooseFolder={chooseFolder} filesCount={files.length} sample={files[0]?.name} />

      <AnimatePresence>
        {notice && (
          <motion.div key={notice.id} className={`pe-notice pe-notice--${notice.tone} be-notice`} role="status"
            initial={{ opacity: 0, y: 14, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 10 }} transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }}>
            {notice.tone === 'error' ? <TriangleAlert size={16} /> : <CheckCircle2 size={16} />}
            <span>{notice.text}</span>
            <button type="button" className="ui-icon-button" aria-label="Dismiss" onClick={hideNotice}><X size={14} /></button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
