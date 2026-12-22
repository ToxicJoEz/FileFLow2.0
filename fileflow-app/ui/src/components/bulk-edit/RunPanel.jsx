// "Run on N files": where the copies go, then live progress and a result for every file.
import React, { useMemo } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertTriangle, CheckCircle2, ExternalLink, FolderOpen, FolderOutput, Loader2, MinusCircle, Play, Square, XCircle,
} from 'lucide-react';
import Modal from '../common/Modal';
import { useBulkEditStore } from '../../store/useBulkEditStore';
import { getPy } from '../../utils/pywebview';
import { formatBytes, plural } from './bulkUtils';

function previewName(pattern, sample) {
  const stem = (sample || 'Report').replace(/\.pdf$/i, '');
  const today = new Date().toISOString().slice(0, 10);
  const name = (pattern || '{name}').replaceAll('{name}', stem).replaceAll('{date}', today).replace(/[<>:"/\\|?*]/g, '_').trim() || stem;
  return `${name}.pdf`;
}

function ResultRow({ result }) {
  const open = async (path) => (await getPy()).open_file(path);
  const reveal = async (path) => (await getPy()).show_in_explorer(path);
  let icon = <CheckCircle2 size={16} />;
  let tone = 'ok';
  let text = result.matches ? plural(result.matches, 'match', 'matches') : 'Done';
  if (result.status === 'failed') { icon = <XCircle size={16} />; tone = 'bad'; text = result.error; }
  else if (!result.changed) { icon = <MinusCircle size={16} />; tone = 'none'; text = 'Nothing matched, copied as is'; }
  else if (result.skipped || result.overlaps) { icon = <AlertTriangle size={16} />; tone = 'warn'; }
  const warnings = [];
  if (result.status !== 'failed') {
    if (result.skipped) warnings.push(`${result.skipped} left unchanged`);
    if (result.overlaps) warnings.push(`${result.overlaps} overlapping`);
    if (result.signed) warnings.push('signature removed');
    (result.notes || []).forEach((n) => warnings.push(n));
  }
  return (
    <motion.li className={`be-result be-result--${tone}`} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.18 }}>
      <span className="be-result__icon">{icon}</span>
      <span className="be-result__text">
        <strong title={result.path}>{result.name}</strong>
        <span>{text}{warnings.length ? ` · ${warnings.join(' · ')}` : ''}</span>
      </span>
      {result.output && (
        <span className="be-result__actions">
          <button type="button" className="ui-icon-button" title="Open the edited copy" onClick={() => open(result.output)}><ExternalLink size={15} /></button>
          <button type="button" className="ui-icon-button" title="Show in folder" onClick={() => reveal(result.output)}><FolderOpen size={15} /></button>
        </span>
      )}
    </motion.li>
  );
}

export default function RunPanel({ open, onClose, job, onStart, onCancel, onChooseFolder, filesCount, sample, unapplied = 0 }) {
  const output = useBulkEditStore((s) => s.output);
  const { setOutput } = useBulkEditStore.getState();
  const running = job?.state === 'running';
  const finished = job && job.state !== 'running';
  const results = useMemo(() => [...(job?.allResults || [])].reverse(), [job]);
  const percent = job?.total ? Math.round((job.done / job.total) * 100) : 0;

  return (
    <Modal isOpen={open} onClose={running ? undefined : onClose} showCloseButton={!running} title={job ? (running ? 'Editing your PDFs…' : job.state === 'cancelled' ? 'Stopped' : 'Finished') : `Run on ${plural(filesCount, 'file')}`} className="be-run-modal">
      {!job && (
        <div className="be-run">
          <div className="be-field be-field--wide">
            <span className="be-field__label">Save the edited copies in</span>
            <div className="be-run__folder">
              <span className="be-run__path" title={output.folder}><FolderOutput size={16} /> {output.folder || 'Choose a folder'}</span>
              <button type="button" className="ui-button ui-button--sm" onClick={onChooseFolder}>Choose…</button>
            </div>
          </div>
          <label className="be-field be-field--wide">
            <span className="be-field__label">File names<em>{'{name}'} is the original name, {'{date}'} is today</em></span>
            <input className="be-input" value={output.pattern} onChange={(e) => setOutput({ pattern: e.target.value })} placeholder="{name} (edited)" spellCheck={false} />
            <span className="be-help">For example: <strong>{previewName(output.pattern, sample)}</strong></span>
          </label>
          <label className="be-check"><input type="checkbox" checked={output.keepFolders} onChange={(e) => setOutput({ keepFolders: e.target.checked })} /><span>Keep the subfolders of added folders</span></label>
          <label className="be-check"><input type="checkbox" checked={output.skipUnchanged} onChange={(e) => setOutput({ skipUnchanged: e.target.checked })} /><span>Skip files where nothing changes</span></label>
          {unapplied > 0 && (
            <p className="be-help be-run__unapplied"><AlertTriangle size={14} /> {unapplied === 1 ? '1 rule is' : `${unapplied} rules are`} not applied, so {unapplied === 1 ? 'it only finds' : 'they only find'} and will change nothing. Close this and press Apply change on {unapplied === 1 ? 'it' : 'them'} if you want the change.</p>
          )}
          <p className="be-help be-run__safe"><CheckCircle2 size={14} /> Your original files are never changed, and no existing file is ever replaced: if a name is taken, the copy gets (2), (3)…</p>
          <div className="ui-modal__actions">
            <button type="button" className="ui-button" onClick={onClose}>Cancel</button>
            <button type="button" className="ui-button ui-button--gold" onClick={onStart} disabled={!output.folder}><Play size={15} /> Start</button>
          </div>
        </div>
      )}
      {job && (
        <div className="be-run">
          <div className="be-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
            <motion.i animate={{ width: `${percent}%` }} transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }} className={finished ? 'is-done' : ''} />
          </div>
          <div className="be-run__status">
            {running ? <Loader2 size={15} className="animate-spin" /> : job.totals.failed ? <AlertTriangle size={15} /> : <CheckCircle2 size={15} />}
            <span>
              {running
                ? <>File {Math.min(job.done + 1, job.total)} of {job.total}{job.current ? <>: <strong>{job.current}</strong>{job.page ? `, page ${job.page}` : ''}</> : null}</>
                : <>{plural(job.totals.written, 'copy', 'copies')} saved{job.totals.failed ? `, ${job.totals.failed} could not be edited` : ''}{job.totals.unchanged ? `, ${job.totals.unchanged} had nothing to change` : ''} · {job.elapsed}s</>}
            </span>
          </div>
          {finished && (job.totals.skipped > 0 || job.totals.overlaps > 0) && (
            <p className="be-alert be-alert--soft"><AlertTriangle size={14} />
              {job.totals.skipped > 0 && `${plural(job.totals.skipped, 'piece')} of text stayed as it was because the change would have overlapped other content. `}
              {job.totals.overlaps > 0 && `${plural(job.totals.overlaps, 'piece')} now overlap other content. `}
              Open those files to check them.
            </p>
          )}
          <ul className="be-results">
            <AnimatePresence initial={false}>{results.map((r) => <ResultRow key={`${r.index}-${r.path}`} result={r} />)}</AnimatePresence>
          </ul>
          <div className="ui-modal__actions">
            {running
              ? <button type="button" className="ui-button ui-button--danger" onClick={onCancel}><Square size={14} /> Stop after this file</button>
              : <>
                {job.output && <button type="button" className="ui-button" onClick={async () => (await getPy()).open_file(job.output)}><FolderOpen size={15} /> Open the folder</button>}
                <button type="button" className="ui-button ui-button--gold" onClick={onClose}>Done</button>
              </>}
          </div>
          {finished && job.totals.written > 0 && <p className="be-help be-run__where">Saved in {job.output} · {formatBytes((job.allResults || []).reduce((s, r) => s + (r.bytesOut || 0), 0))}</p>}
        </div>
      )}
    </Modal>
  );
}
