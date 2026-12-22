import React, { useCallback, useMemo, useRef, useState } from 'react';
import { motion, useReducedMotion } from 'framer-motion';
import { useNavigate } from 'react-router-dom';
import { CalendarDays, Eye, ExternalLink, FileDown, FileText, FilterX, FolderOpen, History, Lock, Search, X } from 'lucide-react';
import Select from '../common/Select';
import { MODE_ICONS } from '../history/HistorySearchCard';
import ContentTransition from '../common/ContentTransition';
import HistorySearchCard from '../history/HistorySearchCard';
import { relative } from './dashFormat';
import { fileName, MODE_NAMES, parentFolder } from '../../services/history.service';
import { useHistoryOverview, useSoftRefresh } from '../../hooks/queries';
import { historyChanged } from '../../lib/queryClient';

// Real history for the signed-in account, read from this PC only (encrypted by the engine).
// Deliberately not cached in localStorage (shared by every account on the PC); the cache is in memory only.
const OPS = {opened: ['Opened', ExternalLink], previewed: ['Previewed', Eye], exported: ['Exported', FileDown], found: ['Found in a search', Search]};
const TABS = [['searches', 'Recent searches', Search], ['files', 'Recent files', FileText], ['activity', 'Activity', CalendarDays]];
const ext = path => (fileName(path).split('.').pop() || '').toLowerCase().slice(0, 5);

export const WHEN = [['any', 'Any time'], ['today', 'Today'], ['week', 'Last 7 days'], ['month', 'Last 30 days'], ['year', 'Last year']];
export const since = when => {
  if (when === 'any') return 0;
  const start = new Date(); start.setHours(0, 0, 0, 0);
  if (when === 'week') start.setDate(start.getDate() - 6);
  if (when === 'month') start.setDate(start.getDate() - 29);
  if (when === 'year') start.setFullYear(start.getFullYear() - 1);
  return start.getTime() / 1000;
};
const RESULTS = [['any', 'Any result'], ['found', 'Found files'], ['none', 'Found nothing']];
const NO_FILTERS = {mode: 'all', when: 'any', results: 'any', text: '', action: 'all'};
const has = (text, query) => String(text || '').toLowerCase().includes(query);

export function FilterChips({ value, onChange, items, label }) {
  return <div className="hfilter__chips" role="radiogroup" aria-label={label}>
    {items.map(([key, text, Icon, count, tone]) => <button key={key} type="button" role="radio" aria-checked={value === key}
      className={`hfilter__chip${tone ? ` hfilter__chip--${tone}` : ''}${value === key ? ' is-on' : ''}`} onClick={() => onChange(key)}>
      {Icon && <Icon size={14} aria-hidden="true"/>}{text}{count != null && <small>{count}</small>}
    </button>)}
  </div>;
}

function HistoryFilters({ tab, filters, setFilters, searches, files }) {
  const set = key => value => setFilters(prev => ({...prev, [key]: value}));
  const active = tab === 'searches'
    ? filters.mode !== 'all' || filters.when !== 'any' || filters.results !== 'any' || filters.text
    : filters.action !== 'all' || filters.when !== 'any' || filters.text;
  const modeCount = mode => searches.filter(item => (item.options?.search_type || 'standard') === mode).length;
  const actionCount = action => files.filter(item => item.action === action).length;
  return <>
    {tab === 'searches'
      ? <FilterChips label="Search type" value={filters.mode} onChange={set('mode')} items={[['all', 'All types', null, searches.length],
        ...['standard', 'fuzzy', 'semantic'].map(mode => [mode, MODE_NAMES[mode], MODE_ICONS[mode], modeCount(mode), mode])]}/>
      : <FilterChips label="What happened" value={filters.action} onChange={set('action')} items={[['all', 'All', null, files.length],
        ...Object.entries(OPS).map(([key, [text, Icon]]) => [key, key === 'found' ? 'Found' : text, Icon, actionCount(key)])]}/>}
    <label className="hfilter__search">
        <Search size={15} aria-hidden="true"/>
        <input className="ui-input" value={filters.text} onChange={event => set('text')(event.target.value)}
          placeholder={tab === 'searches' ? 'Filter by word, file or folder' : 'Filter by file or folder name'} aria-label="Filter history"/>
        {filters.text && <button type="button" className="hfilter__clear" aria-label="Clear the filter text" onClick={() => set('text')('')}><X size={14}/></button>}
      </label>
      <Select className="hfilter__select" value={filters.when} onChange={event => set('when')(event.target.value)} aria-label="When">
        {WHEN.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </Select>
      {tab === 'searches' && <Select className="hfilter__select" value={filters.results} onChange={event => set('results')(event.target.value)} aria-label="Results">
        {RESULTS.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </Select>}
      {active && <button type="button" className="ui-button ui-button--sm ui-button--ghost hfilter__reset" onClick={() => setFilters(NO_FILTERS)}><FilterX size={14} aria-hidden="true"/>Clear filters</button>}
  </>;
}

export function Heatmap({ runs, noun = ['search', 'searches'] }) {
  const [hover, setHover] = useState(null);
  const weeks = 26;
  const cells = useMemo(() => {
    const perDay = new Map();
    for (const at of runs) {
      const day = new Date(at * 1000); day.setHours(0, 0, 0, 0);
      perDay.set(day.getTime(), (perDay.get(day.getTime()) || 0) + 1);
    }
    const end = new Date(); end.setHours(0, 0, 0, 0);
    const start = new Date(end); start.setDate(end.getDate() - end.getDay() - (weeks - 1) * 7);
    return Array.from({length: weeks * 7}, (_, index) => {
      const date = new Date(start); date.setDate(start.getDate() + index);
      return {date, value: date > end ? null : perDay.get(date.getTime()) || 0};
    });
  }, [runs]);
  const level = value => value == null ? 'none' : value === 0 ? 0 : value < 3 ? 1 : value < 6 ? 2 : value < 10 ? 3 : 4;
  const months = [];
  cells.forEach((cell, index) => { if (index % 7 === 0 && (index === 0 || cell.date.getDate() <= 7)) months.push({week: index / 7, text: cell.date.toLocaleDateString(undefined, {month: 'short'})}); });
  return <div className="db-heat">
    <div className="db-heat__months" aria-hidden="true" style={{gridTemplateColumns: `repeat(${weeks}, 1fr)`}}>
      {months.map(month => <span key={month.week} style={{gridColumn: month.week + 1}}>{month.text}</span>)}
    </div>
    <div className="db-heat__body">
      <div className="db-heat__days" aria-hidden="true"><span/><span>Mon</span><span/><span>Wed</span><span/><span>Fri</span><span/></div>
      <div className="db-heat__grid" style={{gridTemplateColumns: `repeat(${weeks}, 1fr)`}} onMouseLeave={() => setHover(null)}>
        {cells.map((cell, index) => <span key={index} className={`db-heat__cell db-heat__cell--${level(cell.value)}`} style={{gridRow: index % 7 + 1, gridColumn: Math.floor(index / 7) + 1}}
          onMouseEnter={() => cell.value != null && setHover(cell)}/>)}
      </div>
    </div>
    <div className="db-heat__foot">
      <span className="db-heat__readout" aria-live="polite">{hover ? <><b>{hover.value} {hover.value === 1 ? noun[0] : noun[1]}</b> on {hover.date.toLocaleDateString(undefined, {weekday: 'long', month: 'short', day: 'numeric'})}</> : `${runs.length} ${runs.length === 1 ? noun[0] : noun[1]} in the last 6 months. Point at a day to see its ${noun[1]}.`}</span>
      <span className="db-heat__legend" aria-hidden="true">Less{[0, 1, 2, 3, 4].map(step => <i key={step} className={`db-heat__cell db-heat__cell--${step}`}/>)}More</span>
    </div>
  </div>;
}

export default function LocalHistory({ actor }) {
  const [tab, setTab] = useState('searches');
  const [openResults, setOpenResults] = useState(null);
  const [filters, setFilters] = useState(NO_FILTERS);
  const reduced = useReducedMotion();
  const navigate = useNavigate();

  // Kept in memory per account (never on disk): the last list shows at once and is re-read quietly.
  // The key holds the account id and the cache is emptied on sign-out/switch, so accounts never mix.
  const history = useHistoryOverview();
  const data = history.data ? {...history.data, loading: false} : {status: null, searches: [], files: [], runs: [], loading: history.isPending, error: history.isError ? 'Your history could not be read on this PC.' : ''};
  const load = useCallback(() => historyChanged(actor), [actor]);
  const bodyRef = useRef(null);
  useSoftRefresh(bodyRef, history.data);

  const searches = useMemo(() => {
    const query = filters.text.trim().toLowerCase();
    const from = since(filters.when);
    return data.searches.filter(item => {
      const found = item.last?.matched || 0;
      if (filters.mode !== 'all' && (item.options?.search_type || 'standard') !== filters.mode) return false;
      if (from && item.lastRun < from) return false;
      if (filters.results === 'found' && !found) return false;
      if (filters.results === 'none' && found) return false;
      return !query || item.keywords.some(word => has(word, query)) || item.paths.some(path => has(path, query))
        || (item.last?.found || []).some(file => has(fileName(file.path), query));
    });
  }, [data.searches, filters]);
  const files = useMemo(() => {
    const query = filters.text.trim().toLowerCase();
    const from = since(filters.when);
    return data.files.filter(item => (filters.action === 'all' || item.action === filters.action) && (!from || item.last >= from) && (!query || has(item.path, query)));
  }, [data.files, filters]);
  const nothingMatches = <p className="db-history__note">Nothing matches these filters. <button type="button" className="ui-link" onClick={() => setFilters(NO_FILTERS)}>Clear filters</button></p>;

  const runSearch = (item, run) => navigate('/functions/search', {state: {historyId: item.id, run}});
  const empty = !data.loading && !data.error && !data.searches.length && !data.files.length;

  return <section className="db-panel db-history" id="your-history" aria-labelledby="db-history-title">
    <header className="db-panel__header">
      <div>
        <h2 id="db-history-title"><History size={18} aria-hidden="true"/>Your history</h2>
        <p>Searches you ran and files you opened, previewed or exported. See what a search found, run it again, or load it and change what you need first.</p>
      </div>
      <span className="db-private" title="Stored encrypted on this PC for your account only. Never sent to FileFlow's servers."><Lock size={14} aria-hidden="true"/>Only on this PC, only for you</span>
    </header>
    <div className="db-history__bar">
      <div className="db-subtabs" role="tablist" aria-label="History views">
        {TABS.map(([key, text, Icon]) => <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>
          {tab === key && <motion.span layoutId="db-history-pill" className="db-pill" transition={reduced ? {duration: 0} : {type: 'spring', stiffness: 420, damping: 36}}/>}
          <span className="db-pill__label"><Icon size={15} aria-hidden="true"/>{text}</span></button>)}
      </div>
      {tab !== 'activity' && !data.loading && !data.error && !empty && <HistoryFilters tab={tab} filters={filters} setFilters={setFilters} searches={data.searches} files={data.files}/>}
    </div>
    <div className="db-history__body" role="tabpanel" ref={bodyRef}><ContentTransition viewKey={tab + (data.loading ? '-loading' : '')}>
      {data.error ? <p className="db-history__note">{data.error}</p>
        : data.loading ? <p className="db-history__note">Loading your history…</p>
        : empty ? <p className="db-history__note">Nothing here yet. Your searches and the files you open will show up here.</p>
        : <>
          {tab === 'searches' && (!data.searches.length ? <p className="db-history__note">No searches saved yet.</p> : !searches.length ? nothingMatches : <ul className="hsearch-list">
            {searches.map(item => <HistorySearchCard key={item.id} item={item} expanded={openResults === item.id} onOpened={load}
              onToggle={() => setOpenResults(openResults === item.id ? null : item.id)} onEdit={() => runSearch(item, false)} onRun={() => runSearch(item, true)}/>)}
          </ul>)}
          {tab === 'files' && (!data.files.length ? <p className="db-history__note">No files saved yet.</p> : !files.length ? nothingMatches : <ul className="db-list db-list--history db-list--files">
            {files.map(item => {
              const [text, Icon] = OPS[item.action] || OPS.found;
              return <li key={item.id} className="db-list__item">
                <span className={`db-filetag db-filetag--${ext(item.path)}`}>{ext(item.path) || 'file'}</span>
                <span className="db-list__main"><strong title={item.path}>{fileName(item.path)}</strong>
                  <small>{item.exists ? parentFolder(item.path) : 'No longer on this PC'} · <span className="db-history__op"><Icon size={12} aria-hidden="true"/>{text}</span> · {relative(item.last * 1000)}</small></span>
                <span className="db-history__actions">
                  <button type="button" className="ui-button ui-button--sm" disabled={!item.exists} onClick={() => window.pywebview?.api?.show_in_explorer(item.path)}><FolderOpen size={14} aria-hidden="true"/>Show in folder</button>
                  <button type="button" className="ui-button ui-button--sm" disabled={!item.exists} onClick={async () => { await window.pywebview?.api?.open_file(item.path); load(); }}><ExternalLink size={14} aria-hidden="true"/>Open</button>
                </span>
              </li>;
            })}
          </ul>)}
          {tab === 'activity' && <Heatmap runs={data.runs}/>}
        </>}
    </ContentTransition></div>
  </section>;
}
