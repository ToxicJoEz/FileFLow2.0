import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, AlertOctagon, DraftingCompass, FilePen, LayoutDashboard, List, RefreshCw, Search, ShieldCheck, Users } from 'lucide-react';
import PillTabs from '../components/common/PillTabs';
import ContentTransition from '../components/common/ContentTransition';
import CustomSelect from '../components/common/Select';
import PageHeading from '../components/PageHeading';
import Skeleton, { SkeletonText } from '../components/common/Skeleton';
import { useRememberedShape } from '../utils/skeletonShape';
import { SAMPLE_CAD_LOGS, SAMPLE_EDIT_LOGS, SAMPLE_LOGS } from '../components/admin-logs/sampleLogs';
import PdfOverview from '../components/admin-logs/PdfOverview';
import CadOverview from '../components/admin-logs/CadOverview';
import DiagnosticsDelivery from '../components/DiagnosticsDelivery';
import AdminAccountStatistics from '../components/AdminAccountStatistics';
import { useAdminLogs, useLogFacets, useSoftRefresh } from '../hooks/queries';
import { ActiveChips, FilterDrawer, QuickFilters } from '../components/admin-logs/FilterPanel';
import Overview from '../components/admin-logs/Overview';
import EventTable from '../components/admin-logs/EventTable';
import EventDetail from '../components/admin-logs/EventDetail';
import IssuesView from '../components/admin-logs/IssuesView';
import { RANGES, emptyFilters, number, quickKeysFor, relative, sortsFor, toParams } from '../components/admin-logs/logFormat';

const LIMIT = 25;
const TABS = [['overview', 'Overview', LayoutDashboard], ['events', 'Events', List], ['issues', 'Problems', AlertOctagon], ['accounts', 'Accounts', Users]];
// Search records, PDF editing records and PDF to CAD records are three separate views of this page.
const AREAS = [{key: 'search', label: 'Search', icon: Search}, {key: 'pdf', label: 'PDF editing', icon: FilePen},
  {key: 'cad', label: 'PDF to CAD', icon: DraftingCompass}];
const LEADS = {search: 'Technical records from every desktop search, preview and export.',
  pdf: 'Technical records from every PDF Editor save and Bulk Edit run or check.',
  cad: 'Technical records from every PDF to CAD conversion.'};
const SAMPLES = {search: SAMPLE_LOGS, pdf: SAMPLE_EDIT_LOGS, cad: SAMPLE_CAD_LOGS};
const SHAPES = {search: 'admin_logs', pdf: 'admin_logs_pdf', cad: 'admin_logs_cad'};
const remembered = (key, fallback) => { try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; } };
const remember = (key, value) => { try { localStorage.setItem(key, value); } catch { /* storage unavailable */ } };

export default function AdminLogs() {
  const [area, setArea] = useState(() => { const saved = remembered('fileflow_admin_logs_area', 'search'); return SAMPLES[saved] ? saved : 'search'; });
  const [tab, setTab] = useState(() => remembered('fileflow_admin_logs_tab', 'overview'));
  const [filters, setFilters] = useState(emptyFilters);
  const [days, setDays] = useState(() => remembered('fileflow_admin_logs_days', '7'));
  const [sort, setSort] = useState('newest');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState(null);
  const [drawer, setDrawer] = useState(false);
  const [, setTick] = useState(0);

  // The view (filters, page, sort, days) is the cache key; the exact start time is worked out when it loads.
  const view = useMemo(() => ({...toParams(filters), area, page, limit: LIMIT, sort, days}), [filters, area, page, days, sort]);
  // Cached in memory: going back to a view shows it at once while it is re-checked quietly.
  const logsQuery = useAdminLogs(view);
  const facetsQuery = useLogFacets();
  const facets = facetsQuery.data ?? null;
  const data = logsQuery.data ?? null;
  const busy = logsQuery.isFetching;
  const loadedAt = logsQuery.dataUpdatedAt ? new Date(logsQuery.dataUpdatedAt) : null;
  const status = logsQuery.error?.response?.status;
  const error = !logsQuery.isError || data ? '' : status === 403 ? 'Administrator access is required.' :
    status === 404 ? 'The admin diagnostics API is not available. Deploy the updated backend first.' :
      status === 400 ? 'The server did not accept one of these filters. Deploy the updated backend, or clear the filters.' :
        'Unable to load diagnostics. Check your connection and try again.';
  const [accountsRefresh, setAccountsRefresh] = useState(0);
  const refreshAll = () => { logsQuery.refetch(); facetsQuery.refetch(); setAccountsRefresh(value => value + 1); };
  const contentRef = useRef(null);
  useSoftRefresh(contentRef, data);
  useEffect(() => { const timer = setInterval(() => setTick(value => value + 1), 30000); return () => clearInterval(timer); }, []);

  const update = useCallback((key, value) => {
    setFilters(previous => ({...previous, [key]: value ?? ''}));
    setPage(1); setSelected(null);
  }, []);
  const clear = useCallback(() => { setFilters(emptyFilters()); setPage(1); }, []);
  const closeDetail = useCallback(() => setSelected(null), []);
  const closeDrawer = useCallback(() => setDrawer(false), []);
  const openEvents = (key, value) => { update(key, value); if (tab === 'overview' && key !== 'mode') changeTab('events'); };
  const changeTab = next => { setTab(next); remember('fileflow_admin_logs_tab', next); };
  // Switching between search, PDF editing and PDF to CAD starts from a clean view: their filters differ.
  const changeArea = next => {
    if (next === area) return;
    setArea(next); remember('fileflow_admin_logs_area', next);
    setFilters(previous => ({...emptyFilters(), actor: previous.actor})); setPage(1); setSelected(null);
    if (!sortsFor(next).some(([key]) => key === sort)) setSort('newest');
  };
  const quickKeys = quickKeysFor(area);
  const advancedCount = Object.entries(filters).filter(([key, value]) => value !== '' && !quickKeys.includes(key)).length;
  const summary = data?.summary;
  const logs = data?.logs;
  // The last diagnostics loaded on this PC: the loading skeleton is drawn from them so the page does not jump.
  const shape = useRememberedShape(SHAPES[area], data, Boolean(data));
  const sample = SAMPLES[area];

  // One view for the loaded data and for the skeleton, so both have exactly the same layout.
  const renderView = ({summary, logs}, live) => {
    const maxDuration = Math.max(1, ...(logs?.data || []).map(event => event.metrics.durationMs || 0));
    return summary.total === 0 ? <div className="al-empty">
      <ShieldCheck size={32} aria-hidden="true"/>
      <h2>No records match this view</h2>
      <p>Try a longer time range or remove a filter.</p>
      {live && Object.values(filters).some(Boolean) && <button type="button" className="ui-button" onClick={clear}>Clear all filters</button>}
    </div> : <>
      {tab === 'overview' && (area === 'cad' ? <CadOverview summary={summary} onFilter={openEvents}/>
        : area === 'pdf' ? <PdfOverview summary={summary} onFilter={openEvents}/> : <Overview summary={summary} onFilter={openEvents}/>)}
      {tab === 'issues' && <IssuesView summary={summary} onFilter={(key, value) => { update(key, value); changeTab('events'); }}/>}
      {tab === 'events' && <section className="al-panel al-panel--flush">
        <header className="al-panel__header al-panel__header--padded">
          <h2><List size={17} aria-hidden="true"/>Event log</h2>
          <div className="al-sort"><span id="al-sort-label">Sort</span><CustomSelect value={sort} aria-label="Sort events" onChange={event => { setSort(event.target.value); setPage(1); }}>
            {sortsFor(area).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
          </CustomSelect></div>
        </header>
        <EventTable area={area} logs={logs} page={page} limit={LIMIT} busy={live && logsQuery.isPlaceholderData} onPage={setPage} onSelect={setSelected} onFilter={update} maxDuration={maxDuration}/>
      </section>}
      {tab !== 'events' && summary.sampleSize < summary.total && <p className="al-note">Charts use the latest {number(summary.sampleSize)} of {number(summary.total)} matching records.</p>}
    </>;
  };

  return <div className="al-page">
    <PageHeading title="Admin logs" icon={Activity} actions={<div className="al-heading-actions">
      <PillTabs id="al-area" label="Records to show" items={AREAS} value={area} onChange={changeArea} className="al-area"/>
      <div className="al-range-select"><CustomSelect value={days} aria-label="Time range" onChange={event => { setDays(event.target.value); remember('fileflow_admin_logs_days', event.target.value); setPage(1); }}>
        {RANGES.map(([value, text]) => <option key={value || 'all'} value={value}>{text}</option>)}
      </CustomSelect></div>
      <button type="button" className="ui-button" onClick={refreshAll} disabled={busy} aria-label="Refresh">
        <RefreshCw size={16} className={busy ? 'animate-spin' : ''}/> Refresh
      </button>
    </div>}/>
    <p className="al-lead">{LEADS[area]} {loadedAt && <span>Updated {relative(loadedAt)}.</span>}</p>

    <nav className="al-tabs" aria-label="Log views">{TABS.map(([key, title, Icon]) => <button type="button" key={key} aria-current={tab === key ? 'page' : undefined} onClick={() => changeTab(key)}>
      <Icon size={16} aria-hidden="true"/>{title}{key === 'events' && logs ? <span className="al-count">{number(logs.total)}</span> :
        key === 'events' && busy ? <SkeletonText className="al-count">{number((shape?.logs || sample.logs).total)}</SkeletonText> : null}
    </button>)}</nav>

    {tab !== 'accounts' && <div className="al-filters">
      <QuickFilters area={area} filters={filters} onChange={update} onOpen={() => setDrawer(true)} advancedCount={advancedCount}/>
      <ActiveChips filters={filters} onChange={update} onClear={clear}/>
    </div>}

    {error && <div role="alert" className="al-alert">{error}</div>}

    <ContentTransition viewKey={`${area}-${tab}`}>
      {tab === 'accounts' ? <AdminAccountStatistics area={area} actor={filters.actor} refresh={accountsRefresh} onSelect={actor => update('actor', actor)}/> :
        busy && !data ? <Skeleton className="al-content" label="Loading diagnostics">{renderView(shape?.summary ? shape : sample, false)}</Skeleton> :
          !summary ? null : <div ref={contentRef} className={`al-content${logsQuery.isPlaceholderData ? ' al-content--busy' : ''}`} aria-busy={busy}>{renderView(data, true)}</div>}
    </ContentTransition>

    <footer className="al-footer">
      <span><ShieldCheck size={15} aria-hidden="true"/> Records are kept 90 days. They never contain search words, file names, paths, text that was found or typed, or raw error messages.</span>
      <details><summary>This computer's delivery status</summary><DiagnosticsDelivery/></details>
    </footer>

    <FilterDrawer area={area} open={drawer} onClose={closeDrawer} filters={filters} onChange={update} onClear={clear} facets={facets} matching={summary?.total}/>
    <EventDetail event={selected} onClose={closeDetail} onFilter={update}/>
  </div>;
}
