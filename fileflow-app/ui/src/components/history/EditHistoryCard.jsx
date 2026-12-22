import React from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { AlertTriangle, ArrowRight, CheckCircle2, ChevronDown, CircleSlash, Clock3, DraftingCompass, ExternalLink, FilePen, FolderOpen, Layers, ListChecks, Timer, XCircle } from 'lucide-react';
import { fileName, parentFolder } from '../../services/history.service';
import { useEditDetail } from '../../hooks/queries';
import { duration, relative } from '../dashboard/dashFormat';
import { EDIT_WORDS } from '../dashboard/EditStats';
import { cadDestination, cadFacts, cadFileLine, cadProblem, cadSettings, cadTitle } from './cadHistory';

export const EDIT_KINDS = {
  single: {name: 'PDF Editor', hint: 'One file', icon: FilePen},
  run: {name: 'Bulk edit', hint: 'Copies saved', icon: Layers},
  scan: {name: 'Bulk check', hint: 'Nothing saved', icon: ListChecks},
  cad: {name: 'PDF to CAD', hint: 'DXF drawings', icon: DraftingCompass},
};
export const editKind = item => item.kind === 'single' ? 'single' : item.kind === 'cad' ? 'cad' : item.mode === 'scan' ? 'scan' : 'run';

const api = () => window.pywebview?.api;
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const SIZE_OPS = {eq: '', gt: 'over ', lt: 'under ', gte: 'at least ', lte: 'at most ', between: ''};

// One plain sentence per bulk rule, with the words the user typed (this stays on the PC).
export function describeRule(rule) {
  const what = rule.find ? `"${rule.find}"` : rule.find_size ? `${SIZE_OPS[rule.find_size.op] || ''}${rule.find_size.value} pt text` : 'matching text';
  switch (rule.type) {
    case 'replace': return `Replace ${what} with "${rule.replace || ''}"`;
    case 'delete': return `Delete ${what}`;
    case 'move': return `Move ${what}`;
    case 'find': return `Find ${what}`;
    default: {
      const changes = [rule.to_size && `${rule.to_size.mode === 'set' ? '' : rule.to_size.mode === 'add' ? '+' : '×'}${rule.to_size.value}${rule.to_size.mode === 'scale' ? '%' : ' pt'}`,
        rule.to_color, rule.to_font, rule.to_bold === true && 'bold', rule.to_bold === false && 'not bold', rule.to_italic === true && 'italic', rule.to_italic === false && 'not italic'].filter(Boolean);
      return `Format ${what}${changes.length ? `: ${changes.join(', ')}` : ''}`;
    }
  }
}
export const describeStep = step => {
  const name = EDIT_WORDS[step.kind] || 'Page step';
  return step.text && step.kind !== 'pageNumbers' ? `${name}: "${step.text}"` : name;
};

function Opener({path, exists, label = 'Open', folder = false}) {
  return <button type="button" className="ui-button ui-button--sm" disabled={!exists} title={exists ? path : 'No longer on this PC'}
    onClick={event => { event.stopPropagation(); folder ? api()?.show_in_explorer(path) : api()?.open_file(path); }}>
    {folder ? <FolderOpen size={14} aria-hidden="true"/> : <ExternalLink size={14} aria-hidden="true"/>}{label}
  </button>;
}

function SingleDetail({item}) {
  const counts = Object.entries(item.counts || {}).sort((a, b) => b[1] - a[1]);
  return <div className="ehist__detail">
    <dl className="ehist__facts">
      <div><dt>Original</dt><dd title={item.source}>{fileName(item.source) || '—'} {!item.sourceExists && <small>(no longer on this PC)</small>}</dd></div>
      <div><dt>Saved as</dt><dd title={item.output}>{fileName(item.output) || '—'} <small>{parentFolder(item.output)}</small></dd></div>
      <div><dt>Pages</dt><dd>{item.pagesIn} → {item.pagesOut}{item.pagesChanged ? ` · ${plural(item.pagesChanged, 'page')} changed` : ''}</dd></div>
    </dl>
    {counts.length > 0 && <div className="hsearch__opts">{counts.map(([key, n]) => <span key={key}>{EDIT_WORDS[key] || key}{n > 1 ? ` ×${n}` : ''}</span>)}</div>}
    {item.texts?.length > 0 && <ul className="ehist__texts">{item.texts.map((text, index) => <li key={index}>
      <small>{text.kind === 'added' ? 'Added' : `Edited${text.page ? ` on page ${text.page}` : ''}`}</small><q>{text.text}</q>
    </li>)}</ul>}
    {item.error && <p className="ehist__error"><AlertTriangle size={14} aria-hidden="true"/>{item.error}</p>}
  </div>;
}

function BulkDetail({item}) {
  const detail = useEditDetail(item.id, true);
  const files = detail.data?.files || item.files || [];
  return <div className="ehist__detail">
    {(item.rules?.length > 0 || item.steps?.length > 0) && <ol className="ehist__recipe">
      {item.rules?.map((rule, index) => <li key={`r${index}`}>{describeRule(rule)}</li>)}
      {item.steps?.map((step, index) => <li key={`s${index}`}>{describeStep(step)}</li>)}
    </ol>}
    {detail.isError && <p className="ehist__error"><AlertTriangle size={14} aria-hidden="true"/>{detail.error.message}</p>}
    <ul className="ehist__files">
      {files.map(file => <li key={file.path} className={file.status === 'failed' ? 'is-failed' : ''}>
        {file.status === 'failed' ? <XCircle size={14} className="ehist__bad" aria-label="Failed"/> : file.changed ? <CheckCircle2 size={14} className="ehist__ok" aria-label="Changed"/> : <span className="ehist__same" aria-label="Unchanged">=</span>}
        <span className="ehist__file"><strong title={file.path}>{fileName(file.path)}</strong>
          <small>{file.status === 'failed' ? file.error : `${file.matches ? `${plural(file.matches, 'match')} · ` : ''}${file.changed ? `${plural(file.pagesChanged || 0, 'page')} changed` : 'unchanged'}${file.overlaps ? ` · ${file.overlaps} would overlap` : ''}`}</small></span>
        <span className="ehist__fileacts">
          {file.output && <Opener path={file.output} exists={file.outputExists ?? true} label="Open copy"/>}
          <Opener path={file.path} exists={file.exists ?? true} label="Original" folder/>
        </span>
      </li>)}
    </ul>
    {detail.isFetching && !detail.data && item.moreFiles > 0 && <p className="ehist__note">Loading {item.moreFiles} more files…</p>}
    {files.length < item.fileCount && !detail.isFetching && <p className="ehist__note">The first {files.length} of {item.fileCount} files are kept.</p>}
  </div>;
}

const CAD_ICONS = {done: CheckCircle2, partial: AlertTriangle, failed: XCircle, stopped: CircleSlash};
const CAD_STATUS = {done: 'Converted', partial: 'Partly converted', failed: 'Failed', stopped: 'Stopped'};

// What a conversion's file row offers: the DXF file itself when there is one, else its folder, and the original.
function CadFileActions({file}) {
  const output = file.openOutput || file.outputs?.[0];
  const many = (file.outputCount || 0) > 1;
  return <span className="ehist__fileacts">
    {output && (many ? <Opener path={output} exists={file.outputExists ?? true} label="Show DXF files" folder/>
      : <Opener path={output} exists={file.outputExists ?? true} label="Open DXF"/>)}
    <Opener path={file.path} exists={file.exists ?? true} label="Original" folder/>
  </span>;
}

function CadDetail({item}) {
  const detail = useEditDetail(item.id, true);
  const files = detail.data?.files || item.files || [];
  const totals = item.totals || {};
  return <div className="ehist__detail">
    <dl className="ehist__facts">
      <div><dt>DXF files went</dt><dd title={item.output?.folder || ''}>{cadDestination(item)}{item.output?.folder ? <small> · {fileName(item.output.folder)}</small> : null}</dd></div>
      <div><dt>Pages</dt><dd>{totals.pages || 0} → {plural(totals.dxfs || 0, 'DXF file')}{totals.scanned ? ` · ${totals.scanned} scanned` : ''}</dd></div>
      {totals.texts > 0 && <div><dt>Text</dt><dd>{plural(totals.texts, 'text')}{totals.unsure ? <small> · {plural(totals.unsure, 'word')} to check</small> : null}</dd></div>}
    </dl>
    {item.error && <p className="ehist__error"><AlertTriangle size={14} aria-hidden="true"/>{item.error}</p>}
    {detail.isError && <p className="ehist__error"><AlertTriangle size={14} aria-hidden="true"/>{detail.error.message}</p>}
    <ul className="ehist__files">
      {files.map(file => {
        const Icon = CAD_ICONS[file.status] || CircleSlash;
        return <li key={file.path} className={`${file.status === 'failed' ? 'is-failed' : ''}${file.failures?.length ? ' has-failures' : ''}`}>
          <Icon size={14} className={file.status === 'done' ? 'ehist__ok' : file.status === 'stopped' ? 'ehist__muted' : 'ehist__bad'} aria-label={CAD_STATUS[file.status] || 'Stopped'}/>
          <span className="ehist__file"><strong title={file.path}>{fileName(file.path)}</strong><small>{cadFileLine(file)}</small>
            {file.status !== 'failed' && file.failures?.length > 0 && <small className="ehist__pagefail">
              {file.failures.slice(0, 3).map(failure => `Page ${failure.page}: ${failure.error}`).join(' · ')}{file.failures.length > 3 ? ` · and ${file.failures.length - 3} more` : ''}</small>}</span>
          <CadFileActions file={file}/>
        </li>;
      })}
    </ul>
    {detail.isFetching && !detail.data && item.moreFiles > 0 && <p className="ehist__note">Loading {item.moreFiles} more files…</p>}
    {files.length < item.fileCount && !detail.isFetching && <p className="ehist__note">{files.length} of {item.fileCount} files are kept here, files with a problem first.</p>}
  </div>;
}

// One PDF history entry: a coloured box for the kind (PDF Editor, bulk run, bulk check, PDF to CAD), what was
// edited or converted, how it went, and buttons to open the result. Click the card to see every detail.
export default function EditHistoryCard({item, expanded, onToggle, compact = false}) {
  const reduced = useReducedMotion();
  const kind = editKind(item);
  const {name, hint, icon: Icon} = EDIT_KINDS[kind];
  const totals = item.totals || {};
  const failed = item.kind === 'single' ? item.status === 'failed' : item.kind === 'cad' ? cadProblem(item) : (totals.failed || 0) > 0;
  const toggle = event => { if (!event.target.closest('button, a, input')) onToggle(); };
  const changesLine = item.kind === 'cad' ? cadSettings(item) : item.kind === 'single'
    ? Object.entries(item.counts || {}).sort((a, b) => b[1] - a[1]).slice(0, 4).map(([key, n]) => `${EDIT_WORDS[key] || key}${n > 1 ? ` ×${n}` : ''}`)
    : [...(item.rules || []).slice(0, 2).map(describeRule), ...(item.steps || []).slice(0, 2).map(describeStep)];
  return <li className={`hsearch ehist ehist--${kind}${expanded ? ' is-open' : ''}${compact ? ' hsearch--compact' : ''} is-clickable`}>
    <div className="hsearch__row" onClick={toggle}>
      <span className="hsearch__mode" title={hint}><Icon size={compact ? 16 : 19} aria-hidden="true"/><span><b>{name}</b>{!compact && <small>{hint}</small>}</span></span>
      <span className="hsearch__body">
        <span className="ehist__title">{item.kind === 'single'
          ? <><strong title={item.source}>{fileName(item.source) || 'PDF'}</strong>{item.output && <><ArrowRight size={14} aria-hidden="true"/><span title={item.output}>{fileName(item.output)}</span></>}</>
          : item.kind === 'cad' ? <strong>{cadTitle(item)}{item.output?.folder ? <span className="ehist__to"> in {fileName(item.output.folder)}</span> : null}</strong>
          : <strong>{plural(item.fileCount || 0, 'file')}{item.output?.folder ? <span className="ehist__to"> → {fileName(item.output.folder)}</span> : null}</strong>}</span>
        <span className="hsearch__meta">
          <span className={failed ? 'is-warn' : ''}>{failed ? <AlertTriangle size={13} aria-hidden="true"/> : <CheckCircle2 size={13} aria-hidden="true"/>}
            {item.kind === 'single' ? (item.status === 'failed' ? 'Not saved' : `Saved · ${plural(item.pagesOut || 0, 'page')}`)
              : item.kind === 'cad' ? (cadFacts(item).join(' · ') || 'Every page converted')
              : `${totals.changed || 0} changed · ${totals.unchanged || 0} unchanged${totals.failed ? ` · ${totals.failed} failed` : ''}${item.state === 'cancelled' ? ' · stopped' : ''}`}</span>
          <span><Clock3 size={13} aria-hidden="true"/>{relative(item.at * 1000)}</span>
          {item.durationMs != null && <span><Timer size={13} aria-hidden="true"/>{duration(item.durationMs)}</span>}
        </span>
        {changesLine.length > 0 && <span className="hsearch__opts">{changesLine.map((text, index) => <span key={index} title={text}>{text}</span>)}</span>}
      </span>
      <span className="hsearch__side">
        <button type="button" className="hsearch__found" aria-expanded={expanded} onClick={event => { event.stopPropagation(); onToggle(); }} title="Show every detail">
          {item.kind === 'single' ? <><b>{Object.values(item.counts || {}).reduce((sum, n) => sum + n, 0)}</b><span>changes</span></>
            : item.kind === 'cad' ? <><b>{totals.dxfs || 0}</b><span>{totals.dxfs === 1 ? 'DXF file' : 'DXF files'}</span></>
            : <><b>{totals.matches || 0}</b><span>found</span></>}
          <ChevronDown size={15} aria-hidden="true"/>
        </button>
        <span className="hsearch__actions">
          {item.kind === 'single' && item.status !== 'failed' && <>
            <Opener path={item.output} exists={item.outputExists} label="Show" folder/>
            <Opener path={item.output} exists={item.outputExists} label="Open copy"/>
          </>}
          {(item.kind === 'bulk' || item.kind === 'cad') && item.output?.folder && <Opener path={item.output.folder} exists={item.outputExists} label="Show folder" folder/>}
        </span>
      </span>
    </div>
    <AnimatePresence initial={false}>
      {expanded && <motion.div className="hsearch__results" initial={{height: 0, opacity: 0}} animate={{height: 'auto', opacity: 1}} exit={{height: 0, opacity: 0}}
        transition={{duration: reduced ? 0 : .3, ease: [0.16, 1, 0.3, 1]}}>
        <div className="hsearch__results-inner">{item.kind === 'single' ? <SingleDetail item={item}/> : item.kind === 'cad' ? <CadDetail item={item}/> : <BulkDetail item={item}/>}</div>
      </motion.div>}
    </AnimatePresence>
  </li>;
}
