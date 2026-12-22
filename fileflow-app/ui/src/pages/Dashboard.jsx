import React, { useCallback, useEffect, useRef, useState } from 'react';
import { motion, useReducedMotion } from 'framer-motion';
import { useLocation, useNavigate } from 'react-router-dom';
import { BarChart3, FilePen, LayoutDashboard, RefreshCw, Search, ShieldCheck, Sparkle } from 'lucide-react';
import PillTabs from '../components/common/PillTabs';
import EditStatistics from '../components/dashboard/EditStats';
import EditHistory from '../components/dashboard/EditHistory';
import PageHeading from '../components/PageHeading';
import DashboardStatistics from '../components/DashboardStatistics';
import ContentTransition from '../components/common/ContentTransition';
import LocalHistory from '../components/dashboard/LocalHistory';
import { useAuthStore } from '../store/useAuthStore';
import { useMyStatistics, useSoftRefresh } from '../hooks/queries';
import { relative } from '../components/dashboard/dashFormat';
import { useRememberedShape } from '../utils/skeletonShape';

const VIEWS = [['simple', 'Simple', Sparkle], ['detailed', 'Detailed', BarChart3]];
const readView = () => { try { return localStorage.getItem('fileflow_dashboard_view') === 'detailed' ? 'detailed' : 'simple'; } catch { return 'simple'; } };
// Searching and PDF work (editing and PDF to CAD) are shown separately: one switch changes both the totals and the history below.
const AREAS = [{key: 'search', label: 'Search', icon: Search}, {key: 'pdf', label: 'PDF tools', icon: FilePen}];
const readArea = () => { try { return localStorage.getItem('fileflow_dashboard_area') === 'pdf' ? 'pdf' : 'search'; } catch { return 'search'; } };
const LEADS = {search: {simple: 'A quick look at your searching.', detailed: 'Everything about how your searches run.'},
  pdf: {simple: 'A quick look at your PDF editing and PDF to CAD conversions.', detailed: 'Everything about your PDF Editor saves, Bulk Edit runs and PDF to CAD conversions.'}};

export default function Dashboard() {
  const user = useAuthStore(state => state.user);
  const actor = user?._id;
  const navigate = useNavigate();
  const location = useLocation();
  const reduced = useReducedMotion();
  const [, setTick] = useState(0);
  const [view, setView] = useState(readView);
  const changeView = next => { setView(next); try { localStorage.setItem('fileflow_dashboard_view', next); } catch { /* storage unavailable */ } };
  const [area, setArea] = useState(readArea);
  const changeArea = next => { setArea(next); try { localStorage.setItem('fileflow_dashboard_area', next); } catch { /* storage unavailable */ } };

  // Cached in memory: the last totals show at once, and a quiet check updates them if they changed.
  const stats = useMyStatistics();
  const statsRef = useRef(null);
  const data = stats.data ?? null;
  useSoftRefresh(statsRef, data);
  const busy = stats.isFetching;
  const loadedAt = stats.dataUpdatedAt ? new Date(stats.dataUpdatedAt) : null;
  // An error only replaces the page when there is nothing cached to show.
  const error = stats.isError && !data ? (stats.error?.response?.status === 404 ? 'Statistics are not available on the server yet.' : 'We couldn\'t load your statistics. Check your connection and try again.') : '';
  // "See all your history" on the search page lands on the history panel.
  useEffect(() => {
    if (location.state?.focus !== 'history') return undefined;
    const timer = setTimeout(() => document.getElementById('your-history')?.scrollIntoView({behavior: reduced ? 'auto' : 'smooth', block: 'start'}), 350);
    return () => clearTimeout(timer);
  }, [location.state, reduced]);
  useEffect(() => { const timer = setInterval(() => setTick(value => value + 1), 30000); return () => clearInterval(timer); }, []);

  const shape = useRememberedShape(actor ? `my_statistics_${actor}` : null, data, Boolean(data));
  const openSearch = useCallback(() => navigate('/functions/search'), [navigate]);
  const openEditor = useCallback(() => navigate('/functions/pdf-editor'), [navigate]);
  const { refetch } = stats;
  const retry = useCallback(() => { refetch(); }, [refetch]);

  return <motion.div className="db-page" initial={{opacity: 0, y: reduced ? 0 : 10}} animate={{opacity: 1, y: 0}} exit={{opacity: 0}}
    transition={{duration: reduced ? 0 : .2, ease: [0.16, 1, 0.3, 1]}}>
    <PageHeading title="Dashboard" icon={LayoutDashboard} actions={<div className="db-heading-actions">
      <PillTabs id="db-area" label="Show" items={AREAS} value={area} onChange={changeArea} className="db-area"/>
      <div className="db-viewswitch" role="radiogroup" aria-label="Dashboard view">
        {VIEWS.map(([key, text, Icon]) => <button key={key} type="button" role="radio" aria-checked={view === key} onClick={() => changeView(key)}>
          {view === key && <motion.span layoutId="db-view-pill" className="db-pill" transition={reduced ? {duration: 0} : {type: 'spring', stiffness: 420, damping: 36}}/>}
          <span className="db-pill__label"><Icon size={15} aria-hidden="true"/>{text}</span></button>)}
      </div>
      <button type="button" className="ui-button" onClick={retry} disabled={busy || !actor} aria-label="Refresh statistics">
        <RefreshCw size={16} className={busy ? 'animate-spin' : ''}/><span className="db-hide-narrow">Refresh</span>
      </button>
      {area === 'pdf' ? <button type="button" className="ui-button ui-button--gold" onClick={openEditor}><FilePen size={16}/>Edit a PDF</button>
        : <button type="button" className="ui-button ui-button--gold" onClick={openSearch}><Search size={16}/>New search</button>}
    </div>}/>
    <p className="db-lead">{LEADS[area][view === 'detailed' ? 'detailed' : 'simple']}{loadedAt && <span> Updated {relative(loadedAt)}.</span>}</p>

    {!actor ? <div className="db-alert" role="alert"><span>Sign in to see your statistics.</span></div> :
      <ContentTransition viewKey={`${area}-${view}`}><div ref={statsRef}>{area === 'pdf'
        ? <EditStatistics editing={data?.editing} loading={stats.isPending && Boolean(actor)} error={error} name={user?.name} onRetry={retry} onOpen={openEditor} view={view} shape={shape?.editing}/>
        : <DashboardStatistics data={data?.totals ? data : null} loading={stats.isPending && Boolean(actor)} error={error} name={user?.name} onRetry={retry} onSearch={openSearch} view={view} shape={shape?.totals ? shape : null}/>}</div></ContentTransition>}

    {actor && <ContentTransition viewKey={area}>{area === 'pdf' ? <EditHistory/> : <LocalHistory actor={actor}/>}</ContentTransition>}

    <footer className="db-footer"><ShieldCheck size={15} aria-hidden="true"/>
      The statistics above are totals only. Your history stays encrypted on this PC for your account; FileFlow never sends your search words, file names, folders, file contents or the text you edit to the cloud.
    </footer>
  </motion.div>;
}
