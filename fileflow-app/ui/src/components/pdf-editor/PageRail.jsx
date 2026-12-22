// Page thumbnails: click to jump, drag to reorder, hover to rotate or delete, add blank pages.
import React, { memo, useEffect, useRef, useState } from 'react';
import { FilePlus2, RotateCcw, RotateCw, Trash2 } from 'lucide-react';
import { usePdfEditorStore } from '../../store/usePdfEditorStore';
import { isSideways, pagePicture } from './pdfEditorUtils';

const THUMB_WIDTH = 132;

const Thumb = memo(function Thumb({ page, index, session, active, count, onJump, dragging, setDragging, dropAt, setDropAt }) {
  const ref = useRef(null);
  const [url, setUrl] = useState(null);
  const [visible, setVisible] = useState(false);
  const { rotatePage, deletePage, movePage, addBlankPage } = usePdfEditorStore.getState();
  const itemCount = usePdfEditorStore((s) => s.items.filter((item) => item.page === page.key).length
    + Object.keys(s.existing[page.key] || {}).length);
  const version = usePdfEditorStore((s) => s.versions[page.key] || 0);

  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    // Page-list pictures wait a little longer than the big pages, which matter more.
    let timer = null;
    const observer = new IntersectionObserver(([entry]) => {
      clearTimeout(timer);
      if (entry.isIntersecting) timer = setTimeout(() => setVisible(true), 220);
    }, { root: el.closest('.pe-rail__list'), rootMargin: '300px 0px' });
    observer.observe(el);
    return () => { clearTimeout(timer); observer.disconnect(); };
  }, []);

  useEffect(() => {
    if (!visible || page.src === null) return undefined;
    let alive = true;
    const scale = (THUMB_WIDTH / Math.max(page.width, page.height)) * 1.4 * (window.devicePixelRatio || 1);
    pagePicture(session, page.src, scale, version).then((next) => { if (alive) setUrl(next); }).catch(() => {});
    return () => { alive = false; };
  }, [visible, session, page.src, page.width, page.height, version]);

  const sideways = isSideways(page);
  const ratio = (sideways ? page.width : page.height) / (sideways ? page.height : page.width);
  // Tall pages are capped in height so the list stays even; wide pages use the full width.
  const width = ratio >= 1 ? Math.min(THUMB_WIDTH, 170 / ratio) : THUMB_WIDTH;
  const height = width * ratio;

  return (
    <div
      ref={ref}
      className={`pe-thumb${active ? ' is-active' : ''}${dragging === index ? ' is-dragging' : ''}${dropAt === index && dragging !== null && dragging !== index ? ' is-drop' : ''}`}
      draggable
      onDragStart={(event) => { setDragging(index); event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData('text/plain', String(index)); }}
      onDragOver={(event) => { event.preventDefault(); if (dropAt !== index) setDropAt(index); }}
      onDrop={(event) => { event.preventDefault(); if (dragging !== null) movePage(dragging, index); setDragging(null); setDropAt(null); }}
      onDragEnd={() => { setDragging(null); setDropAt(null); }}
    >
      <button type="button" className="pe-thumb__card" onClick={() => onJump(page.key)} aria-label={`Go to page ${index + 1}`}>
        <span className="pe-thumb__frame" style={{ width, height }}>
          <span className="pe-thumb__paper" style={{
            width: sideways ? height : width, height: sideways ? width : height,
            transform: `translate(-50%, -50%) rotate(${page.rotate}deg)`,
          }}>
            {page.src === null ? <span className="pe-thumb__blank">Blank</span> : url && <img src={url} alt="" draggable={false} />}
          </span>
        </span>
        <span className="pe-thumb__label">
          {index + 1}
          {itemCount > 0 && <em className="pe-thumb__dot" title={`${itemCount} change${itemCount === 1 ? '' : 's'} on this page`}>{itemCount}</em>}
        </span>
      </button>
      <div className="pe-thumb__tools">
        <button type="button" title="Turn left" onClick={() => rotatePage(page.key, -90)}><RotateCcw size={14} /></button>
        <button type="button" title="Turn right" onClick={() => rotatePage(page.key, 90)}><RotateCw size={14} /></button>
        <button type="button" title="Add a blank page after this one" onClick={() => addBlankPage(index)}><FilePlus2 size={14} /></button>
        <button type="button" className="is-danger" title={count <= 1 ? 'A PDF needs at least one page' : 'Delete page'} disabled={count <= 1} onClick={() => deletePage(page.key)}><Trash2 size={14} /></button>
      </div>
    </div>
  );
});

function PageRail({ session, pages, activeKey, onJump }) {
  const [dragging, setDragging] = useState(null);
  const [dropAt, setDropAt] = useState(null);
  return (
    <aside className="pe-rail" aria-label="Pages">
      <div className="pe-rail__head">
        <span>Pages</span>
        <span className="pe-rail__count">{pages.length}</span>
      </div>
      <div className="pe-rail__list">
        {pages.map((page, index) => (
          <Thumb key={page.key} page={page} index={index} session={session} count={pages.length}
            active={page.key === activeKey} onJump={onJump}
            dragging={dragging} setDragging={setDragging} dropAt={dropAt} setDropAt={setDropAt} />
        ))}
      </div>
      <p className="pe-rail__hint">Drag pages to reorder them.</p>
    </aside>
  );
}

export default memo(PageRail);
