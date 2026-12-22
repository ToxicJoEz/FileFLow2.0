// One file in the run: live status while it converts, then its DXF files, notes and any problems.
import React, { memo, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertTriangle, CheckCircle2, ChevronDown, Clock, ExternalLink, Eye, FileText, FolderOpen, Image as ImageIcon, Loader2, MinusCircle, XCircle,
} from 'lucide-react';
import { getPy } from '../../utils/pywebview';
import { baseName, fileNotes, formatDuration, pageList, plural, stem } from './cadUtils';

const STATUS = {
  waiting: { icon: Clock, tone: 'wait', label: 'Waiting' },
  reading: { icon: Loader2, tone: 'busy', label: 'Opening', spin: true },
  converting: { icon: Loader2, tone: 'busy', label: 'Converting', spin: true },
  done: { icon: CheckCircle2, tone: 'ok', label: 'Done' },
  partial: { icon: AlertTriangle, tone: 'warn', label: 'Some pages failed' },
  failed: { icon: XCircle, tone: 'bad', label: 'Failed' },
  stopped: { icon: MinusCircle, tone: 'wait', label: 'Stopped' },
};

async function call(name, path, onError) {
  try {
    const result = await (await getPy())[name](path);
    if (result && result.error) onError?.(result.error);
  } catch (error) {
    onError?.(error.message || 'That could not be opened.');
  }
}

function statusLine(file) {
  const finished = file.pagesDone + file.pagesFailed;
  switch (file.status) {
    case 'waiting': return file.pages ? `Waiting · ${plural(file.pages, 'page')}` : 'Waiting';
    case 'reading': return 'Opening the file…';
    case 'converting': return file.pages ? `${finished} of ${plural(file.pages, 'page')}` : 'Converting…';
    case 'done':
      return file.outputs.length === 1
        ? `${baseName(file.outputs[0])}${file.seconds ? ` · ${formatDuration(file.seconds)}` : ''}`
        : `${plural(file.outputs.length, 'DXF file')}${file.seconds ? ` · ${formatDuration(file.seconds)}` : ''}`;
    case 'partial': return `${file.pagesDone} of ${plural(file.pages, 'page')} converted · ${file.pagesFailed} could not be`;
    case 'failed': return file.error || 'The file could not be converted.';
    case 'stopped': return file.pagesDone ? `Stopped after ${file.pagesDone} of ${plural(file.pages, 'page')}` : 'Not converted: the run was stopped';
    default: return '';
  }
}

function Notes({ file, options }) {
  const { unsure, comments, scaleMissing, scales } = fileNotes(file, options);
  const notes = [];
  // Pages that failed in a file that otherwise worked: say which and why (same reason said once).
  if (file.status !== 'failed' && file.failures?.length) {
    const byReason = new Map();
    file.failures.forEach((f) => byReason.set(f.error, [...(byReason.get(f.error) || []), f.page]));
    byReason.forEach((pages, reason) => notes.push({ tone: 'bad', text: `${pageList(pages).replace(/^p/, 'P')} could not be converted: ${reason}` }));
  }
  if (file.renamed) {
    const shown = file.outputs[0] ? stem(baseName(file.outputs[0])).replace(/ - \d+$/, '') : '';
    notes.push({ tone: 'info', text: `A DXF with this name was already there, so the new ${file.pages === 1 ? 'one is' : 'ones are'} named “${shown || `${stem(file.name)} (2)`}”. Nothing was replaced.` });
  }
  if (unsure > 0) notes.push({ tone: 'warn', text: `${plural(unsure, 'word')} the text reader was unsure of ${unsure === 1 ? 'is' : 'are'} marked in the drawing. Worth a check.` });
  if (scaleMissing.length) notes.push({ tone: 'warn', text: `No scale found on ${pageList(scaleMissing)}, so ${scaleMissing.length === 1 ? 'it' : 'they'} stayed at paper size.` });
  if (scales.length) notes.push({ tone: 'info', text: `Sized from the sheet’s scale ${scales.join(', ')}.` });
  if (comments > 0 && options?.readPen) notes.push({ tone: 'info', text: `${plural(comments, 'pen mark-up')} became review comments.` });
  if (!notes.length) return null;
  return (
    <ul className="pc-notes">
      {notes.map((n) => <li key={n.text} className={`pc-note pc-note--${n.tone}`}>{n.tone === 'info' ? <CheckCircle2 size={13} /> : n.tone === 'bad' ? <XCircle size={13} /> : <AlertTriangle size={13} />}<span>{n.text}</span></li>)}
    </ul>
  );
}

// Every page of a file with several pages: its DXF, or why it failed.
function PageList({ file, onError, onPreview }) {
  const rows = [
    ...(file.details || []).map((d) => ({ page: d.page, dxf: d.dxf, scan: d.scan, unsure: d.unsure, seconds: d.seconds })),
    ...(file.failures || []).map((f) => ({ page: f.page, error: f.error })),
  ].sort((a, b) => a.page - b.page);
  return (
    <ol className="pc-pages">
      {rows.map((r) => (
        <li key={r.page} className={r.error ? 'is-bad' : ''}>
          <span className="pc-pages__num">Page {r.page}</span>
          {r.error ? (
            <span className="pc-pages__error">{r.error}</span>
          ) : (
            <>
              <span className="pc-pages__name" title={r.dxf}>{baseName(r.dxf)}</span>
              {r.scan && <span className="pc-chip pc-chip--sm">scan</span>}
              {r.unsure > 0 && <span className="pc-chip pc-chip--sm pc-chip--warn" title="Words the text reader was unsure of, marked in the drawing">{r.unsure} unsure</span>}
              <span className="pc-pages__actions">
                <button type="button" className="ui-icon-button" aria-label={`Preview page ${r.page}`} title="Preview" onClick={() => onPreview(file, r.page)}><Eye size={14} /></button>
                <button type="button" className="ui-icon-button" aria-label={`Open page ${r.page} DXF`} title="Open the DXF" onClick={() => call('open_file', r.dxf, onError)}><ExternalLink size={14} /></button>
                <button type="button" className="ui-icon-button" aria-label={`Show page ${r.page} DXF in its folder`} title="Show in folder" onClick={() => call('show_in_explorer', r.dxf, onError)}><FolderOpen size={14} /></button>
              </span>
            </>
          )}
        </li>
      ))}
    </ol>
  );
}

function CadResultRow({ file, options, onError, onPreview }) {
  const [open, setOpen] = useState(false);
  const meta = STATUS[file.status] || STATUS.waiting;
  const Icon = meta.icon;
  const KindIcon = file.kind === 'picture' ? ImageIcon : FileText;
  const live = file.status === 'converting' || file.status === 'reading';
  const fraction = file.pages ? (file.pagesDone + file.pagesFailed) / file.pages : 0;
  const many = file.pages > 1 || file.outputs.length > 1;
  const ended = !['waiting', 'reading', 'converting'].includes(file.status);
  const listId = `pc-pages-${file.index}`;

  return (
    <li className={`pc-result pc-result--${meta.tone}`}>
      <span className="pc-result__icon" title={meta.label}><Icon size={17} className={meta.spin ? 'animate-spin' : undefined} aria-hidden="true" /><span className="sr-only">{meta.label}</span></span>
      <div className="pc-result__main">
        <div className="pc-result__head">
          <KindIcon size={14} className="pc-result__kind" aria-hidden="true" />
          <strong title={file.path}>{file.name}</strong>
          {file.kind === 'picture'
            ? <span className="pc-chip pc-chip--sm">picture</span>
            : file.scanned > 0 && <span className="pc-chip pc-chip--sm">{file.scanned === file.pages && file.pages > 1 ? 'all scanned' : `${file.scanned} scanned`}</span>}
          {file.renamed && <span className="pc-chip pc-chip--sm pc-chip--info">new name</span>}
        </div>
        <p className={`pc-result__line${file.status === 'failed' ? ' is-bad' : ''}`}>{statusLine(file)}</p>
        {live && file.pages > 0 && (
          <div className="pc-minibar" aria-hidden="true"><i style={{ transform: `scaleX(${fraction})` }} /></div>
        )}
        {ended && <Notes file={file} options={options} />}
      </div>
      <div className="pc-result__actions">
        {file.outputs.length > 0 && (
          <button type="button" className="ui-button ui-button--sm" onClick={() => onPreview(file, file.details?.[0]?.page || 1)} aria-label={`Preview ${file.name}`}>
            <Eye size={14} /> Preview
          </button>
        )}
        {many && ended && (file.outputs.length > 0 || file.failures?.length > 0) && (
          <button type="button" className="ui-button ui-button--sm ui-button--ghost" aria-expanded={open} aria-controls={listId} onClick={() => setOpen(!open)}>
            <ChevronDown size={14} className={`pc-chev${open ? ' is-open' : ''}`} /> {open ? 'Hide pages' : 'Pages'}
          </button>
        )}
        {file.outputs.length === 1 && !many && (
          <button type="button" className="ui-icon-button" title="Open the DXF" aria-label={`Open the DXF of ${file.name}`} onClick={() => call('open_file', file.outputs[0], onError)}>
            <ExternalLink size={16} />
          </button>
        )}
        {file.outputs.length > 0 && (
          <button type="button" className="ui-icon-button" title="Show in folder" aria-label={`Show the DXF files of ${file.name} in their folder`} onClick={() => call('show_in_explorer', file.outputs[0], onError)}>
            <FolderOpen size={16} />
          </button>
        )}
      </div>
      <AnimatePresence initial={false}>
        {open && many && (
          <motion.div id={listId} className="pc-collapse pc-result__pages" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }}>
            <PageList file={file} onError={onError} onPreview={onPreview} />
          </motion.div>
        )}
      </AnimatePresence>
    </li>
  );
}

// Rows only redraw when their own file changed (a run sends every file on every update).
const same = (a, b) => a.options === b.options && a.onError === b.onError && a.onPreview === b.onPreview && a.file.status === b.file.status
  && a.file.pagesDone === b.file.pagesDone && a.file.pagesFailed === b.file.pagesFailed && a.file.pages === b.file.pages
  && a.file.outputs.length === b.file.outputs.length && a.file.renamed === b.file.renamed && a.file.error === b.file.error
  && a.file.scanned === b.file.scanned && a.file.seconds === b.file.seconds && a.file.failures === b.file.failures && a.file.details === b.file.details;

export default memo(CadResultRow, same);
