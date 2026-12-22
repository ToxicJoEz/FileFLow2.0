import React from 'react';
import { CheckCircle2, Clock, FilePen, Files, Layers, ListChecks, PenLine, Timer, TriangleAlert, Wand2 } from 'lucide-react';
import { Kpi, Panel, Timeline } from './Overview';
import { EDIT_TYPES, RULE_TYPES, STEP_TYPES, label, ms, number, percent } from './logFormat';

const EMPTY = {edits: 0, single: 0, runs: 0, checks: 0, files: 0, filesChanged: 0, filesWritten: 0, filesFailed: 0, pages: 0, pagesChanged: 0,
  matches: 0, itemsAdded: 0, itemsChanged: 0, overlaps: 0, itemsFitted: 0, itemsSkipped: 0, editTypes: {}, ruleTypes: {}, stepTypes: {}};

// One bar per kind of change; click filters the event log to records that made it.
function TypeBars({counts, order, filterKey, onPick, empty}) {
  const rows = order.map(type => [type, counts?.[type] || 0]).filter(([, value]) => value > 0).sort((a, b) => b[1] - a[1]);
  if (!rows.length) return <p className="al-empty-inline">{empty}</p>;
  const max = Math.max(1, ...rows.map(([, value]) => value));
  return <div className="al-modes al-typebars">
    {rows.map(([type, value]) => <button type="button" key={type} className="al-mode-row al-typebar" onClick={() => onPick(filterKey, type)}
      aria-label={`Show only records with ${label(type)}`}>
      <span className="al-mode-row__name">{label(type)}</span>
      <span className="al-mode-row__bar"><span style={{width: `${value / max * 100}%`}}/></span>
      <span className="al-mode-row__count">{number(value)}</span>
    </button>)}
  </div>;
}

// The PDF editing side of Admin Logs: PDF Editor saves and Bulk Edit runs/checks, never mixed with searches.
export default function PdfOverview({summary, onFilter}) {
  const pdf = {...EMPTY, ...(summary.pdf || {})};
  const problems = (summary.counts.failed || 0) + (summary.counts.partial_failure || 0) + (summary.counts.interrupted || 0);
  const success = summary.counts.success || 0;
  const sampled = summary.sampleSize || 0;
  const days = (summary.timeline || []).map(day => ({...day, searches: day.edits || 0}));
  return <div className="al-overview">
    <div className="al-kpis">
      <Kpi icon={FilePen} title="Records" value={number(summary.total)} note={`${number(pdf.single)} editor saves · ${number(pdf.runs)} bulk runs · ${number(pdf.checks)} checks`}/>
      <Kpi icon={CheckCircle2} tone="green" title="Success rate" value={percent(success, sampled)} meter={sampled ? success / sampled * 100 : 0} note={`${number(success)} of ${number(sampled)} succeeded`}/>
      <Kpi icon={TriangleAlert} tone="red" title="Problems" value={number(problems)} note={`${number(pdf.filesFailed)} files could not be edited`}/>
      <Kpi icon={Timer} tone="gold" title="Editor save time" value={ms(pdf.medianSaveMs)} note={`Median · 95% within ${ms(pdf.p95SaveMs)}`}/>
      <Kpi icon={Files} tone="blue" title="Files edited" value={number(pdf.filesChanged)} note={`${number(pdf.filesWritten)} copies saved · ${number(pdf.pages)} pages`}/>
      <Kpi icon={PenLine} tone="teal" title="Changes made" value={number(pdf.itemsChanged + pdf.itemsAdded)} note={`${number(pdf.matches)} found by bulk rules · ${number(pdf.itemsAdded)} added`}/>
    </div>
    <div className="al-overview__grid">
      <Panel title="Activity over time" icon={Clock} hint="Grouped by the day records reached the server" className="al-span-2"><Timeline days={days} itemLabel="Edits"/></Panel>
      <Panel title="PDF Editor changes" icon={Wand2} hint="How many saves made each kind of change. Click to filter">
        <TypeBars counts={pdf.editTypes} order={EDIT_TYPES} filterKey="editType" onPick={onFilter} empty="No PDF Editor saves in this view."/>
      </Panel>
      <Panel title="Bulk edit rules and steps" icon={ListChecks} hint="How many runs used each one. Click to filter">
        <TypeBars counts={{...pdf.ruleTypes, ...Object.fromEntries(Object.entries(pdf.stepTypes || {}).map(([key, value]) => [`step:${key}`, value]))}}
          order={[...RULE_TYPES, ...STEP_TYPES.map(type => `step:${type}`)]} filterKey="ruleType"
          onPick={(key, type) => type.startsWith('step:') ? onFilter('stepType', type.slice(5)) : onFilter('ruleType', type)} empty="No bulk edits in this view."/>
      </Panel>
      <Panel title="Bulk runs" icon={Layers} hint="Runs save edited copies; checks only count" className="al-span-2">
        {!(pdf.runs + pdf.checks) ? <p className="al-empty-inline">No bulk edits in this view.</p> : <div className="al-stat-grid">
          <div><span>Runs / checks</span><strong>{number(pdf.runs)} / {number(pdf.checks)}</strong></div>
          <div><span>Run time</span><strong>{ms(pdf.medianRunMs)}</strong><small>median · 95% within {ms(pdf.p95RunMs)}</small></div>
          <div><span>Time per file</span><strong>{ms(pdf.medianPerFileMs)}</strong><small>median</small></div>
          <div><span>Pages changed</span><strong>{number(pdf.pagesChanged)}</strong><small>of {number(pdf.pages)} pages</small></div>
          <div><span>Grown text that would overlap</span><strong>{number(pdf.overlaps)}</strong><small>{number(pdf.itemsFitted)} fitted · {number(pdf.itemsSkipped)} left unchanged</small></div>
          <div><span>Files left unchanged</span><strong>{number(Math.max(0, pdf.files - pdf.filesChanged - pdf.filesFailed))}</strong><small>nothing matched the rules</small></div>
        </div>}
      </Panel>
    </div>
  </div>;
}
