import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Activity, AlertTriangle, CheckCircle2, Clock, Database, Files, Sparkles, Timer, Zap } from 'lucide-react';
import { label, ms, number, percent } from './logFormat';

export function Kpi({icon: Icon, tone = 'violet', title, value, note, meter}) {
  return <div className={`al-kpi al-kpi--${tone}`}>
    <div className="al-kpi__top"><span className="al-kpi__icon" aria-hidden="true"><Icon size={17}/></span><span className="al-kpi__title">{title}</span></div>
    <strong className="al-kpi__value">{value}</strong>
    {meter != null && <div className="al-meter" aria-hidden="true"><span style={{width: `${Math.max(0, Math.min(100, meter))}%`}}/></div>}
    {note && <small className="al-kpi__note">{note}</small>}
  </div>;
}

export function KpiRow({summary}) {
  const problems = (summary.counts.failed || 0) + (summary.counts.partial_failure || 0) + (summary.counts.interrupted || 0);
  const success = summary.counts.success || 0;
  const sampled = summary.sampleSize || 0;
  const cacheTotal = (summary.cacheHits || 0) + (summary.cacheMisses || 0);
  return <div className="al-kpis">
    <Kpi icon={Activity} title="Records" value={number(summary.total)} note={`${number(summary.kinds?.search)} searches · ${number(summary.kinds?.preview)} previews · ${number(summary.kinds?.export)} exports`}/>
    <Kpi icon={CheckCircle2} tone="green" title="Success rate" value={percent(success, sampled)} meter={sampled ? success / sampled * 100 : 0} note={`${number(success)} of ${number(sampled)} succeeded`}/>
    <Kpi icon={AlertTriangle} tone="red" title="Problems" value={number(problems)} note={`${number(summary.failedFiles)} files could not be read`}/>
    <Kpi icon={Timer} tone="gold" title="Search time" value={ms(summary.medianMs)} note={`Median · 95% finish within ${ms(summary.p95Ms)}`}/>
    <Kpi icon={Files} tone="blue" title="Files searched" value={number(summary.files)} note={`${number(summary.matchedFiles)} had results · ${number(summary.passages)} passages`}/>
    <Kpi icon={Database} tone="teal" title="Prepared-file reuse" value={percent(summary.cacheHits || 0, cacheTotal)} meter={cacheTotal ? (summary.cacheHits || 0) / cacheTotal * 100 : 0} note={cacheTotal ? `${number(summary.cacheHits)} reused · ${number(summary.cacheMisses)} read fresh` : 'No index or cache use yet'}/>
  </div>;
}

// Daily records, completed vs problems, stacked from the baseline with a 2px gap.
export function Timeline({days, itemLabel = 'Searches'}) {
  const [hover, setHover] = useState(null);
  const frame = useRef(null);
  const hasDays = days.length > 0;
  const [width, setWidth] = useState(760);
  useEffect(() => {
    // Draw in real pixels so labels keep their size at any window width.
    if (!frame.current || typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(280, Math.round(entry.contentRect.width))));
    observer.observe(frame.current);
    return () => observer.disconnect();
  }, [hasDays]);
  const height = 220, left = 36, bottom = 26, top = 10;
  const max = Math.max(1, ...days.map(day => day.events));
  const step = days.length ? (width - left) / days.length : 0;
  const bar = Math.max(3, Math.min(28, step * .62));
  const y = value => top + (height - top - bottom) * (1 - value / max);
  const ticks = useMemo(() => [...new Set([0, Math.round(max / 2), max])], [max]);
  const every = Math.max(1, Math.ceil(days.length / Math.max(2, Math.floor(width / 90))));
  const short = day => new Date(day + 'T00:00:00').toLocaleDateString(undefined, {month: 'short', day: 'numeric'});
  if (!days.length) return <p className="al-empty-inline">No records in this range yet.</p>;
  const active = hover != null ? days[hover] : null;
  return <div className="al-chart">
    <div className="al-legend" aria-hidden="true"><span><i className="al-swatch al-swatch--ok"/>Completed</span><span><i className="al-swatch al-swatch--bad"/>Failed, partly failed or interrupted</span></div>
    <div className="al-chart__frame" ref={frame}>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Records per day for ${days.length} days, up to ${max} a day`} onMouseLeave={() => setHover(null)}>
        {ticks.map(tick => <g key={tick}><line x1={left} x2={width} y1={y(tick)} y2={y(tick)} className="al-chart__grid"/>
          <text x={left - 8} y={y(tick) + 4} textAnchor="end" className="al-chart__axis">{tick}</text></g>)}
        {days.map((day, index) => {
          const x = left + index * step + (step - bar) / 2;
          const ok = day.events - day.failures;
          const base = y(0), okTop = y(ok), badTop = y(day.events);
          return <g key={day.day} onMouseEnter={() => setHover(index)} onFocus={() => setHover(index)} tabIndex={0}
            aria-label={`${short(day.day)}: ${day.events} records, ${day.failures} with problems`}>
            <rect x={left + index * step} y={top} width={step} height={height - top - bottom} fill="transparent"/>
            {ok > 0 && <rect x={x} y={okTop} width={bar} height={Math.max(1, base - okTop)} rx={Math.min(4, bar / 2)} className="al-bar al-bar--ok" opacity={hover == null || hover === index ? 1 : .45}/>}
            {day.failures > 0 && <rect x={x} y={badTop} width={bar} height={Math.max(1, okTop - badTop - (ok > 0 ? 2 : 0))} rx={Math.min(4, bar / 2)} className="al-bar al-bar--bad" opacity={hover == null || hover === index ? 1 : .45}/>}
            {index % every === 0 && <text x={left + index * step + step / 2} y={height - 8} textAnchor="middle" className="al-chart__axis">{short(day.day)}</text>}
          </g>;
        })}
      </svg>
      {active && <div className="al-tooltip" style={{left: `${(left + hover * step + step / 2) / width * 100}%`}} role="status">
        <strong>{new Date(active.day + 'T00:00:00').toLocaleDateString(undefined, {weekday: 'short', month: 'short', day: 'numeric'})}</strong>
        <span><i className="al-swatch al-swatch--ok"/>Completed <b>{number(active.events - active.failures)}</b></span>
        <span><i className="al-swatch al-swatch--bad"/>Problems <b>{number(active.failures)}</b></span>
        <span>{itemLabel} <b>{number(active.searches)}</b></span>
      </div>}
    </div>
  </div>;
}

export function ModeBreakdown({modes, onPick}) {
  const rows = ['standard', 'fuzzy', 'semantic'].map(mode => {
    const entries = modes.filter(entry => entry.mode === mode);
    return {mode, entries, searches: entries.reduce((sum, entry) => sum + entry.searches, 0)};
  });
  const max = Math.max(1, ...rows.map(row => row.searches));
  return <div className="al-modes">
    {rows.map(row => <button type="button" key={row.mode} className={`al-mode-row al-mode--${row.mode}`} onClick={() => onPick(row.mode)}
      aria-label={`Show only ${label(row.mode)} searches`}>
      <span className="al-mode-row__name"><i className="al-dot"/>{label(row.mode)}</span>
      <span className="al-mode-row__bar"><span style={{width: `${row.searches / max * 100}%`}}/></span>
      <span className="al-mode-row__count">{number(row.searches)}</span>
      <span className="al-mode-row__meta">{row.entries.length ? row.entries.map(entry => `${label(entry.scope)}: median ${ms(entry.medianMs)}, ${number(entry.failures)} failed`).join(' · ') : 'No searches in this view'}</span>
    </button>)}
  </div>;
}

export function SemanticPanel({semantic, onPick}) {
  if (!semantic?.searches) return <p className="al-empty-inline">No semantic searches in this view. They appear here once a semantic search is delivered by a desktop running this update.</p>;
  const cache = semantic.cacheHits + semantic.cacheMisses;
  return <>
    <div className="al-stat-grid">
      <div><span>Searches</span><strong>{number(semantic.searches)}</strong></div>
      <div><span>Model start / query</span><strong>{ms(semantic.medianModelLoadMs)}</strong><small>median</small></div>
      <div><span>Preparing new files</span><strong>{ms(semantic.medianPrepareMs)}</strong><small>median per search</small></div>
      <div><span>First results shown</span><strong>{ms(semantic.medianFirstResultMs)}</strong><small>median</small></div>
      <div><span>Prepared files reused</span><strong>{percent(semantic.cacheHits, cache)}</strong><small>{number(semantic.cacheHits)} of {number(cache)}</small></div>
      <div><span>Passages embedded</span><strong>{number(semantic.passagesPrepared)}</strong><small>{number(semantic.passagesScored)} compared</small></div>
      <div><span>Model was loaded</span><strong>{percent(semantic.warmStarts, semantic.searches)}</strong><small>of searches started warm</small></div>
      <div><span>GPU fell back to CPU</span><strong>{number(semantic.fallbacks)}</strong><small>searches</small></div>
    </div>
    {semantic.runtimes?.length > 0 && <table className="al-table al-table--compact">
      <thead><tr><th scope="col">Runtime</th><th scope="col">Ran on</th><th scope="col" className="al-num">Searches</th><th scope="col" className="al-num">Median</th><th scope="col" className="al-num">95%</th></tr></thead>
      <tbody>{semantic.runtimes.map(runtime => <tr key={`${runtime.backend}/${runtime.device}`}>
        <td><button type="button" className="ui-link" onClick={() => onPick('semanticBackend', runtime.backend)}>{label(runtime.backend)}</button></td>
        <td><button type="button" className="ui-link" onClick={() => onPick('semanticDevice', runtime.device)}>{label(runtime.device)}</button></td>
        <td className="al-num">{number(runtime.searches)}</td><td className="al-num">{ms(runtime.medianMs)}</td><td className="al-num">{ms(runtime.p95Ms)}</td>
      </tr>)}</tbody>
    </table>}
  </>;
}

export function Panel({title, icon: Icon = Sparkles, hint, children, className = ''}) {
  return <section className={`al-panel ${className}`}>
    <header className="al-panel__header"><h2><Icon size={17} aria-hidden="true"/>{title}</h2>{hint && <span className="al-panel__hint">{hint}</span>}</header>
    {children}
  </section>;
}

export default function Overview({summary, onFilter}) {
  return <div className="al-overview">
    <KpiRow summary={summary}/>
    <div className="al-overview__grid">
      <Panel title="Activity over time" icon={Clock} hint="Grouped by the day records reached the server" className="al-span-2"><Timeline days={summary.timeline || []}/></Panel>
      <Panel title="Search types" icon={Zap} hint="Click a type to filter"><ModeBreakdown modes={summary.modes || []} onPick={mode => onFilter('mode', mode)}/></Panel>
      <Panel title="Semantic search" icon={Sparkles} hint="Model speed and reuse"><SemanticPanel semantic={summary.semantic} onPick={onFilter}/></Panel>
    </div>
  </div>;
}
