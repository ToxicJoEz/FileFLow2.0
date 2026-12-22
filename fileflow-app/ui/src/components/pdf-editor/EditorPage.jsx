// One page in the editor: the page picture with everything the user added drawn on top.
// All positions are PDF points from the page's top-left; zoom turns them into pixels.
import React, { memo, useCallback, useEffect, useRef, useState } from 'react';
import { existingKey, parseExistingKey, usePdfEditorStore } from '../../store/usePdfEditorStore';
import { getPy } from '../../utils/pywebview';
import {
  LINE_HEIGHT, anyLoadedPicture, boxToItem, clamp, fontCss, hasRtl, isSideways, itemAxes, measureText, pagePicture, pageWords, pointerToPage, unrotate, wordsToLines,
} from './pdfEditorUtils';
import { ExistingOverlay, useExisting } from './ExistingLayer';

const DRAW_TOOLS = new Set(['rect', 'ellipse', 'whiteout', 'highlight', 'underline', 'strike']);
const MARK_TOOLS = new Set(['highlight', 'underline', 'strike']);
const NO_CHANGES = {};
let restrictedShown = false;
const shownProblems = new Set();   // each "cannot edit this page" reason is said once

function usePicture(session, page, zoom, visible, version) {
  // Start from any picture of this page already loaded (e.g. the page list's), then sharpen.
  // A new version (the page's content was edited) keeps showing the old picture until the
  // new one is ready, so nothing flashes.
  const [shown, setShown] = useState(() => ({ url: anyLoadedPicture(session, page.src, version), version }));
  const [failed, setFailed] = useState(null);
  useEffect(() => {
    if (!visible || page.src === null || page.src === undefined) return undefined;
    let alive = true;
    const scale = zoom * (window.devicePixelRatio || 1);
    pagePicture(session, page.src, scale, version).then((next) => { if (alive) { setShown({ url: next, version }); setFailed(null); } })
      .catch((error) => { if (alive) setFailed(error.message); });
    return () => { alive = false; };
  }, [session, page.src, zoom, visible, version]);
  return { url: shown.url, shownVersion: shown.version, failed };
}

function textStyle(item, zoom) {
  return {
    fontFamily: fontCss(item.font),
    fontSize: `${item.size * zoom}px`,
    lineHeight: LINE_HEIGHT,
    fontWeight: item.bold ? 700 : 400,
    fontStyle: item.italic ? 'italic' : 'normal',
    color: item.color || '#111',
  };
}

function TextEditor({ item, zoom, onDone }) {
  const [value, setValue] = useState(item.text || '');
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.focus();
    el.setSelectionRange(el.value.length, el.value.length);
  }, []);
  const size = measureText({ ...item, text: value });
  const rtl = hasRtl(value);
  return (
    <div className="pe-text-edit" style={{ left: item.x * zoom, top: item.y * zoom, transform: item.turn ? `rotate(${-item.turn}deg)` : undefined }}>
      <textarea
        ref={ref}
        className={`pe-textarea${rtl ? ' is-warning' : ''}`}
        value={value}
        spellCheck={false}
        placeholder="Type here"
        style={{ ...textStyle(item, zoom), width: Math.max(60, (size.w + item.size) * zoom), height: size.h * zoom }}
        onChange={(event) => setValue(event.target.value)}
        onPointerDown={(event) => event.stopPropagation()}
        onKeyDown={(event) => {
          event.stopPropagation();
          if (event.key === 'Escape' || (event.key === 'Enter' && (event.ctrlKey || event.metaKey))) event.currentTarget.blur();
        }}
        onBlur={() => onDone(value)}
      />
      {rtl && <span className="pe-text-edit__note">Arabic and Hebrew text comes in the next step and will not save yet.</span>}
    </div>
  );
}

function ItemView({ item, zoom, selected, onPointerDown, onHandleDown, onDoubleClick }) {
  const common = {
    'data-item': item.id,
    onPointerDown: (event) => onPointerDown(event, item),
    onDoubleClick: (event) => onDoubleClick?.(event, item),
  };
  if (MARK_TOOLS.has(item.type)) {
    return (
      <div className={`pe-mark pe-mark--${item.type}${selected ? ' is-selected' : ''}`} style={{ '--mark': item.color }} {...common}>
        {(item.rects || []).map(([x, y, w, h], index) => (
          <span key={index} className="pe-mark__line" style={{ left: x * zoom, top: y * zoom, width: w * zoom, height: h * zoom }} />
        ))}
      </div>
    );
  }
  let box = item;
  let body = null;
  if (item.type === 'text') {
    const size = measureText(item);
    box = { ...item, w: size.w, h: size.h };
    body = <div className="pe-item__text" style={textStyle(item, zoom)}>{item.text}</div>;
  } else if (item.type === 'image') {
    body = <img className="pe-item__image" src={item.preview} alt="" draggable={false} />;
  } else if (item.type === 'rect' || item.type === 'ellipse') {
    body = (
      <div className="pe-item__shape" style={{
        borderRadius: item.type === 'ellipse' ? '50%' : 0,
        background: item.fill || 'transparent',
        border: item.strokeWidth > 0 && item.stroke ? `${Math.max(1, item.strokeWidth * zoom)}px solid ${item.stroke}` : 'none',
      }} />
    );
  } else if (item.type === 'whiteout') {
    body = <div className="pe-item__whiteout" />;
  }
  return (
    <div
      className={`pe-item pe-item--${item.type}${selected ? ' is-selected' : ''}`}
      style={{ left: box.x * zoom, top: box.y * zoom, width: box.w * zoom, height: box.h * zoom, transform: item.turn ? `rotate(${-item.turn}deg)` : undefined }}
      {...common}
    >
      {body}
      {selected && item.type !== 'text' && (
        <span className="pe-handle" onPointerDown={(event) => onHandleDown(event, item)} aria-hidden="true" />
      )}
    </div>
  );
}

function EditorPage({ page, number, zoom, session, items, tool, onPickImage, onNotice, editingId, setEditingId }) {
  const outer = useRef(null);
  const [visible, setVisible] = useState(false);
  const version = usePdfEditorStore((s) => s.versions[page.key] || 0);
  const { url, shownVersion, failed } = usePicture(session, page, zoom, visible, version);
  const changes = usePdfEditorStore((s) => s.existing[page.key] || NO_CHANGES);
  const [resultBoxes, setResultBoxes] = useState(null);
  const [hoverId, setHoverId] = useState(null);
  const [liveExisting, setLiveExisting] = useState(null);    // { view, box } while dragging
  const [hiddenVersion, setHiddenVersion] = useState(0);     // picture without the text being typed into
  const [editCaret, setEditCaret] = useState(null);
  const editing = parseExistingKey(editingId);
  const editingExisting = editing && editing.page === page.key ? editing.id : null;
  const existing = useExisting({ session, page, enabled: visible, resultBoxes });
  const previewSeq = useRef(0);
  useEffect(() => { setHiddenVersion(0); }, [editingExisting]);
  const [draft, setDraft] = useState(null);         // box being drawn
  const [live, setLive] = useState(null);           // { id, patch } while moving/resizing
  const [newText, setNewText] = useState(null);     // text being typed that is not saved as an item yet
  const selectedId = usePdfEditorStore((s) => s.selectedId);
  const style = usePdfEditorStore((s) => s.style);
  const similarIds = usePdfEditorStore((s) => (page.src != null ? s.similar?.matches?.[String(page.src)] : null));
  const { addItem, updateItem, removeItem, select, setTool } = usePdfEditorStore.getState();

  useEffect(() => {
    const el = outer.current;
    if (!el) return undefined;
    // Ask for the picture only once the page has stayed near the view for a moment,
    // so scrolling quickly past many pages does not queue pictures nobody sees.
    let timer = null;
    let first = true;
    const observer = new IntersectionObserver(([entry]) => {
      clearTimeout(timer);
      if (entry.isIntersecting) {
        if (first) setVisible(true);   // Already in view when drawn: load at once.
        else timer = setTimeout(() => setVisible(true), 70);
      }
      first = false;
    }, { root: el.closest('.pe-canvas'), rootMargin: '700px 0px' });
    observer.observe(el);
    return () => { clearTimeout(timer); observer.disconnect(); };
  }, []);

  // The page picture always shows the engine's real result for this page's changes.
  useEffect(() => {
    if (!visible || page.src === null || page.src === undefined) return;
    const { versions, setVersion, undo } = usePdfEditorStore.getState();
    let list = Object.values(changes);
    if (editingExisting) {
      // While typing, show the page without the original text underneath.
      list = [...list.filter((change) => change.id !== editingExisting), { ...(changes[editingExisting] || {}), id: editingExisting, delete: true }];
    }
    if (!list.length && !versions[page.key]) { setResultBoxes(null); return; }
    const token = ++previewSeq.current;
    const forChanges = changes;
    const hidden = editingExisting;
    getPy().then((api) => api.pdf_editor_preview(session, page.src, list)).then((result) => {
      if (token !== previewSeq.current) return;
      if (!result || result.error) {
        onNotice(result?.error || 'That change could not be made.', 'error');
        if (!hidden) undo();
        return;
      }
      setVersion(page.key, result.version);
      if (hidden) setHiddenVersion(result.version);
      else setResultBoxes({ changes: forChanges, boxes: result.boxes || {} });
    }).catch(() => {});
  }, [changes, editingExisting, visible, session, page.src, page.key, onNotice]);

  useEffect(() => {
    const problem = existing.data?.problem;
    if (problem && !shownProblems.has(problem)) {
      shownProblems.add(problem);
      onNotice(problem, 'error');
    }
    if (existing.data?.restricted && !restrictedShown) {
      restrictedShown = true;
      onNotice('This PDF has editing restrictions. You can still edit it here, and the copy you save will not keep those restrictions.');
    }
  }, [existing.data, onNotice]);

  const sideways = isSideways(page);
  const slotW = (sideways ? page.height : page.width) * zoom;
  const slotH = (sideways ? page.width : page.height) * zoom;

  const toPage = useCallback((event) => pointerToPage(event, outer.current, page, zoom), [page, zoom]);

  // Moving or resizing an item: follow the pointer, commit one undo step at the end.
  const track = useCallback((event, item, mode) => {
    event.stopPropagation();
    event.preventDefault();
    const startX = event.clientX;
    const startY = event.clientY;
    let patch = null;
    const move = (ev) => {
      const [dx, dy] = unrotate(ev.clientX - startX, ev.clientY - startY, page.rotate);
      const mx = dx / zoom;
      const my = dy / zoom;
      if (mode === 'move') {
        if (item.rects) {
          patch = { rects: item.rects.map(([x, y, w, h]) => [x + mx, y + my, w, h]) };
        } else {
          patch = { x: item.x + mx, y: item.y + my };
        }
      } else {
        const [lx, ly] = unrotate(mx, my, -(item.turn || 0));
        let w = Math.max(6, item.w + lx);
        let h = Math.max(6, item.h + ly);
        if (item.type === 'image' && !ev.shiftKey) h = w * (item.h / item.w);
        patch = { w, h };
      }
      setLive({ id: item.id, patch });
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      setLive(null);
      if (patch) updateItem(item.id, patch);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }, [page.rotate, zoom, updateItem]);

  const onItemPointerDown = useCallback((event, item) => {
    if (event.button !== 0) return;
    // Pressing on something already added always picks it up, whatever tool is active.
    if (tool !== 'select') setTool('select');
    select(item.id);
    track(event, item, 'move');
  }, [tool, select, setTool, track]);

  const onHandleDown = useCallback((event, item) => {
    if (event.button !== 0) return;
    track(event, item, 'resize');
  }, [track]);

  // --- things already in the PDF ---------------------------------------------------------
  const startEditing = useCallback((view, event) => {
    if (view.type !== 'text' || view.locked) return;
    setHiddenVersion(0);
    setEditCaret(event ? { x: event.clientX, y: event.clientY } : null);
    select(existingKey(page.key, view.id));
    setEditingId(existingKey(page.key, view.id));
  }, [page.key, select, setEditingId]);

  const onEditDone = useCallback((view, spans) => {
    setEditingId(null);
    setEditCaret(null);
    if (!spans) return;
    const { editExisting } = usePdfEditorStore.getState();
    if (!spans.length || !spans.some((span) => span.text.trim())) editExisting(page.key, view.id, (change) => ({ ...change, delete: true }));
    else editExisting(page.key, view.id, (change) => ({ ...change, spans }));
  }, [page.key, setEditingId]);

  const dragExisting = useCallback((event, view, mode) => {
    event.stopPropagation();
    event.preventDefault();
    const key = existingKey(page.key, view.id);
    const wasSelected = usePdfEditorStore.getState().selectedId === key;
    if (tool !== 'select') setTool('select');
    select(key);
    setHoverId(null);
    if (view.locked) {
      onNotice(`This ${view.type === 'text' ? 'text' : 'item'} cannot be changed: ${view.locked}.`);
      return;
    }
    const startX = event.clientX;
    const startY = event.clientY;
    const [x0, y0, w0, h0] = view.box;
    let box = null;
    const move = (ev) => {
      if (!box && Math.hypot(ev.clientX - startX, ev.clientY - startY) < 3) return;
      const [dx, dy] = unrotate(ev.clientX - startX, ev.clientY - startY, page.rotate);
      const mx = dx / zoom;
      const my = dy / zoom;
      if (mode === 'move') box = [x0 + mx, y0 + my, w0, h0];
      else if (mode === 'e') box = [x0, y0, Math.max(12, w0 + mx), h0];
      else {
        let x = x0; let y = y0; let w = w0; let h = h0;
        if (mode.includes('e')) w = w0 + mx;
        if (mode.includes('w')) { w = w0 - mx; x = x0 + mx; }
        if (mode.includes('s')) h = h0 + my;
        if (mode.includes('n')) { h = h0 - my; y = y0 + my; }
        if (view.type === 'image' && !ev.shiftKey && w0 > 0) {
          h = Math.max(4, w) * (h0 / w0);
          if (mode.includes('n')) y = y0 + h0 - h;
        }
        w = Math.max(4, w);
        h = Math.max(view.thin ? h0 : 4, h);
        if (view.thin && h0 < 2.5) { h = h0; y = y0; }
        if (view.thin && w0 < 2.5) { w = w0; x = x0; }
        box = [x, y, w, h];
      }
      setLiveExisting({ view, box });
    };
    const up = (ev) => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      setLiveExisting(null);
      const { editExisting } = usePdfEditorStore.getState();
      if (!box) {
        // A plain click on text that was already selected starts typing there, like Word.
        if (mode === 'move' && wasSelected && view.type === 'text') startEditing(view, ev);
        return;
      }
      if (mode === 'move') {
        const dx = box[0] - x0;
        const dy = box[1] - y0;
        editExisting(page.key, view.id, (change) => (change.box
          ? { ...change, box: [change.box[0] + dx, change.box[1] + dy, change.box[2], change.box[3]] }
          : { ...change, dx: (change.dx || 0) + dx, dy: (change.dy || 0) + dy }));
      } else if (mode === 'e') {
        editExisting(page.key, view.id, (change) => ({ ...change, width: box[2] }));
      } else {
        editExisting(page.key, view.id, (change) => ({ ...change, box, dx: undefined, dy: undefined }));
      }
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }, [page.key, page.rotate, zoom, tool, select, setTool, onNotice, startEditing]);

  const onExistingHandleDown = useCallback((event, view, corner) => {
    if (event.button !== 0) return;
    dragExisting(event, view, corner);
  }, [dragExisting]);

  const onLayerPointerMove = (event) => {
    if (tool !== 'select' || event.buttons || liveExisting) return;
    if (event.target.closest?.('[data-item], .pe-rich, .pe-grip')) { if (hoverId) setHoverId(null); return; }
    const view = existing.hit(toPage(event));
    const id = view ? view.id : null;
    if (id !== hoverId) setHoverId(id);
  };

  const onLayerDoubleClick = (event) => {
    if (tool !== 'select') return;
    const view = existing.hit(toPage(event));
    if (view && view.type === 'text') startEditing(view, event);
  };

  const onItemDoubleClick = useCallback((event, item) => {
    if (item.type !== 'text') return;
    event.stopPropagation();
    select(item.id);
    setEditingId(item.id);
  }, [select, setEditingId]);

  const onLayerPointerDown = (event) => {
    if (event.button !== 0) return;
    const point = toPage(event);
    if (point.x < 0 || point.y < 0 || point.x > page.width || point.y > page.height) return;
    if (tool === 'select') {
      const view = existing.hit(point);
      if (view) { dragExisting(event, view, 'move'); return; }
      select(null);
      return;
    }
    if (tool === 'text') {
      if (newText || editingId) {
        // First click outside finishes the text being typed; the next click starts a new one.
        document.activeElement?.blur?.();
        event.preventDefault();
        return;
      }
      event.preventDefault();
      const textStyleNow = style.text;
      const turn = page.rotate || 0;
      const { v } = itemAxes(turn);
      // Put the click roughly on the middle of the first line.
      const lift = textStyleNow.size * 0.6;
      setNewText({ type: 'text', page: page.key, x: point.x - v[0] * lift, y: point.y - v[1] * lift, turn, text: '', ...textStyleNow });
      return;
    }
    if (tool === 'image') { onPickImage(page, point); return; }
    if (!DRAW_TOOLS.has(tool)) return;
    event.preventDefault();
    const start = point;
    let box = { x: start.x, y: start.y, w: 0, h: 0 };
    setDraft(box);
    const move = (ev) => {
      const p = pointerToPage(ev, outer.current, page, zoom);
      const x2 = clamp(p.x, 0, page.width);
      const y2 = clamp(p.y, 0, page.height);
      box = { x: Math.min(start.x, x2), y: Math.min(start.y, y2), w: Math.abs(x2 - start.x), h: Math.abs(y2 - start.y) };
      setDraft(box);
    };
    const up = async () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      setDraft(null);
      if (MARK_TOOLS.has(tool)) {
        let rects = [];
        try {
          const words = await pageWords(session, page.src);
          rects = page.src === null ? [] : wordsToLines(words, box.w < 2 && box.h < 2 ? { x: box.x - 1, y: box.y - 1, w: 2, h: 2 } : box);
        } catch {
          rects = [];
        }
        if (!rects.length) {
          if (box.w < 4 || box.h < 4) { onNotice('Drag across the words you want to mark.'); return; }
          rects = [[box.x, box.y, box.w, box.h]];   // No text here (a scan?): mark the area itself.
        }
        addItem({ page: page.key, type: tool, rects, color: style[tool].color });
        return;
      }
      const turn = page.rotate || 0;
      const sideways = (turn / 90) % 2 !== 0;
      if (box.w < 4 || box.h < 4) {
        // A click without dragging places a ready-made box (upright on screen).
        const w = tool === 'whiteout' ? 120 : 140;
        const h = tool === 'whiteout' ? 24 : 90;
        const pw = sideways ? h : w;
        const ph = sideways ? w : h;
        box = { x: clamp(start.x - pw / 2, 0, page.width - pw), y: clamp(start.y - ph / 2, 0, page.height - ph), w: pw, h: ph };
      }
      addItem({ page: page.key, type: tool, ...boxToItem(box, turn), turn, ...(tool === 'whiteout' ? {} : style[tool]) });
      setTool('select');   // Ready to move or resize what was just drawn.
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  const finishNewText = (text) => {
    const draftText = newText;
    setNewText(null);
    if (draftText && text.trim()) { addItem({ ...draftText, text }); setTool('select'); }
  };

  const finishEdit = (item, text) => {
    setEditingId(null);
    if (!text.trim()) removeItem(item.id);
    else if (text !== item.text) updateItem(item.id, { text });
  };

  return (
    <div className={`pe-slot${tool !== 'select' ? ` is-tool-${tool}` : ''}`} ref={outer} style={{ width: slotW, height: slotH }} data-page-key={page.key}>
      <div
        className="pe-page"
        style={{ width: page.width * zoom, height: page.height * zoom, transform: `translate(-50%, -50%) rotate(${page.rotate}deg)` }}
      >
        {page.src === null || page.src === undefined
          ? <div className="pe-page__blank" />
          : url ? <img className="pe-page__img" src={url} alt={`Page ${number}`} draggable={false} />
            : <div className={`pe-page__loading${failed ? ' is-failed' : ''}`}>{failed || ''}</div>}
        <div className={`pe-layer${hoverId && tool === 'select' ? ' is-over-existing' : ''}`}
          onPointerDown={onLayerPointerDown} onPointerMove={onLayerPointerMove} onPointerLeave={() => setHoverId(null)} onDoubleClick={onLayerDoubleClick}>
          <ExistingOverlay
            page={page} zoom={zoom} views={existing.views} fonts={existing.data?.fonts} hoverId={hoverId}
            selectedKey={selectedId} live={liveExisting} editingKey={editingExisting ? editingId : null}
            editMasked={!(hiddenVersion && shownVersion >= hiddenVersion)} editCaret={editCaret} pictureUrl={url}
            onHandleDown={onExistingHandleDown} onEditDone={onEditDone} similarIds={similarIds} />
          {items.map((item) => {
            if (item.id === editingId && item.type === 'text') {
              return <TextEditor key={item.id} item={item} zoom={zoom} onDone={(text) => finishEdit(item, text)} />;
            }
            const shown = live && live.id === item.id ? { ...item, ...live.patch } : item;
            return (
              <ItemView key={item.id} item={shown} zoom={zoom} selected={selectedId === item.id}
                onPointerDown={onItemPointerDown} onHandleDown={onHandleDown} onDoubleClick={onItemDoubleClick} />
            );
          })}
          {newText && <TextEditor item={newText} zoom={zoom} onDone={finishNewText} />}
          {draft && (
            <div className={`pe-draft pe-draft--${tool}`} style={{ left: draft.x * zoom, top: draft.y * zoom, width: draft.w * zoom, height: draft.h * zoom }} />
          )}
        </div>
      </div>
      <span className="pe-slot__number">{number}</span>
    </div>
  );
}

export default memo(EditorPage);
