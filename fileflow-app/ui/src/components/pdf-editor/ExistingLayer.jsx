// What is already in the PDF: outlines on hover, selection, moving, resizing and typing
// straight into existing text. Positions are PDF points from the page's top-left, the same
// as added items. The page picture itself always shows the real result from the engine.
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Lock } from 'lucide-react';
import { existingKey, usePdfEditorStore } from '../../store/usePdfEditorStore';
import { fontStack, pageElements } from './pdfEditorUtils';

const PRIORITY = { text: 0, image: 1, shape: 2, group: 3, shading: 4 };
export const KIND_LABEL = { text: 'Text', image: 'Picture', shape: 'Shape', group: 'Group', shading: 'Background' };
const NO_CHANGES = {};

// --- the editor that is open right now (the properties panel talks to it) ----------------
let activeEditor = null;
export const getActiveEditor = () => activeEditor;

// --- loading ----------------------------------------------------------------------------
export function useElements(session, src, enabled) {
  const [data, setData] = useState(null);
  useEffect(() => {
    if (!enabled || src === null || src === undefined) return undefined;
    let alive = true;
    pageElements(session, src).then((value) => { if (alive) setData(value); }).catch((error) => { if (alive) setData({ elements: [], fonts: {}, problem: error.message }); });
    return () => { alive = false; };
  }, [session, src, enabled]);
  return data;
}

// Where an element is now, after the user's changes (before the engine reports back).
export function placeElement(element, change, resultBox) {
  if (!change) return element.box;
  if (resultBox) return resultBox;
  if (change.box) return change.box;
  const [x, y, w, h] = element.box;
  return [x + (change.dx || 0), y + (change.dy || 0), change.width ? Math.max(4, change.width) : w, h];
}

export function currentSpans(element, change) {
  return change?.spans || element.spans || [];
}

// --- hit testing ------------------------------------------------------------------------
function pickAt(views, point, pageArea) {
  let best = null;
  for (const view of views) {
    if (view.deleted) continue;
    const [x, y, w, h] = view.box;
    const pad = view.type === 'shape' && view.thin ? 3 : 1.5;
    if (point.x < x - pad || point.x > x + w + pad || point.y < y - pad || point.y > y + h + pad) continue;
    const area = Math.max(1, w * h);
    // Big backgrounds (a full-page box) only count when nothing else is under the pointer.
    const background = area > pageArea * 0.8 && view.type !== 'text';
    const score = (background ? 100 : 0) + (PRIORITY[view.type] ?? 5) * 2 + Math.log10(area) * 0.6;
    if (!best || score < best.score) best = { view, score };
  }
  return best?.view || null;
}

export function useExisting({ session, page, enabled, resultBoxes }) {
  const data = useElements(session, page.src, enabled);
  const changes = usePdfEditorStore((s) => s.existing[page.key] || NO_CHANGES);
  const views = useMemo(() => {
    if (!data?.elements) return [];
    return data.elements.map((element) => {
      const change = changes[element.id];
      const fresh = resultBoxes && resultBoxes.changes === changes ? resultBoxes.boxes[element.id] : null;
      return { ...element, change, deleted: Boolean(change?.delete), box: placeElement(element, change, fresh) };
    });
  }, [data, changes, resultBoxes]);
  const hit = useCallback((point) => pickAt(views, point, page.width * page.height), [views, page.width, page.height]);
  return { data, views, hit, changes };
}

// --- reading the typed text back into styled pieces -------------------------------------------
function rgbToHex(value) {
  const match = /rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(value || '');
  if (!match) return '#000000';
  return `#${[match[1], match[2], match[3]].map((n) => Number(n).toString(16).padStart(2, '0')).join('')}`;
}

function readSpans(root, fallback) {
  const out = [];
  const push = (text, el) => {
    if (!text) return;
    const host = el && el.nodeType === 1 ? el : root;
    const style = window.getComputedStyle(host);
    const fontHost = host.closest('[data-font]');
    const sizeHost = host.closest('[data-size]');
    const piece = {
      text: text.replace(/ /g, ' '),
      font: fontHost?.dataset.font ?? fallback.font,
      size: Number(sizeHost?.dataset.size ?? fallback.size),
      bold: Number.parseInt(style.fontWeight, 10) >= 600,
      italic: style.fontStyle === 'italic' || style.fontStyle === 'oblique',
      color: rgbToHex(style.color),
    };
    const last = out[out.length - 1];
    if (last && last.font === piece.font && last.size === piece.size && last.bold === piece.bold && last.italic === piece.italic && last.color === piece.color) {
      last.text += piece.text;
    } else {
      out.push(piece);
    }
  };
  const walk = (node) => {
    for (const child of node.childNodes) {
      if (child.nodeType === 3) push(child.nodeValue, child.parentElement);
      else if (child.nodeName === 'BR') push('\n', child.parentElement);
      else if (child.nodeType === 1) {
        const block = child.nodeName === 'DIV' || child.nodeName === 'P';
        if (block && out.length && !out[out.length - 1].text.endsWith('\n')) push('\n', child);
        walk(child);
      }
    }
  };
  walk(root);
  if (out.length) out[out.length - 1].text = out[out.length - 1].text.replace(/\n+$/, '');
  return out.filter((piece) => piece.text.length);
}

const sameSpans = (a, b) => JSON.stringify((a || []).map((s) => [s.text, s.font, Number(s.size).toFixed(2), !!s.bold, !!s.italic, (s.color || '').toLowerCase()]))
  === JSON.stringify((b || []).map((s) => [s.text, s.font, Number(s.size).toFixed(2), !!s.bold, !!s.italic, (s.color || '').toLowerCase()]));

function spanCss(span, fonts, zoom) {
  const info = fonts?.[span.font];
  return {
    fontFamily: fontStack(info || span.font),
    fontSize: `${span.size * zoom}px`,
    fontWeight: span.bold ? 700 : 400,
    fontStyle: span.italic ? 'italic' : 'normal',
    color: span.color || '#000',
  };
}

// --- typing into existing text ----------------------------------------------------------------
function RichTextEditor({ view, zoom, fonts, masked, caret, onDone }) {
  const ref = useRef(null);
  const spans = currentSpans(view, view.change);
  const first = spans[0] || { size: 12 };
  const lineHeight = view.change?.lineHeight || view.lineHeight || 1.2;
  const align = view.change?.align || view.align || 'left';
  const rtl = view.direction === 'rtl';
  const done = useRef(false);

  // Build the content once; after that the browser owns it while the user types.
  useLayoutEffect(() => {
    const root = ref.current;
    if (!root) return;
    root.textContent = '';
    for (const span of spans) {
      const el = document.createElement('span');
      el.dataset.font = span.font;
      el.dataset.size = String(span.size);
      Object.assign(el.style, spanCss(span, fonts, zoom));
      const parts = span.text.split('\n');
      parts.forEach((part, index) => {
        if (index) el.appendChild(document.createElement('br'));
        if (part) el.appendChild(document.createTextNode(part));
      });
      root.appendChild(el);
    }
    root.focus();
    try { document.execCommand('styleWithCSS', false, true); } catch { /* older engines */ }
    const selection = window.getSelection();
    let range = null;
    if (caret && document.caretRangeFromPoint) {
      range = document.caretRangeFromPoint(caret.x, caret.y);
      if (range && !root.contains(range.startContainer)) range = null;
    }
    if (!range) {
      range = document.createRange();
      range.selectNodeContents(root);
      range.collapse(false);
    }
    selection.removeAllRanges();
    selection.addRange(range);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const finish = useCallback((keep = true) => {
    if (done.current) return;
    done.current = true;
    if (activeEditor?.root === ref.current) activeEditor = null;
    const root = ref.current;
    if (!keep || !root) { onDone(null); return; }
    const next = readSpans(root, first);
    onDone(sameSpans(next, spans) ? null : next);
  }, [first, spans, onDone]);

  // The properties panel can style the selected letters (or everything when nothing is selected).
  useEffect(() => {
    const root = ref.current;
    const run = (fn) => {
      root.focus();
      const selection = window.getSelection();
      const collapsed = !selection.rangeCount || selection.getRangeAt(0).collapsed || !root.contains(selection.anchorNode);
      let saved = null;
      if (collapsed) {
        saved = selection.rangeCount ? selection.getRangeAt(0).cloneRange() : null;
        const all = document.createRange();
        all.selectNodeContents(root);
        selection.removeAllRanges();
        selection.addRange(all);
      }
      fn();
      if (collapsed && saved) { selection.removeAllRanges(); selection.addRange(saved); }
    };
    activeEditor = {
      root,
      id: view.id,
      bold: () => run(() => document.execCommand('bold')),
      italic: () => run(() => document.execCommand('italic')),
      color: (hex) => run(() => document.execCommand('foreColor', false, hex)),
      // Font and size apply to the whole block.
      font: (fontKey, info) => {
        root.querySelectorAll('[data-font]').forEach((el) => {
          el.dataset.font = fontKey;
          el.style.fontFamily = fontStack(info || fontKey);
        });
      },
      size: (factor) => {
        root.querySelectorAll('[data-size]').forEach((el) => {
          const size = Math.round(Number(el.dataset.size) * factor * 100) / 100;
          el.dataset.size = String(size);
          el.style.fontSize = `${size * zoom}px`;
        });
      },
      finish: () => finish(true),
      state: () => {
        const style = window.getComputedStyle(window.getSelection()?.anchorNode?.parentElement || root);
        return { bold: Number.parseInt(style.fontWeight, 10) >= 600, italic: style.fontStyle === 'italic' };
      },
    };
    return () => { if (activeEditor?.root === root) activeEditor = null; };
  }, [view.id, zoom, finish]);

  const [x, y, w, h] = view.box;
  return (
    <div
      ref={ref}
      className={`pe-rich${masked ? ' is-masked' : ''}`}
      contentEditable
      suppressContentEditableWarning
      spellCheck={false}
      dir={rtl ? 'rtl' : 'ltr'}
      style={{
        left: x * zoom, top: y * zoom, width: Math.max(w, 8) * zoom, minHeight: h * zoom,
        lineHeight: `${first.size * lineHeight * zoom}px`, textAlign: align === 'justify' ? 'justify' : align,
      }}
      onPointerDown={(event) => event.stopPropagation()}
      onDoubleClick={(event) => event.stopPropagation()}
      onKeyDown={(event) => {
        event.stopPropagation();
        if (event.key === 'Escape' || (event.key === 'Enter' && (event.ctrlKey || event.metaKey))) { event.preventDefault(); finish(true); return; }
        if (event.key === 'Enter') { event.preventDefault(); document.execCommand('insertLineBreak'); }
      }}
      onPaste={(event) => {
        event.preventDefault();
        const text = event.clipboardData.getData('text/plain').replace(/\r\n?/g, '\n');
        document.execCommand('insertText', false, text);
      }}
      onBlur={(event) => {
        // Clicks in the properties panel keep the editor open.
        if (event.relatedTarget && event.relatedTarget.closest?.('.pe-props')) return;
        finish(true);
      }}
    />
  );
}

// --- the overlay ------------------------------------------------------------------------------
export function ExistingOverlay({
  page, zoom, views, fonts, hoverId, selectedKey, live, editingKey, editMasked, editCaret, pictureUrl, onHandleDown, onEditDone, similarIds,
}) {
  const hovered = hoverId && views.find((view) => view.id === hoverId && !view.deleted);
  return (
    <div className="pe-existing" aria-hidden={!editingKey}>
      {live && live.view && pictureUrl && (
        <div className="pe-sprite" style={{
          left: live.box[0] * zoom, top: live.box[1] * zoom, width: live.box[2] * zoom, height: live.box[3] * zoom,
          backgroundImage: `url("${pictureUrl}")`,
          backgroundSize: `${(live.view.box[2] ? live.box[2] / live.view.box[2] : 1) * page.width * zoom}px ${(live.view.box[3] ? live.box[3] / live.view.box[3] : 1) * page.height * zoom}px`,
          backgroundPosition: `${-live.view.box[0] * zoom * (live.view.box[2] ? live.box[2] / live.view.box[2] : 1)}px ${-live.view.box[1] * zoom * (live.view.box[3] ? live.box[3] / live.view.box[3] : 1)}px`,
        }} />
      )}
      {hovered && existingKey(page.key, hovered.id) !== selectedKey && !live && (
        <div className={`pe-outline pe-outline--hover pe-outline--${hovered.type}${hovered.locked ? ' is-locked' : ''}`}
          style={{ left: hovered.box[0] * zoom, top: hovered.box[1] * zoom, width: hovered.box[2] * zoom, height: hovered.box[3] * zoom }}>
          <span className="pe-outline__tag">{hovered.locked ? <><Lock size={10} /> Locked</> : KIND_LABEL[hovered.type] || 'Item'}</span>
        </div>
      )}
      {similarIds?.length > 0 && views.map((view) => (
        similarIds.includes(view.id) && !view.deleted && existingKey(page.key, view.id) !== selectedKey ? (
          <div key={`similar-${view.id}`} className="pe-outline pe-outline--similar"
            style={{ left: view.box[0] * zoom, top: view.box[1] * zoom, width: view.box[2] * zoom, height: view.box[3] * zoom }} />
        ) : null
      ))}
      {views.map((view) => {
        const key = existingKey(page.key, view.id);
        if (view.deleted) return null;
        if (key === editingKey && view.type === 'text') {
          return (
            <RichTextEditor key={key} view={view} zoom={zoom} fonts={fonts} masked={editMasked} caret={editCaret}
              onDone={(spans) => onEditDone(view, spans)} />
          );
        }
        if (key !== selectedKey) return null;
        const box = live && live.view?.id === view.id ? live.box : view.box;
        const resizable = !view.locked && (view.type === 'image' || view.type === 'shape' || view.type === 'group');
        return (
          <div key={key} className={`pe-outline pe-outline--selected pe-outline--${view.type}${view.locked ? ' is-locked' : ''}`}
            style={{ left: box[0] * zoom, top: box[1] * zoom, width: box[2] * zoom, height: box[3] * zoom }}>
            {view.locked && <span className="pe-outline__tag"><Lock size={10} /> Locked</span>}
            {resizable && ['nw', 'ne', 'sw', 'se'].map((corner) => (
              <span key={corner} className={`pe-grip pe-grip--${corner}`} onPointerDown={(event) => onHandleDown(event, view, corner)} />
            ))}
            {!view.locked && view.type === 'text' && view.angle === 0 && (
              <span className="pe-grip pe-grip--e" title="Drag to change where lines wrap" onPointerDown={(event) => onHandleDown(event, view, 'e')} />
            )}
          </div>
        );
      })}
    </div>
  );
}
