import React, { useMemo, useRef, useState } from 'react';
import { motion, useReducedMotion } from 'framer-motion';
import { CalendarDays, FilePen, FilterX, History, Lock, Search, X } from 'lucide-react';
import Select from '../common/Select';
import ContentTransition from '../common/ContentTransition';
import EditHistoryCard, { EDIT_KINDS, describeRule, describeStep, editKind } from '../history/EditHistoryCard';
import { FilterChips, Heatmap, WHEN, since } from './LocalHistory';
import { useEditHistory, useSoftRefresh } from '../../hooks/queries';
import { cadProblem, cadSettings } from '../history/cadHistory';

// PDF history for the signed-in account: PDF Editor saves, Bulk Edit runs/checks and PDF to CAD conversions.
// Read from this PC's encrypted store only, kept apart from the search history, memory-cached only.
const TABS = [['edits', 'Recent work', FilePen], ['activity', 'Activity', CalendarDays]];
const NO_FILTERS = {kind: 'all', when: 'any', result: 'any', text: ''};
const RESULTS = [['any', 'Any result'], ['ok', 'Worked'], ['problem', 'Had a problem']];
const has = (text, query) => String(text || '').toLowerCase().includes(query);
const problem = item => item.kind === 'single' ? item.status === 'failed' : item.kind === 'cad' ? cadProblem(item)
  : (item.totals?.failed || 0) > 0 || item.state === 'failed';

export default function EditHistory() {
  const [tab, setTab] = useState('edits');
  const [open, setOpen] = useState(null);
  const [filters, setFilters] = useState(NO_FILTERS);
  const reduced = useReducedMotion();
  const history = useEditHistory();
  const bodyRef = useRef(null);
  useSoftRefresh(bodyRef, history.data);
  const data = history.data || {edits: [], runs: [], error: history.isError ? 'Your history could not be read on this PC.' : ''};
  const loading = history.isPending;
  const set = key => value => setFilters(previous => ({...previous, [key]: value}));

  const edits = useMemo(() => {
    const query = filters.text.trim().toLowerCase();
    const from = since(filters.when);
    return data.edits.filter(item => {
      if (filters.kind !== 'all' && editKind(item) !== filters.kind) return false;
      if (from && item.at < from) return false;
      if (filters.result === 'ok' && problem(item)) return false;
      if (filters.result === 'problem' && !problem(item)) return false;
      if (!query) return true;
      // A save's output is a path; a bulk run's or conversion's output is {folder, ...}.
      return has(item.source, query) || (typeof item.output === 'string' && has(item.output, query)) || has(item.output?.folder, query)
        || (item.texts || []).some(text => has(text.text, query)) || (item.files || []).some(file => has(file.path, query))
        || (item.rules || []).some(rule => has(describeRule(rule), query)) || (item.steps || []).some(step => has(describeStep(step), query))
        || (item.kind === 'cad' && (has('pdf to cad dxf', query) || cadSettings(item).some(text => has(text, query))));
    });
  }, [data.edits, filters]);
  const empty = !loading && !data.error && !data.edits.length;
  const active = filters.kind !== 'all' || filters.when !== 'any' || filters.result !== 'any' || filters.text;
  const kindCount = kind => data.edits.filter(item => editKind(item) === kind).length;

  return <section className="db-panel db-history" id="your-history" aria-labelledby="db-edit-history-title">
    <header className="db-panel__header">
      <div>
        <h2 id="db-edit-history-title"><History size={18} aria-hidden="true"/>Your PDF history</h2>
        <p>Files you saved in the PDF Editor, every Bulk Edit run or check and every PDF to CAD conversion: what changed, where the files went, and how it went. Open a card for every detail.</p>
      </div>
      <span className="db-private" title="Stored encrypted on this PC for your account only. Never sent to FileFlow's servers."><Lock size={14} aria-hidden="true"/>Only on this PC, only for you</span>
    </header>
    <div className="db-history__bar">
      <div className="db-subtabs" role="tablist" aria-label="PDF history views">
        {TABS.map(([key, text, Icon]) => <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>
          {tab === key && <motion.span layoutId="db-edit-history-pill" className="db-pill" transition={reduced ? {duration: 0} : {type: 'spring', stiffness: 420, damping: 36}}/>}
          <span className="db-pill__label"><Icon size={15} aria-hidden="true"/>{text}</span></button>)}
      </div>
      {tab === 'edits' && !loading && !data.error && !empty && <>
        <FilterChips label="Kind of work" value={filters.kind} onChange={set('kind')} items={[['all', 'All', null, data.edits.length],
          ...Object.entries(EDIT_KINDS).map(([key, kind]) => [key, kind.name, kind.icon, kindCount(key), `edit-${key}`])]}/>
        <label className="hfilter__search">
          <Search size={15} aria-hidden="true"/>
          <input className="ui-input" value={filters.text} onChange={event => set('text')(event.target.value)} placeholder="Filter by file, folder or words" aria-label="Filter PDF history"/>
          {filters.text && <button type="button" className="hfilter__clear" aria-label="Clear the filter text" onClick={() => set('text')('')}><X size={14}/></button>}
        </label>
        <Select className="hfilter__select" value={filters.when} onChange={event => set('when')(event.target.value)} aria-label="When">
          {WHEN.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
        </Select>
        <Select className="hfilter__select" value={filters.result} onChange={event => set('result')(event.target.value)} aria-label="Result">
          {RESULTS.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
        </Select>
        {active && <button type="button" className="ui-button ui-button--sm ui-button--ghost hfilter__reset" onClick={() => setFilters(NO_FILTERS)}><FilterX size={14} aria-hidden="true"/>Clear filters</button>}
      </>}
    </div>
    <div className="db-history__body" role="tabpanel" ref={bodyRef}><ContentTransition viewKey={tab + (loading ? '-loading' : '')}>
      {data.error ? <p className="db-history__note">{data.error}</p>
        : loading ? <p className="db-history__note">Loading your history…</p>
        : tab === 'activity' ? <Heatmap runs={data.runs} noun={['edit or conversion', 'edits and conversions']}/>
        : empty ? <p className="db-history__note">Nothing here yet. Files you save in the PDF Editor, your Bulk Edit runs and your PDF to CAD conversions will show up here.</p>
        : !edits.length ? <p className="db-history__note">Nothing matches these filters. <button type="button" className="ui-link" onClick={() => setFilters(NO_FILTERS)}>Clear filters</button></p>
        : <ul className="hsearch-list">{edits.map(item => <EditHistoryCard key={item.id} item={item} expanded={open === item.id}
          onToggle={() => setOpen(open === item.id ? null : item.id)}/>)}</ul>}
    </ContentTransition></div>
  </section>;
}
