// Right column: before a run, what to expect; during a run, overall progress and every file live;
// afterwards, the summary and each file's DXF files.
import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle, CheckCircle2, Clock, DraftingCompass, FolderOpen, Loader2, MinusCircle, RotateCcw, ScanLine, Square, XCircle, Zap,
} from 'lucide-react';
import PillTabs from '../common/PillTabs';
import CadResultRow from './CadResultRow';
import { formatDuration, formatLeft, isActive, plural } from './cadUtils';

const COLOUR_NAMES = { smart: 'Colours to suit the screen', black: 'Black lines', white: 'White lines', pdf: 'Colours as in the PDF' };
const SCALE_NAMES = { paper: 'Paper size', drawing: 'Real size from the sheet' };

// A clock for the times shown during a run, so they move between updates from the engine.
function useNow(active) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return undefined;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active]);
  return now;
}

function Idle() {
  return (
    <div className="pc-idle">
      <span className="ui-empty__icon"><DraftingCompass size={26} /></span>
      <h3>Every page becomes one DXF file</h3>
      <p>Add drawings on the left, check the settings, then press Convert. Progress and the finished files show here.</p>
      <ul className="pc-idle__facts">
        <li><Zap size={16} /><span><strong>Drawn PDFs</strong> take a few seconds a page, several pages at once.</span></li>
        <li><ScanLine size={16} /><span><strong>Scans and photos</strong> take about 10 to 30 seconds a page, one at a time, while their lines are traced and their text is read.</span></li>
        <li><Clock size={16} /><span>You can switch to other tools while it runs. Come back here to see how it is going.</span></li>
      </ul>
    </div>
  );
}

function headline(job) {
  if (job.state === 'stopping') return { icon: Loader2, spin: true, tone: 'busy', text: 'Stopping after the pages in progress…' };
  if (job.state === 'running') return job.phase === 'reading'
    ? { icon: Loader2, spin: true, tone: 'busy', text: 'Getting files ready…' }
    : { icon: Loader2, spin: true, tone: 'busy', text: job.phase === 'finishing' ? 'Finishing…' : 'Converting…' };
  if (job.state === 'failed') return { icon: XCircle, tone: 'bad', text: 'The conversion stopped' };
  if (job.state === 'cancelled') return { icon: MinusCircle, tone: 'wait', text: 'Stopped' };
  const problems = job.pagesFailed > 0 || job.counts.failed > 0;
  return { icon: problems ? AlertTriangle : CheckCircle2, tone: problems ? 'warn' : 'ok', text: problems ? 'Finished, with some problems' : 'Finished' };
}

// "38 DXF files from 12 files in 1 min 12 s. 2 pages could not be converted."
function summary(job) {
  const made = job.files.filter((f) => f.outputs.length).length;
  const parts = [`${plural(job.dxfs, 'DXF file')} from ${plural(made, 'file')} in ${formatDuration(job.elapsed)}.`];
  const failedFiles = job.files.filter((f) => f.status === 'failed').length;
  const failedPages = job.files.filter((f) => f.status !== 'failed').reduce((s, f) => s + f.pagesFailed, 0);
  if (failedFiles) parts.push(`${plural(failedFiles, 'file')} could not be converted.`);
  if (failedPages) parts.push(`${plural(failedPages, 'page')} could not be converted.`);
  const notDone = job.files.filter((f) => f.status === 'stopped' && !f.pagesDone).length;
  if (job.state === 'cancelled' && notDone) parts.push(`${plural(notDone, 'file')} ${notDone === 1 ? 'was' : 'were'} not converted.`);
  return parts.join(' ');
}

// A new name ("(2)") is shown on the row but is not a problem, so it does not count here.
const needsLook = (f) => ['failed', 'partial', 'stopped'].includes(f.status)
  || (f.details || []).some((d) => d.unsure > 0 || d.drawing_scale === 'not found');

export default function CadRunPanel({ job, onStop, onOpenFolder, onRetry, retryCount, onError, onPreview, panelRef }) {
  const active = isActive(job);
  const now = useNow(active);
  const jobId = job?.job;
  // Which files to show; a new run starts with all of them.
  const [shown, setShown] = useState({ job: null, view: 'all' });
  const view = shown.job === jobId ? shown.view : 'all';
  const setView = (next) => setShown({ job: jobId, view: next });
  // Options never change during a run; one copy keeps the rows from redrawing on every update.
  const options = useMemo(() => job?.options || {}, [jobId]); // eslint-disable-line react-hooks/exhaustive-deps

  const look = useMemo(() => (job ? job.files.filter(needsLook) : []), [job]);
  // Rows stay in the order the files were added: a row never moves while the run goes on,
  // so the list does not jump under the pointer. Files that need a look have their own tab.
  const rows = view === 'look' ? look : job?.files || [];

  if (!job) {
    return (
      <section className="be-panel pc-run" aria-labelledby="pc-run-title" ref={panelRef}>
        <header className="be-panel__head">
          <span className="be-panel__icon"><CheckCircle2 size={17} /></span>
          <div className="be-panel__title"><h2 id="pc-run-title">Results</h2><p>Nothing converted yet</p></div>
        </header>
        <Idle />
      </section>
    );
  }

  const head = headline(job);
  const HeadIcon = head.icon;
  const since = active && job._at ? (now - job._at) / 1000 : 0;
  const elapsed = job.elapsed + since;
  const left = active && job.state === 'running' && job.eta != null ? Math.max(0, job.eta - since) : null;
  const reading = job.phase === 'reading' && active;
  const pagesFinished = job.pagesDone + job.pagesFailed;
  const percent = Math.round((job.progress || 0) * 100);
  const readPercent = job.total ? Math.round(((job.filesRead ?? 0) / job.total) * 100) : 0;
  const filesEnded = job.files.filter((f) => !['waiting', 'reading', 'converting'].includes(f.status)).length;
  const working = job.files.filter((f) => f.status === 'converting');
  const finished = !active;

  return (
    <section className="be-panel pc-run" aria-labelledby="pc-run-title" ref={panelRef}>
      <header className="be-panel__head">
        <span className="be-panel__icon"><CheckCircle2 size={17} /></span>
        <div className="be-panel__title">
          <h2 id="pc-run-title">{finished ? 'Results' : 'Progress'}</h2>
          <p>{plural(job.total, 'file')}{job.pagesTotal ? ` · ${plural(job.pagesTotal, 'page')}` : ''}</p>
        </div>
        {active && (
          <button type="button" className="ui-button ui-button--sm ui-button--danger" onClick={onStop} disabled={job.state === 'stopping'}>
            {job.state === 'stopping' ? <Loader2 size={14} className="animate-spin" /> : <Square size={13} />} {job.state === 'stopping' ? 'Stopping…' : 'Stop'}
          </button>
        )}
      </header>

      <div className={`pc-progress pc-progress--${head.tone}`}>
        <div className="pc-progress__title">
          <HeadIcon size={17} className={head.spin ? 'animate-spin' : undefined} aria-hidden="true" />
          <strong>{head.text}</strong>
          {active && !reading && <span className="pc-progress__pct">{percent}%</span>}
        </div>
        {/* While files are opened the bar counts files (lighter); then it counts the work on pages. */}
        <div className={`pc-bar${reading ? ' is-reading' : ''}${finished ? ` is-${head.tone}` : ''}`} role="progressbar" aria-label="Conversion progress"
          aria-valuemin={0} aria-valuemax={100} aria-valuenow={reading ? readPercent : percent}
          aria-valuetext={reading ? `Getting files ready, ${job.filesRead ?? 0} of ${job.total}` : `${percent} percent`}>
          <i style={{ transform: `scaleX(${reading ? readPercent / 100 : finished && job.state === 'done' ? 1 : job.progress || 0})` }} />
        </div>
        {active ? (
          <div className="pc-progress__facts">
            {reading
              ? <span><strong>{(job.filesRead ?? 0).toLocaleString()}</strong> of {plural(job.total, 'file')} ready{job.current?.name ? <> · opening <strong>{job.current.name}</strong></> : null}</span>
              : <span><strong>{pagesFinished.toLocaleString()}</strong> of {plural(job.pagesTotal, 'page')}</span>}
            {!reading && <span>{filesEnded} of {plural(job.total, 'file')} finished</span>}
            {left != null && <span>{left > 0 ? formatLeft(left) : 'almost done'}</span>}
            <span>{formatDuration(elapsed)} so far</span>
          </div>
        ) : (
          <p className="pc-progress__summary">{job.state === 'failed' ? job.error || 'Something went wrong.' : summary(job)}</p>
        )}
        {active && working.length > 0 && (
          <p className="pc-progress__now">Now: {working.slice(0, 3).map((f) => f.name).join(', ')}{working.length > 3 ? ` and ${working.length - 3} more` : ''}</p>
        )}
        {finished && (
          <div className="pc-progress__foot">
            <ul className="pc-used" aria-label="Settings used">
              <li>{job.output?.mode === 'folder' ? 'In one folder' : 'Next to each file'}</li>
              <li>{COLOUR_NAMES[options.colours] || 'Colours to suit the screen'}</li>
              <li>{options.scale === 'factor' ? `Multiplied by ${options.scaleFactor}` : SCALE_NAMES[options.scale] || 'Paper size'}</li>
              {options.readScans === false && <li>Scans kept as pictures</li>}
            </ul>
            <div className="pc-progress__actions">
              {retryCount > 0 && (
                <button type="button" className="ui-button ui-button--sm" onClick={onRetry}><RotateCcw size={14} /> Try {plural(retryCount, 'file')} again</button>
              )}
              {job.output?.mode === 'folder' && job.output.folder && job.dxfs > 0 && (
                <button type="button" className="ui-button ui-button--sm" onClick={onOpenFolder}><FolderOpen size={14} /> Open the folder</button>
              )}
            </div>
          </div>
        )}
      </div>

      {(look.length > 0 && job.total > 1) && (
        <div className="pc-run__tabs">
          <PillTabs id="pc-results-view" choice label="Which files to show" items={[
            { key: 'all', label: 'All files', badge: job.total },
            { key: 'look', label: 'Need a look', badge: look.length },
          ]} value={view} onChange={setView} className="pc-pills pc-pills--tabs" />
        </div>
      )}

      <ul className="pc-results" aria-label="Files in this run">
        {rows.map((file) => <CadResultRow key={`${job.job}-${file.index}`} file={file} options={options} onError={onError} onPreview={onPreview} />)}
      </ul>
    </section>
  );
}
