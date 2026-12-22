import React, { useEffect, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { useNavigate } from 'react-router-dom';
import {
  Activity, ArrowRight, CheckCircle2, Circle, Cloud, CloudOff, FileSearch,
  History, ScanText, Search, Tags, Layers, X, Wand2,
} from 'lucide-react';
import { average, compact, duration, formatColor, formatName, relative } from '../dashboard/dashFormat';
import Skeleton from '../common/Skeleton';
import { SAMPLE_STATISTICS } from '../DashboardStatistics';

const ease = [0.22, 1, 0.36, 1];

/* Online / offline. FileFlow signs in, syncs and reports through the internet. */
export function useOnline() {
  const [online, setOnline] = useState(() => (typeof navigator === 'undefined' ? true : navigator.onLine !== false));
  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener('online', on);
    window.addEventListener('offline', off);
    return () => { window.removeEventListener('online', on); window.removeEventListener('offline', off); };
  }, []);
  return online;
}

export function ConnectionPill({ online }) {
  return (
    <span className={`home-conn ${online ? 'is-online' : 'is-offline'}`} role="status">
      {online ? <Cloud size={13} aria-hidden="true" /> : <CloudOff size={13} aria-hidden="true" />}
      {online ? 'Connected' : 'Offline'}
    </span>
  );
}

/* Activity card: replaces the old "Local by design" card.
   While loading, the card is drawn from `shape` (the statistics seen last time) as a skeleton. */
function ActivityBody({ stats, error, online, onRetry, navigate }) {
  const totals = stats?.totals || {};
  const searches = totals.searches || 0;
  const avg = average(totals.durationMs, totals.timedSearches || searches);
  const formats = Object.entries(stats?.formats || {})
    .map(([key, v]) => ({ key, value: v?.processed || 0 }))
    .filter(f => f.value > 0)
    .sort((a, b) => b.value - a.value);
  const top = formats.slice(0, 4);
  const restValue = formats.slice(4).reduce((s, f) => s + f.value, 0);
  const all = formats.reduce((s, f) => s + f.value, 0);

  if (error || !online) return (
    <div className="home-activity__state">
      <CloudOff size={22} aria-hidden="true" />
      <p>{online ? "We couldn't load your activity." : 'FileFlow needs an internet connection to sync your activity.'}</p>
      {online && <button type="button" className="ui-button ui-button--ghost ui-button--sm" onClick={onRetry}>Try again</button>}
    </div>
  );
  if (searches === 0) return (
    <div className="home-activity__state">
      <FileSearch size={22} aria-hidden="true" />
      <p>No searches yet. Your totals show up here after your first search.</p>
      <button type="button" className="ui-button ui-button--gold ui-button--sm" onClick={() => navigate('/functions/search')}>
        <Search size={14} /> Start searching
      </button>
    </div>
  );
  return (
    <>
      <div className="home-activity__stats">
        <div><span className="home-activity__num">{compact(searches)}</span><span className="home-activity__lbl">Searches</span></div>
        <div><span className="home-activity__num">{compact(totals.filesProcessed)}</span><span className="home-activity__lbl">Files searched</span></div>
        <div><span className="home-activity__num">{duration(avg)}</span><span className="home-activity__lbl">Avg. search</span></div>
      </div>
      {all > 0 && (
        <div className="home-activity__mix">
          <div className="home-activity__bar" role="img" aria-label={`File types searched: ${top.map(f => `${formatName(f.key)} ${Math.round(f.value / all * 100)}%`).join(', ')}`}>
            {top.map(f => <motion.span key={f.key} style={{ background: formatColor(f.key) }} initial={{ width: 0 }} animate={{ width: `${f.value / all * 100}%` }} transition={{ duration: 0.7, ease }} />)}
            {restValue > 0 && <motion.span style={{ background: '#5f566e' }} initial={{ width: 0 }} animate={{ width: `${restValue / all * 100}%` }} transition={{ duration: 0.7, ease }} />}
          </div>
          <ul className="home-activity__legend">
            {top.map(f => <li key={f.key}><i style={{ background: formatColor(f.key) }} />{formatName(f.key)}</li>)}
            {restValue > 0 && <li><i style={{ background: '#5f566e' }} />Other</li>}
          </ul>
        </div>
      )}
      <footer className="home-activity__foot">
        <span><History size={13} aria-hidden="true" /> Last search {relative(stats?.lastSearchAt) || '—'}</span>
        <button type="button" className="ui-link" onClick={() => navigate('/dashboard')}>Open dashboard <ArrowRight size={13} /></button>
      </footer>
    </>
  );
}

function ActivityHead({ online }) {
  return (
    <header className="home-activity__head" data-skel-keep="">
      <h3><Activity size={16} aria-hidden="true" /> Your activity</h3>
      <ConnectionPill online={online} />
    </header>
  );
}

export function ActivityCard({ stats, loading, error, online, onRetry, shape }) {
  const navigate = useNavigate();
  if (loading) return (
    <Skeleton as="section" className="ui-panel home-activity h-full" label="Loading your activity">
      <ActivityHead online={online} />
      <ActivityBody stats={shape || SAMPLE_STATISTICS} online={online} navigate={navigate} />
    </Skeleton>
  );
  return (
    <section className="ui-panel home-activity h-full" aria-label="Your activity">
      <ActivityHead online={online} />
      <ActivityBody stats={stats} error={error} online={online} onRetry={onRetry} navigate={navigate} />
    </section>
  );
}

/* Getting started: a short checklist that disappears once done or dismissed. */
const START_KEY = 'fileflow_home_getting_started_hidden';

function startSteps(user, stats) {
  const searches = stats?.totals?.searches || 0;
  // A fuzzy or semantic search counts, whether the server reports it per mode or per scope.
  const modeCount = (mode) => (stats?.modeTotals?.[mode]?.searches || 0)
    + Object.values(stats?.modes?.[mode] || {}).reduce((sum, n) => sum + (Number(n) || 0), 0);
  const triedOtherModes = modeCount('fuzzy') + modeCount('semantic') > 0;
  const hasLinks = Object.values(user?.socialLinks || {}).some(Boolean);
  return [
    { key: 'account', label: 'Create your account', done: true },
    { key: 'profile', label: 'Add a photo or a short bio', done: Boolean(user?.hasAvatar || user?.bio), to: '/profile', cta: 'Edit profile' },
    { key: 'search', label: 'Run your first search', done: searches > 0, to: '/functions/search', cta: 'Search' },
    { key: 'modes', label: 'Try fuzzy or semantic search', done: triedOtherModes, to: '/functions/search', cta: 'Try it' },
    { key: 'links', label: 'Link your social profiles', done: hasLinks, to: '/profile#social', cta: 'Add links' },
  ];
}

function StartBody({ steps, onDismiss, navigate }) {
  const done = steps.filter(s => s.done).length;
  return (
    <>
      <header className="home-start__head">
        <div>
          <h3><Wand2 size={16} aria-hidden="true" /> Get the most out of FileFlow</h3>
          <p>{done} of {steps.length} done</p>
        </div>
        <button type="button" className="ui-icon-button" onClick={onDismiss} aria-label="Hide getting started"><X size={16} /></button>
      </header>
      <div className="home-start__progress" role="progressbar" aria-valuemin={0} aria-valuemax={steps.length} aria-valuenow={done}>
        <motion.span initial={{ width: 0 }} animate={{ width: `${done / steps.length * 100}%` }} transition={{ duration: 0.6, ease }} />
      </div>
      <ol className="home-start__list">
        {steps.map(s => (
          <li key={s.key} className={s.done ? 'is-done' : ''}>
            {s.done ? <CheckCircle2 size={18} aria-hidden="true" /> : <Circle size={18} aria-hidden="true" />}
            <span>{s.label}<span className="sr-only">{s.done ? ' (done)' : ''}</span></span>
            {!s.done && s.to && (
              <button type="button" className="ui-button ui-button--ghost ui-button--sm" onClick={() => navigate(s.to)}>{s.cta}</button>
            )}
          </li>
        ))}
      </ol>
    </>
  );
}

/* While the statistics load (`loading`), the checklist is drawn as a skeleton from the statistics seen last
   time (`shape`), so the page below it does not jump when it fills in. */
export function GettingStarted({ user, stats, loading = false, shape }) {
  const navigate = useNavigate();
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(START_KEY) === '1'; } catch { return false; } });
  const steps = startSteps(user, loading ? shape : stats);
  const allDone = steps.every(s => s.done);
  const dismiss = () => { setHidden(true); try { localStorage.setItem(START_KEY, '1'); } catch { /* ignore */ } };

  if (loading) return hidden || allDone ? null : (
    <Skeleton as="section" className="ui-panel home-start" label="Loading your checklist">
      <StartBody steps={steps} navigate={navigate} />
    </Skeleton>
  );
  return (
    <AnimatePresence initial={false}>
      {!hidden && !allDone && (
        <motion.section
          className="ui-panel home-start"
          aria-label="Getting started"
          initial={false} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, height: 0, marginBottom: 0, paddingTop: 0, paddingBottom: 0 }}
          transition={{ duration: 0.3, ease }}
        >
          <StartBody steps={steps} onDismiss={dismiss} navigate={navigate} />
        </motion.section>
      )}
    </AnimatePresence>
  );
}

/* Tools overview */
const TOOLS = [
  { key: 'search', title: 'Search', text: 'Find words, phrases or meaning inside PDFs, Word, Excel and more.', icon: Search, tone: '#bd8bd5', to: '/functions/search', ready: true },
  { key: 'ocr', title: 'OCR', text: 'Pull text out of scans and photos so you can search them.', icon: ScanText, tone: '#60a5fa', to: '/functions/ocr' },
  { key: 'bulk', title: 'Bulk edit', text: 'Rename, convert and tidy many files in one go.', icon: Layers, tone: '#f59e0b', to: '/functions/bulk-edit' },
  { key: 'meta', title: 'Metadata', text: 'View and clean up authors, titles and other file details.', icon: Tags, tone: '#34d399', to: '/functions/metadata' },
];

export function ToolsShowcase() {
  const navigate = useNavigate();
  return (
    <div className="home-tools">
      {TOOLS.map((t, i) => {
        const Icon = t.icon;
        return (
          <motion.button
            key={t.key}
            type="button"
            className="home-tool"
            style={{ '--tone': t.tone }}
            onClick={() => navigate(t.to)}
            initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3, delay: 0.05 * i, ease }}
          >
            <span className="home-tool__icon" aria-hidden="true"><Icon size={20} /></span>
            <span className="home-tool__body">
              <span className="home-tool__top">
                <span className="home-tool__title">{t.title}</span>
                <span className={`ui-badge ${t.ready ? 'ui-badge--green' : 'ui-badge--gold'}`}>{t.ready ? 'Ready' : 'Preview'}</span>
              </span>
              <span className="home-tool__text">{t.text}</span>
            </span>
            <span className="home-tool__go" aria-hidden="true"><ArrowRight size={16} /></span>
          </motion.button>
        );
      })}
    </div>
  );
}

