// Right column: the real result for one file, made by the same engine that writes the copies.
// Every page is listed one under the other; pages load as they scroll into view.
// Before / after / side by side, with boxes around what matched (violet), what was left
// unchanged to avoid overlapping (amber) and what overlaps (red).
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertTriangle, ChevronDown, ChevronUp, Columns2, Eye, FileX2, Loader2, ScanSearch, SkipForward } from 'lucide-react';
import PillTabs from '../common/PillTabs';
import { useBulkEditStore } from '../../store/useBulkEditStore';
import { plural } from './bulkUtils';
import { Progress } from './fields';

const VIEWS = [
  { key: 'after', label: 'After', icon: Eye },
  { key: 'before', label: 'Before', icon: SkipForward },
  { key: 'both', label: 'Side by side', icon: Columns2 },
];

// The latest applied change: [['changed' | 'removed', box], ...] drawn on the After page.
function LatestBoxes({ items, picture }) {
  if (!items?.length || !picture) return null;
  return <Boxes boxes={items.filter(([k]) => k === 'changed').map(([, b]) => b)} picture={picture} kind="latest" extra={
    <Boxes boxes={items.filter(([k]) => k === 'removed').map(([, b]) => b)} picture={picture} kind="removed" />
  } />;
}

function Boxes({ boxes, picture, kind, extra = null }) {
  if (!boxes?.length || !picture) return extra;
  const { pageWidth: w, pageHeight: h } = picture;
  return (
    <>
      {boxes.map(([x, y, bw, bh], i) => (
        <span key={`${kind}-${i}`} className={`be-mark be-mark--${kind}`}
          style={{ left: `${(x / w) * 100}%`, top: `${(y / h) * 100}%`, width: `${(bw / w) * 100}%`, height: `${(bh / h) * 100}%` }} />
      ))}
      {extra}
    </>
  );
}

function Sheet({ picture, label, children, deleted, ratio, stale }) {
  return (
    <figure className="be-sheet">
      {label && <figcaption>{label}</figcaption>}
      {deleted ? (
        <div className="be-sheet__deleted"><FileX2 size={28} /><span>This page is deleted by a page step.</span></div>
      ) : picture ? (
        <div className={`be-sheet__page${stale ? ' is-stale' : ''}`} style={{ aspectRatio: `${picture.width} / ${picture.height}` }}>
          <AnimatePresence initial={false}>
            <motion.img key={picture.url.length + picture.url.slice(-24)} src={picture.url} alt={label || 'Page'}
              initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.22 }} draggable={false} />
          </AnimatePresence>
          {children}
        </div>
      ) : <div className="be-sheet__page be-sheet__page--blank" style={{ aspectRatio: ratio }} />}
    </figure>
  );
}

// One page of the scrolling list: before and/or after, with its marks.
const PageRow = React.memo(function PageRow({ index, entry, current, view, marks, ratio, register }) {
  const result = entry?.result;
  const stale = !!entry && entry.key !== current;
  const showBefore = view === 'before' || view === 'both';
  const showAfter = view === 'after' || view === 'both';
  const both = view === 'both';
  const movedTo = result && result.afterPage !== undefined && result.afterPage !== null && result.afterPage !== result.page ? result.afterPage + 1 : null;
  const hasMatch = (result?.matches?.length || 0) > 0;
  const latest = !stale && result?.afterPage === result?.page ? result?.latest || [] : [];
  return (
    <section className={`be-page${hasMatch ? ' has-match' : ''}`} ref={(node) => register(index, node)} data-page={index}>
      <header className="be-page__label">
        <span>Page {index + 1}</span>
        {hasMatch && <em>{plural(result.matches.length, 'match', 'matches')}</em>}
        {latest.length > 0 && <em className="be-page__latest">Latest change</em>}
        {movedTo && <em>becomes page {movedTo}</em>}
        {stale && <Loader2 size={13} className="animate-spin" aria-label="Updating" />}
      </header>
      <div className={`be-page__sheets${both ? ' is-both' : ''}`}>
        {showBefore && (
          <Sheet picture={result?.before} label={both ? 'Before' : ''} ratio={ratio} stale={stale}>
            {marks && <Boxes boxes={result?.matches} picture={result?.before} kind="match" />}
            {marks && <Boxes boxes={result?.skipped} picture={result?.before} kind="skipped" />}
          </Sheet>
        )}
        {showAfter && (
          <Sheet picture={result?.after} label={both ? 'After' : ''} deleted={result?.deleted} ratio={ratio} stale={stale}>
            {/* On a page whose text changed, the found boxes belong to the old layout: show them on Before only. */}
            {marks && result?.afterPage === result?.page && !result?.changed && <Boxes boxes={result?.matches} picture={result?.after} kind="match" />}
            {marks && result?.afterPage === result?.page && <Boxes boxes={result?.overlaps} picture={result?.after} kind="overlap" />}
            {marks && <LatestBoxes items={latest} picture={result?.after} />}
            {marks && !both && result?.afterPage === result?.page && <Boxes boxes={result?.skipped} picture={result?.after} kind="skipped" />}
          </Sheet>
        )}
      </div>
    </section>
  );
});

const PARALLEL = 2;   // pages asked for at the same time

export default function PreviewPanel({ preview, loading, error, onRescan, loadPage, progress }) {
  const files = useBulkEditStore((s) => s.files);
  const selected = useBulkEditStore((s) => s.selected);
  const page = useBulkEditStore((s) => s.page);
  const { select, setPage } = useBulkEditStore.getState();
  const [view, setView] = useState('after');
  const [marks, setMarks] = useState(true);

  const file = files.find((f) => f.path === selected);
  const pages = preview?.pages || 0;
  const report = preview?.report;
  // After an Apply, the arrows step through the pages the latest change touched.
  const latestPages = report?.latestPages || [];
  const matched = latestPages.length ? latestPages : preview?.matchedPages || [];
  const lastApplied = useBulkEditStore((s) => s.lastApplied);
  const nextMatch = matched.find((p) => p > page + 1);
  const prevMatch = [...matched].reverse().find((p) => p < page + 1);
  const first = preview?.before;
  const ratio = first ? `${first.width} / ${first.height}` : '1 / 1.414';
  const currentKey = preview?.key || '';

  // Pages already shown: index -> { key, result }. A page from an older recipe stays on
  // screen (faded) until its new picture arrives, so editing a rule never flashes blank pages.
  const entries = useRef(new Map());
  const [, redraw] = useState(0);
  const rows = useRef(new Map());
  const visible = useRef(new Set());
  const inflight = useRef(new Map());   // index -> key being loaded
  const scroller = useRef(null);
  const keyRef = useRef(currentKey);
  const loadRef = useRef(loadPage);
  keyRef.current = currentKey;
  loadRef.current = loadPage;

  // New file: forget its pages. New recipe: keep them as stale.
  const fileRef = useRef(selected);
  if (fileRef.current !== selected) {
    fileRef.current = selected;
    entries.current = new Map();
    inflight.current = new Map();
  }
  if (preview && preview.key && entries.current.get(0)?.key !== preview.key) {
    entries.current.set(0, { key: preview.key, result: preview });
  }

  const pump = useCallback(() => {
    const key = keyRef.current;
    if (!key || !loadRef.current) return;
    const wanted = [...visible.current].sort((a, b) => a - b);
    for (const index of wanted) {
      if ([...inflight.current.values()].filter((k) => k === key).length >= PARALLEL) break;
      if (entries.current.get(index)?.key === key || inflight.current.get(index) === key) continue;
      inflight.current.set(index, key);
      loadRef.current(index).then((result) => {
        if (result && keyRef.current === key) entries.current.set(index, { key, result });
      }).catch(() => {}).finally(() => {
        if (inflight.current.get(index) === key) inflight.current.delete(index);
        redraw((n) => n + 1);
        pump();
      });
    }
  }, []);

  useEffect(() => { pump(); }, [currentKey, pump]);

  // Which pages are on (or near) the screen.
  const observer = useRef(null);
  useEffect(() => {
    observer.current = new IntersectionObserver((list) => {
      for (const item of list) {
        const index = Number(item.target.dataset.page);
        if (item.isIntersecting) visible.current.add(index);
        else visible.current.delete(index);
      }
      pump();
    }, { root: scroller.current, rootMargin: '900px 0px' });
    rows.current.forEach((node) => observer.current.observe(node));
    return () => observer.current.disconnect();
  }, [pump, pages, selected]);

  const register = useCallback((index, node) => {
    const old = rows.current.get(index);
    if (old === node) return;
    if (old) observer.current?.unobserve(old);
    if (node) {
      rows.current.set(index, node);
      observer.current?.observe(node);
    } else rows.current.delete(index);
  }, []);

  // The page counter follows the scroll.
  const ticking = useRef(false);
  const onScroll = () => {
    if (ticking.current) return;
    ticking.current = true;
    requestAnimationFrame(() => {
      ticking.current = false;
      const box = scroller.current?.getBoundingClientRect();
      if (!box) return;
      let best = 0;
      for (const [index, node] of rows.current) {
        const r = node.getBoundingClientRect();
        if (r.top - box.top <= box.height * 0.35) best = Math.max(best, index);
      }
      if (best !== useBulkEditStore.getState().page) setPage(best);
    });
  };
  const goTo = (index) => {
    const node = rows.current.get(Math.max(0, Math.min(pages - 1, index)));
    node?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };
  // Same file as last time (back from another tool, or after a restart): return to the page you were on.
  const startFile = useRef(selected);
  const startPage = useRef(page);
  useEffect(() => {
    if (startFile.current === selected) return;
    startFile.current = null;
    startPage.current = 0;
    scroller.current?.scrollTo({ top: 0 }); setPage(0);
  }, [selected, setPage]);
  useEffect(() => {
    if (!pages || startFile.current !== selected || !startPage.current) return;
    const target = Math.min(startPage.current, pages - 1);
    startFile.current = null;
    requestAnimationFrame(() => rows.current.get(target)?.scrollIntoView({ block: 'start' }));
  }, [pages, selected]);
  // A newly applied change: bring its first page into view once, so the highlight is seen.
  const shownLatest = useRef(null);
  const firstLatest = latestPages[0];
  useEffect(() => {
    if (!lastApplied || !firstLatest || shownLatest.current === lastApplied) return;
    shownLatest.current = lastApplied;
    const t = setTimeout(() => goTo(firstLatest - 1), 120);
    return () => clearTimeout(t);
  }, [lastApplied, firstLatest]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <section className="be-panel be-preview" aria-label="Preview">
      <header className="be-panel__head be-preview__head">
        <span className="be-panel__icon" style={{ '--c': '#b79cff' }}><ScanSearch size={17} /></span>
        <div className="be-panel__title">
          <h2>Preview</h2>
          <p>{file ? 'The real result, made the same way as the saved copies. Scroll for every page.' : 'Add a file to see the result'}</p>
        </div>
        {loading && <Loader2 size={17} className="animate-spin be-preview__spin" aria-label="Updating" />}
      </header>

      {files.length > 0 && (
        <div className="be-preview__bar">
          <select className="be-select be-preview__file" value={selected || ''} onChange={(e) => select(e.target.value)} aria-label="File to preview">
            {files.map((f) => <option key={f.path} value={f.path}>{f.name}{f.relative ? ` (${f.relative})` : ''}</option>)}
          </select>
          <PillTabs id="be-view" items={VIEWS} value={view} onChange={setView} label="Preview view" />
        </div>
      )}

      {files.length > 0 && (
        <div className="be-preview__nav">
          <button type="button" className="ui-icon-button" onClick={() => goTo(page - 1)} disabled={page <= 0} title="Previous page"><ChevronUp size={17} /></button>
          <span className="be-preview__page">Page <strong>{pages ? page + 1 : '–'}</strong> of {pages || '–'}</span>
          <button type="button" className="ui-icon-button" onClick={() => goTo(page + 1)} disabled={!pages || page >= pages - 1} title="Next page"><ChevronDown size={17} /></button>
          {matched.length > 0 && (
            <span className="be-preview__jump">
              <button type="button" className="ui-button ui-button--sm ui-button--ghost" disabled={!prevMatch} onClick={() => goTo(prevMatch - 1)}>{latestPages.length ? 'Previous change' : 'Previous match'}</button>
              <button type="button" className="ui-button ui-button--sm ui-button--ghost" disabled={!nextMatch} onClick={() => goTo(nextMatch - 1)}>{latestPages.length ? 'Next change' : 'Next match'}</button>
            </span>
          )}
          <label className="be-check be-check--inline" title="Show boxes around what was found and changed">
            <input type="checkbox" checked={marks} onChange={(e) => setMarks(e.target.checked)} /> <span>Marks</span>
          </label>
        </div>
      )}

      <AnimatePresence initial={false}>
        {progress && progress.phase !== 'done' && (
          <motion.div key="progress" className="be-preview__progress" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.2 }}>
            <Progress compact label={{ read: 'Opening the file…', find: 'Finding matches…', apply: 'Applying changes…', steps: 'Adding page steps…' }[progress.phase] || 'Working…'}
              done={progress.phase === 'find' || progress.phase === 'apply' ? progress.done : 0} total={progress.phase === 'find' || progress.phase === 'apply' ? progress.total : 0} />
          </motion.div>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {error && (
          <motion.p className="be-alert" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }}>
            <AlertTriangle size={15} /> {error}
          </motion.p>
        )}
      </AnimatePresence>

      {report && (
        <div className="be-stats">
          {report.rules !== 0 && <span className="be-stat" style={{ '--c': '#b79cff' }}><strong>{report.matches.toLocaleString()}</strong> found{report.pagesFound ? ` on ${plural(report.pagesFound, 'page')}` : ''}</span>}
          {report.rules !== 0 && <span className="be-stat" style={{ '--c': '#60a5fa' }}><strong>{report.pagesChanged}</strong> of {report.pages} {report.pages === 1 ? 'page' : 'pages'} with text changes</span>}
          {report.findOnly > 0 && <span className="be-stat" style={{ '--c': '#b79cff' }} title="Rules that only find until you press Apply change"><strong>{report.findOnly}</strong> {report.findOnly === 1 ? 'rule' : 'rules'} only finding</span>}
          {report.steps > 0 && <span className="be-stat" style={{ '--c': '#34d399' }}><strong>{report.steps}</strong> page {report.steps === 1 ? 'step' : 'steps'} on {report.pages} {report.pages === 1 ? 'page' : 'pages'}</span>}
          {report.fitted > 0 && <span className="be-stat" style={{ '--c': '#34d399' }} title="Grew upward or from the middle instead, so they fit"><strong>{report.fitted}</strong> moved to fit</span>}
          {report.skipped > 0 && <span className="be-stat be-stat--warn" style={{ '--c': '#fbbf24' }} title="Left as they were because the change would overlap other content"><strong>{report.skipped}</strong> left unchanged</span>}
          {report.overlaps > 0 && <span className="be-stat be-stat--warn" style={{ '--c': '#f87171' }}><strong>{report.overlaps}</strong> overlapping</span>}
          {report.locked > 0 && <span className="be-stat" style={{ '--c': '#9ca3af' }} title="Text that cannot be edited, such as text inside a scanned page"><strong>{report.locked}</strong> locked</span>}
          {report.signed && <span className="be-stat be-stat--warn" style={{ '--c': '#fbbf24' }}>Signed: saving removes the signature</span>}
          {report.noText && <span className="be-stat be-stat--warn" style={{ '--c': '#fbbf24' }}>No text found (a scan?)</span>}
          {report.notes?.map((note) => <span key={note} className="be-stat" style={{ '--c': '#9ca3af' }}>{note}</span>)}
        </div>
      )}

      <div className={`be-preview__sheets be-preview__sheets--${view}`} ref={scroller} onScroll={onScroll}>
        {!files.length && (
          <div className="ui-empty be-preview__empty">
            <span className="ui-empty__icon"><ScanSearch size={24} /></span>
            <p>Add PDFs on the left, then build a recipe in the middle. This side shows exactly what the copies will look like.</p>
          </div>
        )}
        {files.length > 0 && !pages && (
          <div className="be-page"><div className="be-page__sheets"><Sheet ratio={ratio} /></div></div>
        )}
        {files.length > 0 && Array.from({ length: pages }, (_, index) => (
          <PageRow key={`${selected}-${index}`} index={index} entry={entries.current.get(index)} current={currentKey}
            view={view} marks={marks} ratio={ratio} register={register} />
        ))}
      </div>
      {marks && report && (report.matches > 0 || report.skipped > 0 || report.overlaps > 0 || latestPages.length > 0) && (
        <div className="be-legend">
          {onRescan && <button type="button" className="ui-link" onClick={onRescan}>Refresh</button>}
          <span><i className="be-mark--match" /> Found</span>
          {latestPages.length > 0 && <span><i className="be-mark--latest" /> Latest change</span>}
          {report.skipped > 0 && <span><i className="be-mark--skipped" /> Left unchanged (would overlap)</span>}
          {report.overlaps > 0 && <span><i className="be-mark--overlap" /> Overlaps after the change</span>}
        </div>
      )}
    </section>
  );
}
