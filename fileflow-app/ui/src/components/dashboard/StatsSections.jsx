import React, { useState } from 'react';
import { AlertTriangle, Ban, BrainCircuit, CheckCircle2, CircleSlash, Clock3, Cpu, FileStack, FileWarning, Gauge, Hash, Layers3,
  ListChecks, MinusCircle, PauseCircle, Repeat2, Search, Sparkles, Timer, Zap } from 'lucide-react';
import { MODE_TEXT, OTHER_COLOR, OUTCOMES, compact, count, duration, formatColor, formatName, percent, relative, shortDate } from './dashFormat';

export function Panel({title, icon: Icon, hint, action, children, className = ''}) {
  return <section className={`db-panel ${className}`}>
    <header className="db-panel__header">
      <div><h2><Icon size={18} aria-hidden="true"/>{title}</h2>{hint && <p>{hint}</p>}</div>
      {action}
    </header>
    {children}
  </section>;
}

function Ring({value, label, sub, tone}) {
  const radius = 34, circumference = 2 * Math.PI * radius;
  const filled = value == null ? 0 : Math.max(0, Math.min(100, value));
  return <div className={`db-ring db-ring--${tone}`}>
    <svg viewBox="0 0 84 84" aria-hidden="true">
      <circle cx="42" cy="42" r={radius} className="db-ring__track"/>
      {filled > 0 && <circle cx="42" cy="42" r={radius} className="db-ring__value" strokeDasharray={`${circumference * filled / 100} ${circumference}`}/>}
    </svg>
    <div className="db-ring__text"><strong>{value == null ? '—' : `${filled > 0 && filled < 1 ? '<1' : Math.round(filled)}%`}</strong></div>
    <div className="db-ring__label"><span>{label}</span><small>{sub}</small></div>
  </div>;
}

export function Hero({d, name, simple = false, children}) {
  const first = name ? name.split(' ')[0] : '';
  return <section className={`db-hero${simple ? ' db-hero--simple' : ''}`} aria-label="Summary">
    <div className="db-hero__text">
      <span className="db-eyebrow">{first ? `${first}, here's your search story` : 'Your search story'} · since {shortDate(d.trackingSince)}</span>
      <p className="db-hero__headline"><strong>{count(d.searches)}</strong> {d.searches === 1 ? 'search' : 'searches'}</p>
      {!simple && <p className="db-hero__sentence">
        You looked through <b>{count(d.filesProcessed)}</b> files and found results in <b>{count(d.filesMatched)}</b> of them,
        {' '}<b>{count(d.passages)}</b> matching passages in all.
      </p>}
      <div className="db-hero__facts">
        <span><Clock3 size={15} aria-hidden="true"/>Last search <b>{d.lastSearchAt ? relative(d.lastSearchAt) : '—'}</b></span>
        {!simple && <span><Timer size={15} aria-hidden="true"/>Time spent searching <b>{d.timed ? duration(d.totalMs) : '—'}</b></span>}
      </div>
    </div>
    {simple && children}
    {!simple && <div className="db-hero__rings">
      <Ring tone="green" value={d.successRate} label="Searches succeeded" sub={`${count(d.statuses.success)} of ${count(d.finished)}`}/>
      <Ring tone="violet" value={d.matchRate} label="Files with results" sub={`${compact(d.filesMatched)} of ${compact(d.filesProcessed)}`}/>
    </div>}
  </section>;
}

export function Tile({icon: Icon, tone, title, value, note}) {
  return <div className={`db-tile db-tile--${tone}`}>
    <span className="db-tile__icon" aria-hidden="true"><Icon size={18}/></span>
    <div><span className="db-tile__title">{title}</span><strong className="db-tile__value">{value}</strong>{note && <small className="db-tile__note">{note}</small>}</div>
  </div>;
}

export function Tiles({d}) {
  return <div className="db-tiles">
    <Tile icon={Gauge} tone="gold" title="Average search" value={duration(d.averageMs)} note={d.timed ? `Across ${count(d.timed)} timed searches` : 'No timed searches yet'}/>
    <Tile icon={FileStack} tone="blue" title="Files per search" value={d.filesPerSearch == null ? '—' : compact(Math.round(d.filesPerSearch))} note="Average number of files read"/>
    <Tile icon={Repeat2} tone="teal" title="Ready from index" value={d.reuse == null ? '—' : percent(d.cacheHits, d.cacheTotal)}
      note={d.cacheTotal ? `${compact(d.cacheHits)} files didn't need re-reading` : 'Repeat searches get faster over time'}/>
    <Tile icon={FileWarning} tone="red" title="Files that couldn't be read" value={count(d.filesFailed)} note={d.filesFailed ? 'Locked, damaged or protected files' : 'Every file opened fine'}/>
  </div>;
}

export function ModesPanel({d, onSearch}) {
  const max = Math.max(1, ...d.modeRows.map(row => row.searches));
  return <Panel title="How you search" icon={Zap} hint="Which search type you reach for, and how each one performs for you">
    <div className="db-modes">
      {d.modeRows.map(row => {
        const text = MODE_TEXT[row.mode];
        return <div key={row.mode} className={`db-mode db-mode--${row.mode}${row.searches ? '' : ' db-mode--unused'}`}>
          <div className="db-mode__head">
            <span className="db-mode__name"><i className="db-dot" aria-hidden="true"/>{text.name}</span>
            <span className="db-mode__hint">{text.hint}</span>
            <span className="db-mode__count"><strong>{count(row.searches)}</strong> <small>{percent(row.searches, d.searches)}</small></span>
          </div>
          <div className="db-mode__bar" aria-hidden="true"><span style={{width: `${row.searches / max * 100}%`}}/></div>
          {row.searches ? <dl className="db-mode__facts">
            <div><dt>Average time</dt><dd>{duration(row.averageMs)}</dd></div>
            <div><dt>Files per search</dt><dd>{row.filesPerSearch == null ? '—' : compact(Math.round(row.filesPerSearch))}</dd></div>
            <div><dt>Files with results</dt><dd>{row.matchRate == null ? '—' : `${row.matchRate > 0 && row.matchRate < 1 ? '<1' : Math.round(row.matchRate)}%`}</dd></div>
            <div><dt>Looked inside files</dt><dd>{percent(row.content, row.content + row.name)}</dd></div>
          </dl> : <p className="db-mode__empty">Not used yet. <button type="button" className="ui-link" onClick={onSearch}>Try a {text.name.toLowerCase()} search</button></p>}
          {row.searches > 0 && !row.hasDetail && <p className="db-mode__note">Timing details appear after your next {text.name.toLowerCase()} search.</p>}
        </div>;
      })}
    </div>
  </Panel>;
}

const OUTCOME_ICONS = {success: CheckCircle2, partial_failure: AlertTriangle, failed: Ban, cancelled: MinusCircle, interrupted: PauseCircle};
export function OutcomesPanel({d}) {
  const [hover, setHover] = useState(null);
  const rows = OUTCOMES.map(([key, text]) => ({key, text, value: d.statuses[key] || 0})).filter(row => row.value > 0 || row.key === 'success');
  const total = rows.reduce((sum, row) => sum + row.value, 0);
  return <Panel title="How searches ended" icon={ListChecks} hint="Every search you started, by how it finished">
    <div className="db-stack" role="img" aria-label={rows.map(row => `${row.text}: ${row.value}`).join(', ')} onMouseLeave={() => setHover(null)}>
      {total ? rows.filter(row => row.value).map(row => <span key={row.key} className={`db-stack__part db-out--${row.key}${hover && hover !== row.key ? ' is-dim' : ''}`}
        style={{flexGrow: row.value}} onMouseEnter={() => setHover(row.key)}/>) : <span className="db-stack__part db-stack__part--empty"/>}
    </div>
    <ul className="db-outcomes">
      {rows.map(row => {
        const Icon = OUTCOME_ICONS[row.key];
        return <li key={row.key} className={`db-out--${row.key}${hover === row.key ? ' is-active' : ''}`} onMouseEnter={() => setHover(row.key)} onMouseLeave={() => setHover(null)}>
          <span className="db-outcomes__name"><Icon size={16} aria-hidden="true"/>{row.text}</span>
          <strong>{count(row.value)}</strong><small>{percent(row.value, total)}</small>
        </li>;
      })}
    </ul>
  </Panel>;
}

export function FormatsPanel({d}) {
  const [all, setAll] = useState(false);
  const shown = all ? d.formats : d.formats.slice(0, 7);
  const max = Math.max(1, ...d.formats.map(item => item.processed));
  const total = d.formats.reduce((sum, item) => sum + item.processed, 0);
  return <Panel title="File types you search" icon={Layers3} hint="Files read per type, counted once per search"
    action={d.formats.length > 7 ? <button type="button" className="ui-link" onClick={() => setAll(value => !value)}>{all ? 'Show top 7' : `Show all ${d.formats.length}`}</button> : null}>
    {d.formats.length ? <div className="db-formats" role="table" aria-label="File types">
      <div className="db-formats__row db-formats__row--head" role="row">
        <span role="columnheader">Type</span><span role="columnheader" className="db-formats__barcol">Files read</span>
        <span role="columnheader" className="db-num">Share</span><span role="columnheader" className="db-num">With results</span><span role="columnheader" className="db-num">Unreadable</span>
      </div>
      {shown.map(item => <div key={item.format} className="db-formats__row" role="row">
        <span role="cell" className="db-formats__type"><code>{item.format === 'other' ? '•••' : item.format}</code>{formatName(item.format)}</span>
        <span role="cell" className="db-formats__barcol"><span className="db-hbar" aria-hidden="true"><span style={{width: `${Math.max(1.5, item.processed / max * 100)}%`}}/></span><b>{compact(item.processed)}</b></span>
        <span role="cell" className="db-num">{percent(item.processed, total)}</span>
        <span role="cell" className="db-num">{percent(item.matched, item.processed)}</span>
        <span role="cell" className={`db-num${item.failed ? ' db-bad' : ' db-quiet'}`}>{item.failed ? count(item.failed) : '0'}</span>
      </div>)}
    </div> : <p className="db-empty-inline">File types appear here after your first search.</p>}
  </Panel>;
}

export function HabitsPanel({d}) {
  const totalScopes = d.modeRows.reduce((sum, row) => sum + row.content + row.name, 0);
  const names = d.modeRows.reduce((sum, row) => sum + row.name, 0);
  const one = value => value == null ? '—' : value.toFixed(1).replace(/\.0$/, '');
  return <Panel title="Your search habits" icon={Hash} hint="Averages per search">
    <dl className="db-facts">
      <div><dt><Search size={15} aria-hidden="true"/>Keywords</dt><dd>{one(d.keywords)}</dd></div>
      <div><dt><CircleSlash size={15} aria-hidden="true"/>Excluded terms</dt><dd>{one(d.excluded)}</dd></div>
      <div><dt><ListChecks size={15} aria-hidden="true"/>Matching passages</dt><dd>{d.passagesPerSearch == null ? '—' : compact(Math.round(d.passagesPerSearch))}</dd></div>
      <div><dt><FileStack size={15} aria-hidden="true"/>Searched file names only</dt><dd>{percent(names, totalScopes)}</dd></div>
    </dl>
  </Panel>;
}

const RUNTIME = {onnx: 'ONNX', 'onnx-int8': 'ONNX int8', torch: 'PyTorch', other: 'Other'};
export function SemanticPanel({d, onSearch}) {
  const n = d.semanticSearches;
  const s = d.semantic;
  if (!n) return <Panel title="Semantic search" icon={Sparkles} className="db-panel--promo">
    <p className="db-promo">Semantic search finds passages by what they mean, even when the exact words differ. It runs fully on this computer.</p>
    <button type="button" className="ui-button" onClick={onSearch}><BrainCircuit size={16}/>Try semantic search</button>
  </Panel>;
  const runtimes = Object.entries(s.runtimes || {}).map(([key, value]) => {
    const [backend, device = 'cpu'] = key.split(/_(?=[^_]+$)/);
    return {key, text: `${RUNTIME[backend] || backend} on ${device.toUpperCase()}`, value};
  }).sort((a, b) => b.value - a.value);
  return <Panel title="Semantic search" icon={Sparkles} hint={`Averages across your ${count(n)} semantic ${n === 1 ? 'search' : 'searches'}`}>
    <dl className="db-facts">
      <div><dt><Cpu size={15} aria-hidden="true"/>Model start and query</dt><dd>{s.modelLoadMs != null ? duration(s.modelLoadMs / n) : '—'}</dd></div>
      <div><dt><FileStack size={15} aria-hidden="true"/>Preparing new files</dt><dd>{s.prepareMs != null ? duration(s.prepareMs / n) : '—'}</dd></div>
      <div><dt><Gauge size={15} aria-hidden="true"/>Ranking passages</dt><dd>{s.scoringMs != null ? duration(s.scoringMs / n) : '—'}</dd></div>
      <div><dt><AlertTriangle size={15} aria-hidden="true"/>Switched from GPU to CPU</dt><dd>{count(s.fallbacks)}</dd></div>
    </dl>
    {runtimes.length > 0 && <p className="db-runtimes">Ran with {runtimes.map(runtime => `${runtime.text} (${count(runtime.value)})`).join(', ')}.</p>}
  </Panel>;
}


// Share of files read by type: top five types plus "Other", each type always in its own colour.
export function TypeDonut({formats}) {
  const [hover, setHover] = useState(null);
  const total = formats.reduce((sum, item) => sum + item.processed, 0);
  if (!total) return <div className="db-donut db-donut--empty"><p>Your file types show up here after your first search.</p></div>;
  const top = formats.filter(item => item.processed > 0).slice(0, 5);
  const rest = total - top.reduce((sum, item) => sum + item.processed, 0);
  const slices = [...top.map(item => ({key: item.format, text: formatName(item.format), value: item.processed, color: formatColor(item.format)})),
    ...(rest > 0 ? [{key: 'rest', text: 'Other types', value: rest, color: OTHER_COLOR}] : [])];
  const radius = 54, circumference = 2 * Math.PI * radius, gap = slices.length > 1 ? 2.5 : 0;
  let offset = 0;
  const active = slices.find(slice => slice.key === hover);
  return <div className="db-donut" onMouseLeave={() => setHover(null)}>
    <div className="db-donut__chart">
      <svg viewBox="0 0 140 140" role="img" aria-label={`Files searched by type: ${slices.map(slice => `${slice.text} ${percent(slice.value, total)}`).join(', ')}`}>
        <circle cx="70" cy="70" r={radius} className="db-donut__track"/>
        {slices.map(slice => {
          const length = Math.max(.5, slice.value / total * circumference - gap);
          const dash = <circle key={slice.key} cx="70" cy="70" r={radius} stroke={slice.color} strokeDasharray={`${length} ${circumference}`}
            strokeDashoffset={-offset} className={`db-donut__slice${hover && hover !== slice.key ? ' is-dim' : ''}`} onMouseEnter={() => setHover(slice.key)}/>;
          offset += slice.value / total * circumference;
          return dash;
        })}
      </svg>
      <div className="db-donut__center" aria-hidden="true">
        {active ? <><strong>{percent(active.value, total)}</strong><span>{active.text}</span></> : <><strong>{compact(total)}</strong><span>files</span></>}
      </div>
    </div>
    <ul className="db-donut__legend">
      {slices.map(slice => <li key={slice.key} className={hover === slice.key ? 'is-active' : ''} onMouseEnter={() => setHover(slice.key)}>
        <i style={{background: slice.color}} aria-hidden="true"/><span>{slice.text}</span><b>{percent(slice.value, total)}</b>
      </li>)}
    </ul>
  </div>;
}

// The calm default: a handful of numbers people care about.
export function SimpleSummary({d}) {
  const perSecond = d.totalMs ? d.filesProcessed / (d.totalMs / 1000) : null;
  return <div className="db-simple">
    <div className="db-tiles">
      <Tile icon={FileStack} tone="blue" title="Files searched" value={compact(d.filesProcessed)} note="Across all your searches"/>
      <Tile icon={CheckCircle2} tone="green" title="Files with results" value={compact(d.filesMatched)} note={d.filesMatched ? `${count(d.passages)} matching passages` : 'Nothing found yet'}/>
      <Tile icon={Timer} tone="violet" title="Time spent searching" value={d.timed ? duration(d.totalMs) : '—'}
        note={perSecond ? `About ${compact(Math.round(perSecond))} files read per second` : 'Adds up as you search'}/>
      <Tile icon={Gauge} tone="gold" title="Average search" value={duration(d.averageMs)} note={d.timed ? 'From pressing Search to results' : 'No timed searches yet'}/>
    </div>
  </div>;
}
