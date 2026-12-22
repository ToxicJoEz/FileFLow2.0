import React from 'react';
import { CheckCircle2, Clock, DraftingCompass, Files, Palette, ScanText, Settings2, Timer, TriangleAlert } from 'lucide-react';
import { Kpi, Panel, Timeline } from './Overview';
import { CAD_COLOURS, CAD_OPTIONS, CAD_SCALES, label, ms, number, percent } from './logFormat';

const EMPTY = {runs: 0, files: 0, filesFailed: 0, filesPartial: 0, filesWritten: 0, imageFiles: 0, pages: 0, dxfs: 0, pagesFailed: 0,
  pagesScanned: 0, texts: 0, shapes: 0, unsure: 0, colours: {}, scales: {}, options: {}, outputModes: {}};

// One bar per setting; click filters the event log to the runs that used it.
// Keys may carry a "scale:" prefix to keep colours and sizes apart in one list.
const settingName = key => label(key.replace(/^scale:/, ''));
function SettingBars({counts, order, filterKey, onPick, empty}) {
  const rows = order.map(key => [key, counts?.[key] || 0]).filter(([, value]) => value > 0).sort((a, b) => b[1] - a[1]);
  if (!rows.length) return <p className="al-empty-inline">{empty}</p>;
  const max = Math.max(1, ...rows.map(([, value]) => value));
  return <div className="al-modes al-typebars">
    {rows.map(([key, value]) => <button type="button" key={key} className="al-mode-row al-typebar" onClick={() => onPick(filterKey, key)}
      aria-label={`Show only conversions with ${settingName(key)}`}>
      <span className="al-mode-row__name">{settingName(key)}</span>
      <span className="al-mode-row__bar"><span style={{width: `${value / max * 100}%`}}/></span>
      <span className="al-mode-row__count">{number(value)}</span>
    </button>)}
  </div>;
}

// The PDF to CAD side of Admin Logs: conversion runs only, never mixed with searches or PDF editing.
export default function CadOverview({summary, onFilter}) {
  const cad = {...EMPTY, ...(summary.cad || {})};
  const problems = (summary.counts.failed || 0) + (summary.counts.partial_failure || 0) + (summary.counts.interrupted || 0);
  const success = summary.counts.success || 0;
  const sampled = summary.sampleSize || 0;
  const days = (summary.timeline || []).map(day => ({...day, searches: day.conversions || 0}));
  return <div className="al-overview">
    <div className="al-kpis">
      <Kpi icon={DraftingCompass} title="Conversions" value={number(summary.total)} note={`${number(cad.files)} files · ${number(cad.imageFiles)} of them pictures`}/>
      <Kpi icon={CheckCircle2} tone="green" title="Success rate" value={percent(success, sampled)} meter={sampled ? success / sampled * 100 : 0} note={`${number(success)} of ${number(sampled)} converted everything`}/>
      <Kpi icon={TriangleAlert} tone="red" title="Problems" value={number(problems)} note={`${number(cad.filesFailed)} files failed · ${number(cad.pagesFailed)} pages failed`}/>
      <Kpi icon={Timer} tone="gold" title="Run time" value={ms(cad.medianRunMs)} note={`Median · 95% within ${ms(cad.p95RunMs)} · ${ms(cad.medianPerPageMs)} a page`}/>
      <Kpi icon={Files} tone="blue" title="DXF files written" value={number(cad.dxfs)} note={`From ${number(cad.pages)} pages in ${number(cad.filesWritten)} files`}/>
      <Kpi icon={ScanText} tone="teal" title="Scanned pages read" value={number(cad.pagesScanned)} note={`${number(cad.unsure)} words the reader was unsure of`}/>
    </div>
    <div className="al-overview__grid">
      <Panel title="Activity over time" icon={Clock} hint="Grouped by the day records reached the server" className="al-span-2"><Timeline days={days} itemLabel="Conversions"/></Panel>
      <Panel title="Colours and size" icon={Palette} hint="How many runs used each one. Click to filter">
        <SettingBars counts={{...cad.colours, ...Object.fromEntries(Object.entries(cad.scales || {}).map(([key, value]) => [`scale:${key}`, value]))}}
          order={[...CAD_COLOURS, ...CAD_SCALES.map(key => `scale:${key}`)]} filterKey="colours"
          onPick={(key, value) => value.startsWith('scale:') ? onFilter('cadScale', value.slice(6)) : onFilter('colours', value)}
          empty="No conversions in this view."/>
      </Panel>
      <Panel title="Settings switched on" icon={Settings2} hint="How many runs had each one on. Click to filter">
        <SettingBars counts={cad.options} order={CAD_OPTIONS} filterKey="cadOption" onPick={onFilter} empty="No settings were switched on in this view."/>
      </Panel>
      <Panel title="What the conversions produced" icon={DraftingCompass} hint="Totals across the runs in this view" className="al-span-2">
        {!cad.runs ? <p className="al-empty-inline">No conversions in this view.</p> : <div className="al-stat-grid">
          <div><span>Time per DXF file</span><strong>{ms(cad.medianPerPageMs)}</strong><small>median of each run's time per page</small></div>
          <div><span>Files with a problem</span><strong>{number(cad.filesFailed + cad.filesPartial)}</strong><small>{number(cad.filesFailed)} failed · {number(cad.filesPartial)} only partly converted</small></div>
          <div><span>Texts in the DXF files</span><strong>{number(cad.texts)}</strong><small>{number(cad.unsure)} words the reader was unsure of</small></div>
          <div><span>Lines, arcs and fills</span><strong>{number(cad.shapes)}</strong><small>polylines, circles, arcs and hatches</small></div>
          <div><span>Where the DXF files went</span><strong>{number(cad.outputModes?.beside || 0)} / {number(cad.outputModes?.folder || 0)}</strong><small>beside the originals / one chosen folder</small></div>
          <div><span>Pictures converted</span><strong>{number(cad.imageFiles)}</strong><small>photos and scans saved as pictures</small></div>
        </div>}
      </Panel>
    </div>
  </div>;
}
