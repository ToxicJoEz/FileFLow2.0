// Left column: the PDFs, scans and photos to convert. Add files or whole folders (or drop them on
// the window). Each row shows its page count and how many pages are scans once FileFlow has read it.
import React, { memo, useMemo, useState } from 'react';
import { AlertTriangle, FilePlus2, FileText, FolderPlus, Image as ImageIcon, Loader2, Lock, Search, Trash2, X } from 'lucide-react';
import { usePdfCadStore } from '../../store/usePdfCadStore';
import { formatBytes, plural } from './cadUtils';

function PageChip({ info, kind, only }) {
  // A file tried again: only the pages that were not converted the first time.
  if (only?.length && info && !info.error) {
    const label = only.length === 1 ? `Page ${only[0]}`
      : only.length <= 3 ? `Pages ${only.join(', ')}`
        : `${only.length}${info.pages ? ` of ${info.pages}` : ''} pages`;
    return <span className="pc-chip" title={`Pages ${only.join(', ')}`}>{label}<em>to try again</em></span>;
  }
  if (!info) return <span className="pc-chip pc-chip--loading ui-shimmer" aria-label="Reading the pages">Reading…</span>;
  if (info.error) return <span className="be-chip be-chip--red"><AlertTriangle size={12} /> Can't be read</span>;
  if (info.unknown) return <span className="pc-chip">Pages unknown</span>;
  if (kind === 'picture' && info.pages === 1) return <span className="pc-chip">Picture</span>;
  return (
    <span className="pc-chip">
      {plural(info.pages, 'page')}
      {info.scanned > 0 && kind !== 'picture' && <em>{info.scanned === info.pages && info.pages > 1 ? 'all scanned' : `${info.scanned} scanned`}</em>}
    </span>
  );
}

const FileRow = memo(function FileRow({ file, info, locked, onRemove }) {
  const Icon = file.kind === 'picture' ? ImageIcon : FileText;
  const where = [file.relative, file.bytes ? formatBytes(file.bytes) : ''].filter(Boolean).join(' · ');
  return (
    <li className={`pc-file${info?.error ? ' is-bad' : ''}`} title={file.path}>
      <span className={`pc-file__icon pc-file__icon--${file.kind}`}><Icon size={15} /></span>
      <span className="pc-file__text">
        <strong>{file.name}</strong>
        {info?.error
          ? <span className="pc-file__error">{info.error} It will be left out.</span>
          : <span>{where || file.folder}</span>}
      </span>
      <PageChip info={info} kind={file.kind} only={Array.isArray(file.pages) ? file.pages : null} />
      {!locked && (
        <button type="button" className="ui-icon-button pc-file__remove" aria-label={`Remove ${file.name}`} onClick={() => onRemove(file.path)}>
          <X size={14} />
        </button>
      )}
    </li>
  );
});

export default function CadFilesPanel({ onAddFiles, onAddFolder, adding, dragging, locked, finished }) {
  const files = usePdfCadStore((s) => s.files);
  const info = usePdfCadStore((s) => s.info);
  const recursive = usePdfCadStore((s) => s.recursive);
  const { removeFile, clearFiles, setOption } = usePdfCadStore.getState();
  const [filter, setFilter] = useState('');

  const totals = useMemo(() => {
    let bytes = 0; let pictures = 0;
    for (const f of files) { bytes += f.bytes || 0; if (f.kind === 'picture') pictures += 1; }
    return { bytes, pictures };
  }, [files]);
  const shown = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    return needle ? files.filter((f) => f.path.toLowerCase().includes(needle)) : files;
  }, [files, filter]);

  const subtitle = files.length
    ? [plural(files.length, 'file'), totals.pictures ? plural(totals.pictures, 'picture') : '', totals.bytes ? formatBytes(totals.bytes) : ''].filter(Boolean).join(' · ')
    : 'PDFs, scans and photos of drawings';

  return (
    <section className={`be-panel pc-files${dragging && !locked ? ' is-dragging' : ''}`} aria-labelledby="pc-files-title">
      <header className="be-panel__head">
        <span className="be-panel__icon"><FileText size={17} /></span>
        <div className="be-panel__title">
          <h2 id="pc-files-title">Drawings</h2>
          <p>{subtitle}</p>
        </div>
        {files.length > 0 && !locked && (
          <button type="button" className="ui-icon-button ui-icon-button--danger" aria-label="Remove all files" title="Remove all files" onClick={clearFiles}><Trash2 size={16} /></button>
        )}
      </header>

      {locked ? (
        <p className="pc-locked" role="note">
          <Lock size={14} />
          {finished ? 'These files are converted. Press Convert more to start a new batch.' : 'The list is locked while the files are converted.'}
        </p>
      ) : (
        <>
          <div className="be-files__add">
            <button type="button" className="ui-button ui-button--sm be-add" onClick={onAddFiles} disabled={Boolean(adding)}>
              {adding === 'files' ? <Loader2 size={15} className="animate-spin" /> : <FilePlus2 size={15} />} Add files
            </button>
            <button type="button" className="ui-button ui-button--sm be-add" onClick={onAddFolder} disabled={Boolean(adding)}>
              {adding === 'folder' ? <Loader2 size={15} className="animate-spin" /> : <FolderPlus size={15} />} Add a folder
            </button>
          </div>
          <label className="be-check pc-files__sub">
            <input type="checkbox" checked={recursive} onChange={(e) => setOption('recursive', e.target.checked)} />
            <span>Include subfolders</span>
          </label>
        </>
      )}

      {files.length > 6 && (
        <div className="be-files__filter">
          <Search size={14} />
          <input className="be-input" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter files" aria-label="Filter files" />
          {filter && <button type="button" className="ui-icon-button" aria-label="Clear filter" onClick={() => setFilter('')}><X size={13} /></button>}
        </div>
      )}

      <div className="pc-files__scroll">
        {files.length > 0 && (
          <ul className="pc-files__list" aria-label="Files to convert">
            {shown.map((file) => <FileRow key={file.path} file={file} info={info[file.path]} locked={locked} onRemove={removeFile} />)}
          </ul>
        )}
        {!files.length && (
          <button type="button" className={`be-drop pc-drop${dragging ? ' is-over' : ''}`} onClick={onAddFiles} disabled={Boolean(adding) || locked}>
            <span className="be-drop__icon"><FolderPlus size={26} /></span>
            <strong>Drop PDFs, scans or photos here, or a whole folder</strong>
            <span>or click to pick files. PDF, PNG, JPG, TIFF, BMP and WEBP. Your files are only read, never changed.</span>
          </button>
        )}
        {files.length > 0 && !shown.length && <p className="be-muted be-files__none">No file matches “{filter}”.</p>}
      </div>
    </section>
  );
}
