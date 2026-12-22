// Result preview: the original page next to the DXF FileFlow made from it, so a conversion can be
// checked without opening a CAD program. Zoom (wheel, buttons, + and - keys) and pan (drag) move
// both sides together. The DXF comes from our own renderer as SVG and is shown through an <img>,
// so nothing in it can run.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle, ChevronLeft, ChevronRight, ExternalLink, FolderOpen, Loader2, Maximize2, ZoomIn, ZoomOut,
} from 'lucide-react';
import Modal from '../common/Modal';
import PillTabs from '../common/PillTabs';
import { getPy } from '../../utils/pywebview';
import { baseName, plural } from './cadUtils';

const MIN_ZOOM = 0.5;
const MAX_ZOOM = 40;
const FIT = { z: 1, x: 0, y: 0 };
const VIEWS = [
  { key: 'both', label: 'Both' },
  { key: 'original', label: 'Original' },
  { key: 'dxf', label: 'DXF' },
];

// Pictures already made, newest last. DXF pictures are object URLs, freed when they fall out.
const cache = new Map();
const CACHE_SIZE = 40;
function remember(key, value) {
  cache.delete(key);
  cache.set(key, value);
  while (cache.size > CACHE_SIZE) {
    const [oldKey, old] = cache.entries().next().value;
    if (old?.blob) URL.revokeObjectURL(old.src);
    cache.delete(oldKey);
  }
  return value;
}

// A picture asked for again while it is still being made shares that request (flipping pages or
// switching Both, Original and DXF quickly would otherwise draw the same DXF twice).
const loading = new Map();
function once(key, make) {
  if (cache.has(key)) return Promise.resolve(cache.get(key));
  if (!loading.has(key)) loading.set(key, make().finally(() => loading.delete(key)));
  return loading.get(key);
}

function loadDxf(dxf) {
  return once(`dxf|${dxf}`, async () => {
    const result = await (await getPy()).pdf_cad_preview(dxf);
    if (!result || result.error || !result.svg) throw new Error(result?.error || 'The DXF could not be drawn.');
    const src = URL.createObjectURL(new Blob([result.svg], { type: 'image/svg+xml' }));
    return remember(`dxf|${dxf}`, { src, width: result.width, height: result.height, blob: true });
  });
}

function loadOriginal(path, page) {
  const key = `page|${path}|${page}`;
  return once(key, async () => {
    const result = await (await getPy()).pdf_cad_page_image(path, page);
    if (!result || result.error || !result.image) throw new Error(result?.error || 'The original page could not be shown.');
    return remember(key, { src: result.image, width: result.width, height: result.height });
  });
}

// Loads one picture for the pane; the newest request wins when pages are flipped quickly.
function usePicture(loader, key, enabled) {
  const [state, setState] = useState({ key: null, status: 'idle' });
  const wanted = enabled && key ? key : null;
  useEffect(() => {
    if (!wanted) return undefined;
    let alive = true;
    loader().then(
      (picture) => { if (alive) setState({ key: wanted, status: 'ready', picture }); },
      (error) => { if (alive) setState({ key: wanted, status: 'error', error: error.message || 'This could not be shown.' }); },
    );
    return () => { alive = false; };
  }, [wanted]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!wanted) return { status: 'idle' };
  if (state.key === wanted) return state;
  // Still loading: the last picture stays in view, faded, until the new one is there.
  return { status: 'loading', previous: state.picture };
}

// One side of the preview. view = { z, x, y }: zoom and offset from the centre in screen pixels,
// shared by both sides so they stay in step.
function Pane({ label, state, view, onView, empty, busyText }) {
  const box = useRef(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const drag = useRef(null);

  useEffect(() => {
    const element = box.current;
    if (!element) return undefined;
    const observer = new ResizeObserver(([entry]) => setSize({ w: entry.contentRect.width, h: entry.contentRect.height }));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  // Wheel zooms around the pointer (a trackpad pinch arrives as a wheel with Ctrl held).
  useEffect(() => {
    const element = box.current;
    if (!element) return undefined;
    const wheel = (event) => {
      event.preventDefault();
      const rect = element.getBoundingClientRect();
      const px = event.clientX - rect.left - rect.width / 2;
      const py = event.clientY - rect.top - rect.height / 2;
      const factor = Math.exp(-event.deltaY * (event.ctrlKey ? 0.01 : 0.0018));
      onView((v) => zoomAt(v, v.z * factor, px, py));
    };
    element.addEventListener('wheel', wheel, { passive: false });
    return () => element.removeEventListener('wheel', wheel);
  }, [onView]);

  // While zooming, the picture is only stretched (fast); a moment after the zoom settles it is laid out
  // again at its new size, so the drawing is redrawn sharp and its lines stay thin, as in a CAD program.
  const [settled, setSettled] = useState(view.z);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(view.z), 160);
    return () => clearTimeout(timer);
  }, [view.z]);

  const picture = state.picture || state.previous;
  let fit = null;
  if (picture && size.w && size.h) {
    const ratio = Math.min(size.w / picture.width, size.h / picture.height) * 0.96;
    fit = { w: picture.width * ratio * settled, h: picture.height * ratio * settled };
  }

  const down = (event) => {
    if (event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { x: event.clientX, y: event.clientY };
  };
  const move = (event) => {
    if (!drag.current) return;
    const dx = event.clientX - drag.current.x;
    const dy = event.clientY - drag.current.y;
    drag.current = { x: event.clientX, y: event.clientY };
    onView((v) => ({ ...v, x: v.x + dx, y: v.y + dy }));
  };
  const up = () => { drag.current = null; };
  const double = (event) => {
    const rect = box.current.getBoundingClientRect();
    onView((v) => zoomAt(v, v.z * 2, event.clientX - rect.left - rect.width / 2, event.clientY - rect.top - rect.height / 2));
  };

  return (
    <figure className="pc-pane">
      <figcaption className="pc-pane__label">{label}</figcaption>
      <div ref={box} className={`pc-pane__view${picture ? ' has-picture' : ''}`} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onDoubleClick={double}>
        {fit && (
          <img className={`pc-pane__img${state.status === 'loading' ? ' is-stale' : ''}`} src={picture.src} alt={`${label}, zoom ${Math.round(view.z * 100)}%`} draggable={false}
            style={{ width: fit.w, height: fit.h, marginLeft: -fit.w / 2, marginTop: -fit.h / 2, transform: `translate(${view.x}px, ${view.y}px) scale(${view.z / settled})` }} />
        )}
        {state.status === 'loading' && (
          <div className={`pc-pane__state${picture ? ' is-over' : ''}`}>
            {!picture && <span className="pc-pane__sheet ui-shimmer ui-shimmer--paper" aria-hidden="true" />}
            <span className="pc-pane__busy" role="status"><Loader2 size={15} className="animate-spin" /> {busyText}</span>
          </div>
        )}
        {state.status === 'error' && <div className="pc-pane__state"><p className="pc-pane__error"><AlertTriangle size={16} /> {state.error}</p></div>}
        {state.status === 'idle' && empty && <div className="pc-pane__state"><p className="pc-pane__error"><AlertTriangle size={16} /> {empty}</p></div>}
      </div>
    </figure>
  );
}

function zoomAt(v, target, px, py) {
  const z = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, target));
  // The point under the pointer stays under the pointer.
  const qx = (px - v.x) / v.z;
  const qy = (py - v.y) / v.z;
  return { z, x: px - qx * z, y: py - qy * z };
}

function pageFacts(detail) {
  if (!detail) return '';
  const parts = [];
  if (detail.scan) parts.push('scanned page');
  const lines = Number(detail.polylines) || 0;
  if (lines) parts.push(plural(lines, 'line'));
  const round = (Number(detail.circles) || 0) + (Number(detail.arcs) || 0);
  if (round) parts.push(plural(round, 'circle or arc', 'circles and arcs'));
  if (detail.texts) parts.push(plural(Number(detail.texts), 'text'));
  if (detail.hatches) parts.push(plural(Number(detail.hatches), 'filled area'));
  if (detail.pictures) parts.push(plural(Number(detail.pictures), 'picture'));
  if (detail.unsure) parts.push(`${plural(Number(detail.unsure), 'unsure word')} marked`);
  if (detail.drawing_scale) parts.push(detail.drawing_scale === 'not found' ? 'no scale found, paper size' : `scale ${detail.drawing_scale}`);
  if (detail.seconds) parts.push(`${Number(detail.seconds).toFixed(1)} s`);
  return parts.join(' · ');
}

export default function CadPreview({ file, page, onPage, onClose, onError }) {
  const open = Boolean(file);
  // Zoom and offset belong to one page: another page (or file) starts fitted.
  const viewKey = `${file?.path}|${page}`;
  const [rawView, setRawView] = useState({ key: null, ...FIT });
  const view = rawView.key === viewKey ? rawView : FIT;
  const setView = useCallback((update) => setRawView((old) => {
    const base = old.key === viewKey ? old : FIT;
    return { ...(typeof update === 'function' ? update(base) : update), key: viewKey };
  }), [viewKey]);
  const [mode, setMode] = useState('both');
  // A file tried again makes only some of its pages: Page Up and Page Down step through those.
  const only = file?.only;
  const total = file?.pages || 1;
  const numbers = useMemo(() => (only?.length ? only : Array.from({ length: total }, (_, i) => i + 1)), [only, total]);
  const at = Math.max(0, numbers.indexOf(page));
  const pages = numbers.length;
  const detail = file?.details?.find((d) => d.page === page);
  const failure = file?.failures?.find((f) => f.page === page);
  const dxf = detail?.dxf;

  const original = usePicture(() => loadOriginal(file.path, page), open ? `${file.path}|${page}` : null, open && mode !== 'dxf');
  const drawing = usePicture(() => loadDxf(dxf), dxf || null, open && Boolean(dxf) && mode !== 'original');

  const zoomBy = useCallback((factor) => setView((v) => zoomAt(v, v.z * factor, 0, 0)), [setView]);
  const go = useCallback((step) => { const next = numbers[at + step]; if (next) onPage(next); }, [onPage, numbers, at]);

  const keys = (event) => {
    if (event.target.closest('input, textarea')) return;
    if (event.key === '+' || event.key === '=') { event.preventDefault(); zoomBy(1.4); }
    else if (event.key === '-' || event.key === '_') { event.preventDefault(); zoomBy(1 / 1.4); }
    else if (event.key === '0') { event.preventDefault(); setView(FIT); }
    else if (event.key === 'PageDown' || (event.key === 'ArrowRight' && event.altKey)) { event.preventDefault(); go(1); }
    else if (event.key === 'PageUp' || (event.key === 'ArrowLeft' && event.altKey)) { event.preventDefault(); go(-1); }
  };

  const act = async (name) => {
    try {
      const result = await (await getPy())[name](dxf);
      if (result?.error) onError?.(result.error);
    } catch (error) { onError?.(error.message); }
  };

  const missing = failure ? `This page could not be converted: ${failure.error}` : 'This page has no DXF yet.';

  return (
    <Modal isOpen={open} onClose={onClose} title={file ? file.name : ''} className="pc-preview-modal">
      {file && (
        // Keys work anywhere in the preview: + and - zoom, 0 fits, Page Up and Page Down change page.
        <div className="pc-preview" onKeyDown={keys}>
          <div className="pc-preview__bar">
            {pages > 1 && (
              <div className="pc-preview__pages" role="group" aria-label="Page">
                <button type="button" className="ui-icon-button" aria-label="Previous page" onClick={() => go(-1)} disabled={at <= 0}><ChevronLeft size={16} /></button>
                <span aria-live="polite">Page <strong>{page}</strong> {file?.only?.length ? `(${at + 1} of ${pages} tried again)` : `of ${pages}`}</span>
                <button type="button" className="ui-icon-button" aria-label="Next page" onClick={() => go(1)} disabled={at >= pages - 1}><ChevronRight size={16} /></button>
              </div>
            )}
            <PillTabs id="pc-preview-mode" choice label="What to show" items={VIEWS} value={mode} onChange={setMode} className="pc-pills" />
            <div className="pc-preview__zoom" role="group" aria-label="Zoom">
              <button type="button" className="ui-icon-button" aria-label="Zoom out" title="Zoom out (−)" onClick={() => zoomBy(1 / 1.4)} disabled={view.z <= MIN_ZOOM}><ZoomOut size={16} /></button>
              <button type="button" className="ui-button ui-button--sm ui-button--ghost pc-preview__fit" title="Fit the page (0)" onClick={() => setView(FIT)}>
                <Maximize2 size={14} /> {Math.round(view.z * 100)}%
              </button>
              <button type="button" className="ui-icon-button" aria-label="Zoom in" title="Zoom in (+)" onClick={() => zoomBy(1.4)} disabled={view.z >= MAX_ZOOM}><ZoomIn size={16} /></button>
            </div>
            <div className="pc-preview__acts">
              <button type="button" className="ui-button ui-button--sm" onClick={() => act('open_file')} disabled={!dxf}><ExternalLink size={14} /> Open DXF</button>
              <button type="button" className="ui-icon-button" aria-label="Show the DXF in its folder" title="Show in folder" onClick={() => act('show_in_explorer')} disabled={!dxf}><FolderOpen size={16} /></button>
            </div>
          </div>

          <div className={`pc-preview__panes is-${mode}`}>
            {mode !== 'dxf' && <Pane label="Original" state={original} view={view} onView={setView} busyText="Loading the page…" />}
            {mode !== 'original' && <Pane label="DXF" state={drawing} view={view} onView={setView} busyText="Drawing the DXF…" empty={dxf ? '' : missing} />}
          </div>

          <p className="pc-preview__foot">
            <span>{dxf ? <><strong>{baseName(dxf)}</strong>{pageFacts(detail) ? ` · ${pageFacts(detail)}` : ''}</> : missing}</span>
            <span className="pc-preview__hint">Drag to move, scroll to zoom. Both sides move together.</span>
          </p>
        </div>
      )}
    </Modal>
  );
}
