// PDF Editor: edit what is already in the PDF (text, pictures, shapes), add text, images,
// boxes, white-out and highlights, and rotate, reorder, add or delete pages. Nothing changes on disk until Save, which
// writes a new PDF through the Python engine (pypdfium2).
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  CheckCircle2, FileText, FolderOpen, Loader2, Maximize, Redo2, Save, ShieldAlert, TriangleAlert, Undo2, X, ZoomIn, ZoomOut,
  Type, ImagePlus, Highlighter, RotateCw, Square, Eraser, PencilLine,
} from 'lucide-react';
import Modal from '../components/common/Modal';
import EditorPage from '../components/pdf-editor/EditorPage';
import PageRail from '../components/pdf-editor/PageRail';
import PropsPanel from '../components/pdf-editor/PropsPanel';
import { TOOL_GROUPS, TOOL_INFO } from '../components/pdf-editor/tools';
import { centredItem, clamp, forgetPictures, registerSession, formatBytes, isSideways, readImage, unrotate } from '../components/pdf-editor/pdfEditorUtils';
import { buildEdits, countChanges, parseExistingKey, usePdfEditorStore } from '../store/usePdfEditorStore';
import { getPy } from '../utils/pywebview';

const ZOOM_STEPS = [0.5, 0.67, 0.8, 1, 1.25, 1.5, 1.75, 2, 2.5, 3];
const PAGE_GAP = 28;
const NO_ITEMS = [];
const NEAR_PAGES = 6;   // Pages further than this from the one in view are drawn as plain sheets.   // Same empty list every time, so pages without changes skip re-drawing.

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

function EmptyState({ onOpen, opening }) {
  const features = [
    { icon: PencilLine, label: 'Edit the PDF\'s own text', color: '#b79cff' },
    { icon: Type, label: 'Add text', color: '#f7c51e' },
    { icon: ImagePlus, label: 'Images & signatures', color: '#34d399' },
    { icon: Square, label: 'Boxes & circles', color: '#60a5fa' },
    { icon: Eraser, label: 'White-out', color: '#e5e7eb' },
    { icon: Highlighter, label: 'Highlight & mark up', color: '#fde047' },
    { icon: RotateCw, label: 'Rotate, reorder, delete pages', color: '#f472b6' },
  ];
  return (
    <motion.div className="pe-empty" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}>
      <div className="pe-empty__card">
        <div className="pe-empty__glow" aria-hidden="true" />
        <span className="pe-empty__icon"><FileText size={30} /></span>
        <h2>Edit a PDF</h2>
        <p>Open a PDF to change what is already in it, like a Word document: click any text, picture or shape to move, restyle, retype or delete it. You can also add your own text, pictures, shapes and highlights, and fix its pages. Your original file is not changed until you save.</p>
        <button type="button" className="ui-button ui-button--gold pe-empty__open" onClick={onOpen} disabled={opening}>
          {opening ? <Loader2 size={17} className="animate-spin" /> : <FolderOpen size={17} />} {opening ? 'Opening…' : 'Open a PDF'}
        </button>
        <ul className="pe-empty__features">
          {features.map((feature) => (
            <li key={feature.label} style={{ '--chip': feature.color }}><feature.icon size={15} /> {feature.label}</li>
          ))}
        </ul>
      </div>
    </motion.div>
  );
}

export default function PdfEditor() {
  const doc = usePdfEditorStore((s) => s.doc);
  const pages = usePdfEditorStore((s) => s.pages);
  const items = usePdfEditorStore((s) => s.items);
  const existing = usePdfEditorStore((s) => s.existing);
  const tool = usePdfEditorStore((s) => s.tool);
  const dirty = usePdfEditorStore((s) => s.dirty);
  const canUndo = usePdfEditorStore((s) => s.past.length > 0);
  const canRedo = usePdfEditorStore((s) => s.future.length > 0);
  const lastSaved = usePdfEditorStore((s) => s.lastSaved);
  const store = usePdfEditorStore.getState;

  const [opening, setOpening] = useState(false);
  const [saving, setSaving] = useState(false);
  const [confirm, setConfirm] = useState(null);       // { title, text, action, actionLabel }
  const [zoomMode, setZoomMode] = useState('fit');
  const [fitZoom, setFitZoom] = useState(null);   // Known before any page picture is asked for.
  const [activeKey, setActiveKey] = useState(null);
  const [editingId, setEditingId] = useState(null);
  const [notice, showNotice, hideNotice] = useNotice();
  const canvas = useRef(null);
  const fileInput = useRef(null);
  const imageTarget = useRef(null);

  const zoom = zoomMode === 'fit' ? fitZoom : zoomMode;

  // Fit the widest page to the window width (before the first paint, so pictures load once).
  useLayoutEffect(() => {
    const el = canvas.current;
    if (!el || !pages.length) return undefined;
    const widest = Math.max(...pages.map((page) => (isSideways(page) ? page.height : page.width)));
    const update = () => setFitZoom(clamp((el.clientWidth - 72) / widest, 0.3, 2.2));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, [pages, doc]);

  // Which page is in view (for the page list). Checked at most once per frame.
  useEffect(() => {
    const el = canvas.current;
    if (!el) return undefined;
    let frame = 0;
    const update = () => {
      frame = 0;
      const line = el.scrollTop + el.clientHeight * 0.3;
      const slots = el.querySelectorAll('[data-page-key]');
      let low = 0;
      let high = slots.length - 1;
      let best = 0;
      while (low <= high) {   // Pages are in order, so a binary search finds it quickly.
        const mid = (low + high) >> 1;
        if (slots[mid].offsetTop <= line) { best = mid; low = mid + 1; } else high = mid - 1;
      }
      const key = slots[best]?.dataset.pageKey || null;
      setActiveKey((current) => (current === key ? current : key));
    };
    const onScroll = () => { if (!frame) frame = requestAnimationFrame(update); };
    update();
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => { el.removeEventListener('scroll', onScroll); cancelAnimationFrame(frame); };
  }, [pages, zoom]);

  const jumpTo = useCallback((key) => {
    const slot = canvas.current?.querySelector(`[data-page-key="${CSS.escape(key)}"]`);
    // Jump straight there: gliding past every page in between would load all of them.
    const el = canvas.current;
    if (slot && el) el.scrollTo({ top: slot.offsetTop - 20, behavior: 'auto' });
  }, []);

  const guard = (action, title = 'Discard your changes?') => {
    if (!store().dirty) { action(); return; }
    setConfirm({ title, text: 'You have changes that are not saved yet. If you continue, they will be lost.', actionLabel: 'Discard changes', action });
  };

  const openPdf = async () => {
    setOpening(true);
    try {
      const api = await getPy();
      const path = await api.select_pdf_file();
      if (!path) return;
      if (path.error) throw new Error(path.error);
      const result = await api.pdf_editor_open(path);
      if (!result || result.error) throw new Error(result?.error || 'This PDF could not be opened.');
      const previous = store().doc;
      if (previous) { forgetPictures(previous.session); api.pdf_editor_close(previous.session); }
      registerSession(result.session, result.pageUrl);
      store().load(result);
      setZoomMode('fit');
      setEditingId(null);
      canvas.current?.scrollTo({ top: 0 });
    } catch (error) {
      showNotice(error.message, 'error');
    } finally {
      setOpening(false);
    }
  };

  const closePdf = async () => {
    const current = store().doc;
    store().reset();
    if (current) {
      forgetPictures(current.session);
      (await getPy()).pdf_editor_close(current.session);
    }
  };

  const save = async () => {
    const state = store();
    if (!state.doc || saving) return;
    setSaving(true);
    try {
      const api = await getPy();
      const base = state.doc.name.replace(/\.pdf$/i, '');
      const target = await api.select_pdf_save_path(state.doc.path, `${base} (edited).pdf`);
      if (!target) return;
      if (target.error) throw new Error(target.error);
      const result = await api.pdf_editor_save(state.doc.session, buildEdits(state), target);
      if (!result || result.error) throw new Error(result?.error || 'The PDF could not be saved.');
      store().markSaved(result);
    } catch (error) {
      showNotice(error.message, 'error');
    } finally {
      setSaving(false);
    }
  };

  const pickImageAt = useCallback((page, point) => {
    imageTarget.current = { page, point };
    fileInput.current?.click();
  }, []);

  const onImageChosen = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    const target = imageTarget.current;
    if (!file || !target) return;
    try {
      const image = await readImage(file);
      const { page, point } = target;
      const turn = page.rotate || 0;
      const sideways = isSideways(page);
      const roomW = (sideways ? page.height : page.width) * 0.8;
      const roomH = (sideways ? page.width : page.height) * 0.8;
      let w = Math.min(220, image.pw * 0.75, roomW);
      let h = w * (image.ph / image.pw);
      if (h > roomH) { h = roomH; w = h * (image.pw / image.ph); }
      store().addItem({
        page: page.key, type: 'image', ...centredItem(point, w, h, turn), turn,
        pw: image.pw, ph: image.ph, rgba: image.rgba, preview: image.preview, name: image.name,
      });
      store().setTool('select');
    } catch (error) {
      showNotice(error.message, 'error');
    }
  };

  // Keyboard shortcuts.
  useEffect(() => {
    const onKey = (event) => {
      if (!store().doc) return;
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName) || event.target.isContentEditable;
      const ctrl = event.ctrlKey || event.metaKey;
      const key = event.key.toLowerCase();
      if (ctrl && key === 's') { event.preventDefault(); save(); return; }
      if (typing) return;
      if (ctrl && key === 'z' && !event.shiftKey) { event.preventDefault(); store().undo(); return; }
      if (ctrl && (key === 'y' || (key === 'z' && event.shiftKey))) { event.preventDefault(); store().redo(); return; }
      const existingSel = parseExistingKey(store().selectedId);
      if (existingSel) {
        const { editExisting } = store();
        if (event.key === 'Delete' || event.key === 'Backspace') {
          event.preventDefault();
          editExisting(existingSel.page, existingSel.id, (change) => ({ ...change, delete: true }));
          store().select(null);
          return;
        }
        if (event.key === 'Enter') { event.preventDefault(); setEditingId(store().selectedId); return; }
        if (event.key === 'Escape') { store().select(null); return; }
        if (event.key.startsWith('Arrow')) {
          event.preventDefault();
          const step = event.shiftKey ? 10 : 1;
          const turned = store().pages.find((page) => page.key === existingSel.page)?.rotate || 0;
          const [dx, dy] = unrotate(
            event.key === 'ArrowLeft' ? -step : event.key === 'ArrowRight' ? step : 0,
            event.key === 'ArrowUp' ? -step : event.key === 'ArrowDown' ? step : 0, turned);
          editExisting(existingSel.page, existingSel.id, (change) => (change.box
            ? { ...change, box: [change.box[0] + dx, change.box[1] + dy, change.box[2], change.box[3]] }
            : { ...change, dx: (change.dx || 0) + dx, dy: (change.dy || 0) + dy }));
          return;
        }
      }
      const selected = store().items.find((item) => item.id === store().selectedId);
      if (ctrl && key === 'd' && selected) { event.preventDefault(); store().duplicateItem(selected.id); return; }
      if ((event.key === 'Delete' || event.key === 'Backspace') && selected) { event.preventDefault(); store().removeItem(selected.id); return; }
      if (event.key === 'Escape') { store().select(null); store().setTool('select'); return; }
      if (selected && event.key.startsWith('Arrow')) {
        event.preventDefault();
        const step = event.shiftKey ? 10 : 1;
        const turned = store().pages.find((page) => page.key === selected.page)?.rotate || 0;
        const [dx, dy] = unrotate(
          event.key === 'ArrowLeft' ? -step : event.key === 'ArrowRight' ? step : 0,
          event.key === 'ArrowUp' ? -step : event.key === 'ArrowDown' ? step : 0, turned);
        if (selected.rects) store().updateItem(selected.id, { rects: selected.rects.map(([x, y, w, h]) => [x + dx, y + dy, w, h]) });
        else store().updateItem(selected.id, { x: selected.x + dx, y: selected.y + dy });
        return;
      }
      if (!ctrl && !event.altKey) {
        const match = Object.entries(TOOL_INFO).find(([, info]) => info.key === key);
        if (match) store().setTool(match[0]);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const activeIndex = Math.max(0, pages.findIndex((page) => page.key === activeKey));

  const itemsByPage = useMemo(() => {
    const map = new Map();
    for (const item of items) {
      if (!map.has(item.page)) map.set(item.page, []);
      map.get(item.page).push(item);
    }
    return map;
  }, [items]);

  const zoomBy = (direction) => {
    const current = zoom;
    const next = direction > 0 ? ZOOM_STEPS.find((step) => step > current + 0.01) : [...ZOOM_STEPS].reverse().find((step) => step < current - 0.01);
    if (next) setZoomMode(next);
  };

  if (!doc) {
    return (
      <div className="pe pe--empty">
        <EmptyState onOpen={openPdf} opening={opening} />
        <Notice notice={notice} onClose={hideNotice} />
      </div>
    );
  }

  const changeCount = countChanges({ items, existing });
  return (
    <div className="pe">
      <header className="pe-bar">
        <div className="pe-bar__file">
          <span className="pe-bar__file-icon"><FileText size={18} /></span>
          <div className="pe-bar__file-text">
            <strong title={doc.path}>{doc.name}</strong>
            <span>{pages.length} page{pages.length === 1 ? '' : 's'} · {formatBytes(doc.bytes)}{dirty ? ` · ${changeCount} change${changeCount === 1 ? '' : 's'} not saved` : ''}</span>
          </div>
          <button type="button" className="ui-icon-button" title="Open another PDF" onClick={() => guard(openPdf, 'Open another PDF?')}><FolderOpen size={17} /></button>
          <button type="button" className="ui-icon-button" title="Close this PDF" onClick={() => guard(closePdf, 'Close this PDF?')}><X size={17} /></button>
        </div>

        <div className="pe-tools" role="toolbar" aria-label="Editing tools">
          {TOOL_GROUPS.map((group, index) => (
            <div className="pe-tools__group" key={index}>
              {group.map((key) => {
                const info = TOOL_INFO[key];
                return (
                  <button key={key} type="button" className={`pe-tool${tool === key ? ' is-active' : ''}`} style={{ '--tool': info.color }}
                    onClick={() => store().setTool(key)} title={`${info.label} (${info.key.toUpperCase()})`} aria-pressed={tool === key}>
                    <info.icon size={17} />
                    <span className="pe-tool__label">{info.label}</span>
                  </button>
                );
              })}
            </div>
          ))}
        </div>

        <div className="pe-bar__actions">
          <div className="pe-history">
            <button type="button" className="ui-icon-button" onClick={() => store().undo()} disabled={!canUndo} title="Undo (Ctrl Z)"><Undo2 size={17} /></button>
            <button type="button" className="ui-icon-button" onClick={() => store().redo()} disabled={!canRedo} title="Redo (Ctrl Y)"><Redo2 size={17} /></button>
          </div>
          <div className="pe-zoom">
            <button type="button" className="ui-icon-button" onClick={() => zoomBy(-1)} title="Zoom out"><ZoomOut size={16} /></button>
            <button type="button" className={`pe-zoom__value${zoomMode === 'fit' ? ' is-fit' : ''}`} onClick={() => setZoomMode('fit')} title="Fit to width">
              {zoomMode === 'fit' ? <><Maximize size={13} /> Fit</> : `${Math.round(zoom * 100)}%`}
            </button>
            <button type="button" className="ui-icon-button" onClick={() => zoomBy(1)} title="Zoom in"><ZoomIn size={16} /></button>
          </div>
          <button type="button" className="ui-button ui-button--gold pe-save" onClick={save} disabled={saving}>
            {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />} {saving ? 'Saving…' : 'Save as…'}
          </button>
        </div>
      </header>

      <AnimatePresence>
        {(doc.signed || doc.hasForm) && (
          <motion.div className="pe-banners" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }}>
            {doc.signed && <p className="pe-banner pe-banner--warn"><ShieldAlert size={15} /> This PDF is digitally signed. Saving any change makes the existing signature invalid.</p>}
            {doc.hasForm && <p className="pe-banner"><TriangleAlert size={15} /> This PDF has form fields. They are kept as they are; filling them in here comes later.</p>}
          </motion.div>
        )}
      </AnimatePresence>

      <div className="pe-body">
        <PageRail session={doc.session} pages={pages} activeKey={activeKey} onJump={jumpTo} />
        <main className={`pe-canvas is-tool-${tool}`} ref={canvas}>
          <div className="pe-canvas__pages" style={{ gap: PAGE_GAP }}>
            {zoom && pages.map((page, index) => (Math.abs(index - activeIndex) <= NEAR_PAGES
              ? (
                <EditorPage key={page.key} page={page} number={index + 1} zoom={zoom} session={doc.session}
                  items={itemsByPage.get(page.key) || NO_ITEMS} tool={tool}
                  onPickImage={pickImageAt} onNotice={showNotice} editingId={editingId} setEditingId={setEditingId} />
              )
              : <FarPage key={page.key} page={page} number={index + 1} zoom={zoom} />))}
          </div>
        </main>
        <PropsPanel editingKey={parseExistingKey(editingId) ? editingId : null} onEditText={setEditingId} />
      </div>

      <input ref={fileInput} type="file" accept="image/png,image/jpeg,image/gif,image/webp,image/bmp" hidden onChange={onImageChosen} />

      <AnimatePresence>
        {lastSaved && !dirty && (
          <motion.div className="pe-saved" initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 12 }} transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }}>
            <CheckCircle2 size={18} />
            <span>Saved <strong>{lastSaved.path.split(/[\\/]/).pop()}</strong> ({lastSaved.pages} pages, {formatBytes(lastSaved.bytes)})</span>
            <button type="button" className="ui-button ui-button--sm" onClick={async () => (await getPy()).open_file(lastSaved.path)}>Open</button>
            <button type="button" className="ui-button ui-button--sm ui-button--ghost" onClick={async () => (await getPy()).show_in_explorer(lastSaved.path)}>Show in folder</button>
            <button type="button" className="ui-icon-button" aria-label="Dismiss" onClick={() => store().markSaved(null)}><X size={15} /></button>
          </motion.div>
        )}
      </AnimatePresence>

      <Notice notice={notice} onClose={hideNotice} />

      <Modal isOpen={Boolean(confirm)} onClose={() => setConfirm(null)} title={confirm?.title}>
        <p>{confirm?.text}</p>
        <div className="ui-modal__actions">
          <button type="button" className="ui-button" onClick={() => setConfirm(null)}>Keep editing</button>
          <button type="button" className="ui-button ui-button--danger" onClick={() => { const action = confirm.action; setConfirm(null); action(); }}>{confirm?.actionLabel}</button>
        </div>
      </Modal>
    </div>
  );
}

// A page far from the view: just a blank sheet of the right size (cheap with hundreds of pages).
const FarPage = React.memo(function FarPage({ page, number, zoom }) {
  const sideways = isSideways(page);
  return (
    <div className="pe-slot pe-slot--far" data-page-key={page.key}
      style={{ width: (sideways ? page.height : page.width) * zoom, height: (sideways ? page.width : page.height) * zoom }}>
      <span className="pe-slot__number">{number}</span>
    </div>
  );
});

function Notice({ notice, onClose }) {
  return (
    <AnimatePresence>
      {notice && (
        <motion.div key={notice.id} className={`pe-notice pe-notice--${notice.tone}`} role="status"
          initial={{ opacity: 0, y: 14, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 10 }} transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }}>
          {notice.tone === 'error' ? <TriangleAlert size={16} /> : <CheckCircle2 size={16} />}
          <span>{notice.text}</span>
          <button type="button" className="ui-icon-button" aria-label="Dismiss" onClick={onClose}><X size={14} /></button>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
