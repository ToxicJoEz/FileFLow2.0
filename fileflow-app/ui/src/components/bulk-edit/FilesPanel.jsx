// Left column: the PDFs the recipe runs on. Add files or whole folders (or drop them on the
// window); pick one to preview it. After "Check all files" each row shows what will happen.
import React, { useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertTriangle, CheckCircle2, FilePlus2, FileText, FolderPlus, Loader2, Search, Trash2, X, MinusCircle } from 'lucide-react';
import { useBulkEditStore } from '../../store/useBulkEditStore';
import { formatBytes, plural } from './bulkUtils';

function ScanBadge({ result }) {
  if (!result) return null;
  if (result.status === 'failed') {
    return <span className="be-chip be-chip--red" title={result.error}><AlertTriangle size={12} /> Can't edit</span>;
  }
  const warn = (result.overlaps || 0) + (result.skipped || 0);
  if (!result.changed) return <span className="be-chip" title="Nothing in this file matches the recipe"><MinusCircle size={12} /> No change</span>;
  return (
    <span className={`be-chip ${warn ? 'be-chip--amber' : 'be-chip--green'}`}
      title={warn ? `${result.skipped || 0} left unchanged, ${result.overlaps || 0} overlapping` : 'Ready'}>
      {warn ? <AlertTriangle size={12} /> : <CheckCircle2 size={12} />}
      {result.matches ? plural(result.matches, 'match', 'matches') : 'Changes'}
    </span>
  );
}

export default function FilesPanel({ onAddFiles, onAddFolder, adding, dragging }) {
  const files = useBulkEditStore((s) => s.files);
  const selected = useBulkEditStore((s) => s.selected);
  const scan = useBulkEditStore((s) => s.scan);
  const recursive = useBulkEditStore((s) => s.recursive);
  const { select, removeFile, clearFiles, setRecursive } = useBulkEditStore.getState();
  const [filter, setFilter] = useState('');

  const total = useMemo(() => files.reduce((sum, f) => sum + (f.bytes || 0), 0), [files]);
  const shown = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    return needle ? files.filter((f) => f.path.toLowerCase().includes(needle)) : files;
  }, [files, filter]);

  return (
    <section className={`be-panel be-files${dragging ? ' is-dragging' : ''}`} aria-label="Files">
      <header className="be-panel__head">
        <span className="be-panel__icon" style={{ '--c': '#ff8a8a' }}><FileText size={17} /></span>
        <div className="be-panel__title">
          <h2>Files</h2>
          <p>{files.length ? `${plural(files.length, 'PDF')} · ${formatBytes(total)}` : 'Pick the PDFs to edit'}</p>
        </div>
        {files.length > 0 && (
          <button type="button" className="ui-icon-button" title="Remove all files" onClick={clearFiles}><Trash2 size={16} /></button>
        )}
      </header>

      <div className="be-files__add">
        <button type="button" className="ui-button ui-button--sm be-add" onClick={onAddFiles} disabled={adding}>
          {adding === 'files' ? <Loader2 size={15} className="animate-spin" /> : <FilePlus2 size={15} />} Add PDFs
        </button>
        <button type="button" className="ui-button ui-button--sm be-add" onClick={onAddFolder} disabled={adding}>
          {adding === 'folder' ? <Loader2 size={15} className="animate-spin" /> : <FolderPlus size={15} />} Add a folder
        </button>
      </div>
      <label className="be-check">
        <input type="checkbox" checked={recursive} onChange={(e) => setRecursive(e.target.checked)} />
        <span>Include subfolders</span>
      </label>

      {files.length > 6 && (
        <div className="be-files__filter">
          <Search size={14} />
          <input className="be-input" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter files" aria-label="Filter files" />
          {filter && <button type="button" className="ui-icon-button" aria-label="Clear filter" onClick={() => setFilter('')}><X size={13} /></button>}
        </div>
      )}

      <div className="be-files__list" role="listbox" aria-label="PDF files">
        <AnimatePresence initial={false}>
          {shown.map((file) => {
            const result = scan?.results?.[file.path];
            return (
              <motion.div key={file.path} layout="position" role="option" aria-selected={file.path === selected}
                initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -8, height: 0, marginTop: 0, paddingTop: 0, paddingBottom: 0 }}
                transition={{ duration: 0.2, ease: [0.16, 1, 0.3, 1] }}
                className={`be-file${file.path === selected ? ' is-active' : ''}`} onClick={() => select(file.path)}
                title={file.path} tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(file.path); } }}>
                <span className="be-file__icon"><FileText size={15} /></span>
                <span className="be-file__text">
                  <strong>{file.name}</strong>
                  <span>{file.relative ? `${file.relative} · ` : ''}{formatBytes(file.bytes)}</span>
                </span>
                <ScanBadge result={result} />
                <button type="button" className="ui-icon-button be-file__remove" aria-label={`Remove ${file.name}`}
                  onClick={(e) => { e.stopPropagation(); removeFile(file.path); }}><X size={14} /></button>
              </motion.div>
            );
          })}
        </AnimatePresence>
        {!files.length && (
          <div className="be-drop">
            <span className="be-drop__icon"><FolderPlus size={26} /></span>
            <strong>Drop PDFs or folders here</strong>
            <span>or use the buttons above. Your files are never changed: edited copies go to a folder you choose.</span>
          </div>
        )}
        {files.length > 0 && !shown.length && <p className="be-muted be-files__none">No file matches “{filter}”.</p>}
      </div>
    </section>
  );
}
