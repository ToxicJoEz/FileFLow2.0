import React from 'react';
import { CheckCircle2, Clock3, DraftingCompass, FilePen, FileStack, Files, Gauge, Layers, ListChecks, Palette, PenLine, ScanText, Timer, Wand2 } from 'lucide-react';
import Skeleton from '../common/Skeleton';
import { Panel, Tile } from './StatsSections';
import { average, compact, count, duration, percent, relative, share, shortDate } from './dashFormat';
import { CAD_WORDS } from '../history/cadHistory';

// Personal PDF editing totals from the cloud: numbers and kinds of change only (see AccountEditStats).
export const EDIT_WORDS = {
  addText: 'Added text', addImage: 'Added pictures', addShape: 'Added shapes', whiteout: 'White-out', highlight: 'Highlights',
  underline: 'Underlines', strike: 'Strike-throughs', editText: 'Edited text', moveItem: 'Moved items', resizeItem: 'Resized items',
  restyleItem: 'Restyled items', deleteItem: 'Deleted items', rotatePages: 'Rotated pages', deletePages: 'Deleted pages',
  addPages: 'Added pages', reorderPages: 'Reordered pages',
  find: 'Find only', replace: 'Replace text', format: 'Format text', move: 'Move text', delete: 'Delete text',
  text: 'Header / footer', pageNumbers: 'Page numbers', watermark: 'Watermark', stamp: 'Stamp picture', rotate: 'Rotate pages', metadata: 'Document properties',
  ...CAD_WORDS,
};

export const SAMPLE_EDITING = {
  trackingSince: '2025-12-01T00:00:00Z', lastEditAt: '2026-01-01T00:00:00Z',
  totals: {edits: 24, single: 16, runs: 6, checks: 2, filesWritten: 70, filesChanged: 66, pagesIn: 1200, pagesChanged: 300, itemsChanged: 420, itemsAdded: 30},
  single: {saves: 16, failures: 0, durationMs: 16000, timed: 16, pagesIn: 120},
  bulk: {runs: 6, checks: 2, failures: 1, filesProcessed: 90, filesWritten: 54, matches: 640, durationMs: 120000, timed: 8},
  statuses: {success: 23, partial_failure: 1}, editTypes: {editText: 10, addText: 6, whiteout: 3, rotatePages: 2},
  ruleTypes: {replace: 5, format: 3}, stepTypes: {pageNumbers: 2},
  cad: {runs: 5, failures: 0, filesProcessed: 20, filesWritten: 20, pagesIn: 60, pagesOut: 60, pagesScanned: 6, durationMs: 90000, timed: 5,
    statuses: {success: 5}, colours: {smart: 5}, scales: {paper: 5}, options: {readScans: 5, plottedLettering: 5}},
};

export function editDigest(editing) {
  const totals = editing?.totals || {};
  const single = editing?.single || {};
  const bulk = editing?.bulk || {};
  const statuses = editing?.statuses || {};
  const cad = editing?.cad || {};
  const cadStatuses = cad.statuses || {};
  const finished = Object.values(statuses).reduce((sum, value) => sum + (value || 0), 0);
  const ranked = values => Object.entries(values || {}).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  return {
    edits: totals.edits || 0, saves: single.saves || 0, runs: bulk.runs || 0, checks: bulk.checks || 0,
    copies: totals.filesWritten || 0, filesChanged: totals.filesChanged || 0, pages: totals.pagesIn || 0, pagesChanged: totals.pagesChanged || 0,
    changes: (totals.itemsChanged || 0) + (totals.itemsAdded || 0), added: totals.itemsAdded || 0, found: bulk.matches || 0,
    bulkFiles: bulk.filesProcessed || 0, failures: (single.failures || 0) + (bulk.failures || 0),
    successRate: finished ? share(statuses.success || 0, finished) : null, success: statuses.success || 0, finished,
    averageSave: average(single.durationMs, single.timed), averageBulk: average(bulk.durationMs, bulk.timed),
    totalMs: (single.durationMs || 0) + (bulk.durationMs || 0),
    editTypes: ranked(editing?.editTypes), ruleTypes: ranked(editing?.ruleTypes), stepTypes: ranked(editing?.stepTypes),
    trackingSince: editing?.trackingSince, lastEditAt: editing?.lastEditAt,
    // PDF to CAD conversions: their own totals, never counted as edits.
    conversions: cad.runs || 0, dxfs: cad.pagesOut || 0, cadPages: cad.pagesIn || 0, cadFiles: cad.filesWritten || 0,
    cadFilesTried: cad.filesProcessed || 0, cadFilesFailed: cad.filesFailed || 0, scanned: cad.pagesScanned || 0,
    cadFailures: cad.failures || 0, averageConversion: average(cad.durationMs, cad.timed), cadMs: cad.durationMs || 0,
    cadSuccess: cadStatuses.success || 0, cadFinished: Object.values(cadStatuses).reduce((sum, value) => sum + (value || 0), 0),
    cadSettings: [...ranked(cad.colours), ...ranked(cad.scales), ...ranked(cad.options)],
    lastConvertAt: editing?.lastConvertAt,
  };
}

function Bars({rows, empty}) {
  if (!rows.length) return <p className="db-empty-inline">{empty}</p>;
  const max = Math.max(1, ...rows.map(([, n]) => n));
  return <div className="db-formats db-editbars">
    {rows.map(([key, n]) => <div key={key} className="db-formats__row">
      <span className="db-formats__type">{EDIT_WORDS[key] || key}</span>
      <span className="db-formats__barcol"><span className="db-hbar" aria-hidden="true"><span style={{width: `${Math.max(1.5, n / max * 100)}%`}}/></span><b>{count(n)}</b></span>
    </div>)}
  </div>;
}

// PDF to CAD totals: four tiles, and in the detailed view the settings used and how runs ended.
function CadTiles({e}) {
  return <div className="db-simple"><div className="db-tiles">
    <Tile icon={DraftingCompass} tone="blue" title="PDF to CAD conversions" value={compact(e.conversions)} note={`${compact(e.cadFiles)} files converted`}/>
    <Tile icon={Files} tone="green" title="DXF files written" value={compact(e.dxfs)} note={`From ${compact(e.cadPages)} pages`}/>
    <Tile icon={ScanText} tone="violet" title="Scanned pages read" value={compact(e.scanned)} note="Scans and photos turned into drawings"/>
    <Tile icon={Timer} tone="gold" title="Average conversion" value={duration(e.averageConversion)} note={`Across ${count(e.conversions)} ${e.conversions === 1 ? 'run' : 'runs'}`}/>
  </div></div>;
}

function CadPanels({e}) {
  return <div className="db-columns">
    <div className="db-column">
      <Panel title="Your PDF to CAD settings" icon={Palette} hint="How many conversions used each one">
        <Bars rows={e.cadSettings} empty="Convert a PDF to CAD to see this."/>
      </Panel>
    </div>
    <div className="db-column">
      <Panel title="How conversions ended" icon={CheckCircle2} hint="Every PDF to CAD run">
        <dl className="db-facts">
          <div><dt><CheckCircle2 size={15} aria-hidden="true"/>Converted everything</dt><dd>{percent(e.cadSuccess, e.cadFinished)}</dd></div>
          <div><dt><FileStack size={15} aria-hidden="true"/>Had a problem</dt><dd>{count(e.cadFailures)}</dd></div>
          <div><dt><Files size={15} aria-hidden="true"/>Files that failed</dt><dd>{count(e.cadFilesFailed)} of {count(e.cadFilesTried)}</dd></div>
          <div><dt><Timer size={15} aria-hidden="true"/>Time spent converting</dt><dd>{duration(e.cadMs)}</dd></div>
        </dl>
      </Panel>
    </div>
  </div>;
}

function EditView({e, name, view, onOpen}) {
  const first = name ? name.split(' ')[0] : '';
  if (!e.edits && !e.conversions) return <section className="db-welcome">
    <span className="db-welcome__icon" aria-hidden="true"><FilePen size={28}/></span>
    <h2>Your PDF statistics start with your first edit or conversion</h2>
    <p>Save a PDF in the PDF Editor, run Bulk Edit or convert a PDF to CAD, and this page shows how many files and pages you worked on and which tools you use most.</p>
    <button type="button" className="ui-button ui-button--gold" onClick={onOpen}><FilePen size={16}/>Open the PDF Editor</button>
  </section>;
  if (!e.edits) return <>
    <section className="db-hero db-hero--simple" aria-label="Summary">
      <div className="db-hero__text">
        <span className="db-eyebrow">{first ? `${first}, here's your PDF work` : 'Your PDF work'} · since {shortDate(e.trackingSince)}</span>
        <p className="db-hero__headline"><strong>{count(e.conversions)}</strong> PDF to CAD {e.conversions === 1 ? 'conversion' : 'conversions'}</p>
        <div className="db-hero__facts">
          <span><Clock3 size={15} aria-hidden="true"/>Last conversion <b>{e.lastConvertAt ? relative(e.lastConvertAt) : '—'}</b></span>
          <span><DraftingCompass size={15} aria-hidden="true"/>DXF files <b>{count(e.dxfs)}</b></span>
        </div>
      </div>
    </section>
    <CadTiles e={e}/>
    {view === 'detailed' && <CadPanels e={e}/>}
  </>;
  return <>
    <section className="db-hero db-hero--simple" aria-label="Summary">
      <div className="db-hero__text">
        <span className="db-eyebrow">{first ? `${first}, here's your PDF editing` : 'Your PDF editing'} · since {shortDate(e.trackingSince)}</span>
        <p className="db-hero__headline"><strong>{count(e.edits)}</strong> {e.edits === 1 ? 'edit' : 'edits'}</p>
        {view === 'detailed' && <p className="db-hero__sentence">
          You saved <b>{count(e.copies)}</b> edited {e.copies === 1 ? 'copy' : 'copies'} across <b>{count(e.pages)}</b> pages and made <b>{count(e.changes)}</b> changes.
        </p>}
        <div className="db-hero__facts">
          <span><Clock3 size={15} aria-hidden="true"/>Last edit <b>{e.lastEditAt ? relative(e.lastEditAt) : '—'}</b></span>
          <span><FilePen size={15} aria-hidden="true"/>PDF Editor <b>{count(e.saves)}</b></span>
          <span><Layers size={15} aria-hidden="true"/>Bulk Edit <b>{count(e.runs)}</b>{e.checks ? ` + ${count(e.checks)} checks` : ''}</span>
          {e.conversions > 0 && <span><DraftingCompass size={15} aria-hidden="true"/>PDF to CAD <b>{count(e.conversions)}</b></span>}
        </div>
      </div>
    </section>
    <div className="db-simple"><div className="db-tiles">
      <Tile icon={Files} tone="blue" title="Edited copies saved" value={compact(e.copies)} note={`${compact(e.pages)} pages in those files`}/>
      <Tile icon={PenLine} tone="green" title="Changes made" value={compact(e.changes)} note={e.found ? `${compact(e.found)} found by bulk rules` : 'Text, pictures, shapes and more'}/>
      <Tile icon={Timer} tone="violet" title="Average PDF Editor save" value={duration(e.averageSave)} note={e.saves ? `Across ${count(e.saves)} saves` : 'No saves yet'}/>
      <Tile icon={Gauge} tone="gold" title="Average bulk run" value={duration(e.averageBulk)} note={e.runs + e.checks ? `${compact(e.bulkFiles)} files handled` : 'No bulk runs yet'}/>
    </div></div>
    {e.conversions > 0 && <CadTiles e={e}/>}
    {view === 'detailed' && <div className="db-columns">
      <div className="db-column">
        <Panel title="What you change in the PDF Editor" icon={Wand2} hint="How many of your saves made each kind of change">
          <Bars rows={e.editTypes} empty="Save a PDF in the PDF Editor to see this."/>
        </Panel>
      </div>
      <div className="db-column">
        <Panel title="Bulk Edit rules and steps" icon={ListChecks} hint="How many runs used each one">
          <Bars rows={[...e.ruleTypes, ...e.stepTypes]} empty="Run Bulk Edit to see this."/>
        </Panel>
        <Panel title="How edits ended" icon={CheckCircle2} hint="Saves, runs and checks">
          <dl className="db-facts">
            <div><dt><CheckCircle2 size={15} aria-hidden="true"/>Succeeded</dt><dd>{percent(e.success, e.finished)}</dd></div>
            <div><dt><FileStack size={15} aria-hidden="true"/>Had a problem</dt><dd>{count(e.failures)}</dd></div>
            <div><dt><Timer size={15} aria-hidden="true"/>Time spent editing</dt><dd>{duration(e.totalMs)}</dd></div>
            <div><dt><Layers size={15} aria-hidden="true"/>Pages changed</dt><dd>{compact(e.pagesChanged)}</dd></div>
          </dl>
        </Panel>
      </div>
    </div>}
    {view === 'detailed' && e.conversions > 0 && <CadPanels e={e}/>}
  </>;
}

export default function EditStatistics({editing, loading, error, name, onRetry, onOpen, view = 'simple', shape}) {
  if (loading && !editing) return <Skeleton className="db-stats" label="Loading your statistics">
    <EditView e={editDigest(shape || SAMPLE_EDITING)} name={name} view={view}/>
  </Skeleton>;
  if (error) return <div className="db-alert" role="alert"><span>{error}</span><button type="button" className="ui-button" onClick={onRetry}>Try again</button></div>;
  return <div className={`db-stats${loading ? ' db-stats--busy' : ''}`} aria-busy={loading}>
    <EditView e={editDigest(editing)} name={name} view={view} onOpen={onOpen}/>
  </div>;
}
