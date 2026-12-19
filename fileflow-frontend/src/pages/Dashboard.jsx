import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ActivityChart, AchievementBadge, CommunityPanel, EmptyStart, FormatBars, Icon, ModesPanel, Panel, PillSwitch, RecentActivity, Ring, Tile, TypeBars,
} from '../components/dashboard/LiveBits';
import { useLiveStats, useNow } from '../hooks/useLiveStats';
import {
  compact, count, digest, duration, editDigest, evaluateAchievements, fillDays, percent, relative, shortDate, streaks, weekChange,
} from '../utils/statsFormat';

const AREAS = [{ key: 'search', label: 'Search', icon: 'Search' }, { key: 'pdf', label: 'PDF editing', icon: 'FilePen' }];
const readArea = () => { try { return localStorage.getItem('fileflow_web_dashboard_area') === 'pdf' ? 'pdf' : 'search'; } catch { return 'search'; } };

const greeting = () => {
  const hour = new Date().getHours();
  return hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
};

function Trend({ change }) {
  if (change == null) return <b className="wd-up">New this week</b>;
  if (change === 0) return <b>Same as last week</b>;
  return <b className={change > 0 ? 'wd-up' : 'wd-down'}>{change > 0 ? '↑' : '↓'} {Math.abs(change)}% vs last week</b>;
}

export default function Dashboard() {
  useNow();
  const live = useLiveStats();
  const { user, stats, activity, loading, ready, statsError, activityError, loadedAt, refresh } = live;
  const [area, setArea] = useState(readArea);
  const changeArea = next => { setArea(next); try { localStorage.setItem('fileflow_web_dashboard_area', next); } catch { /* storage off */ } };

  const d = useMemo(() => digest(stats), [stats]);
  const e = useMemo(() => editDigest(stats?.editing), [stats]);
  const days = useMemo(() => fillDays(activity), [activity]);
  const streak = useMemo(() => streaks(days), [days]);
  const week = useMemo(() => weekChange(days, area === 'pdf' ? 'edits' : 'searches'), [days, area]);
  const ach = useMemo(() => evaluateAchievements(stats, activity), [stats, activity]);
  const firstName = user?.name ? user.name.split(' ')[0] : '';
  const pending = !ready && loading;
  const activityMissing = activityError === 'not-available';
  const nothingYet = ready && !d.searches && !e.edits;
  const statsFailed = statsError && !stats;

  // Closest locked badges first, so the strip shows what's next.
  const strip = useMemo(() => {
    const earned = ach.list.filter(a => a.earned);
    const next = ach.list.filter(a => !a.earned).sort((a, b) => b.progress - a.progress);
    return [...earned.slice(-8), ...next].slice(0, 12);
  }, [ach]);

  return (
    <div className="wd-page">
      <header className="wd-heading">
        <div>
          <h1>{greeting()}{firstName ? `, ${firstName}` : ''}</h1>
          <p className="wd-lead">
            {new Date().toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })}
            {streak.current > 1 && <span className="wd-chip wd-chip--gold"><Icon name="Flame" size={14} />{streak.current}-day streak</span>}
            {loadedAt && <span className="wd-quiet"> · Updated {relative(loadedAt)}</span>}
          </p>
        </div>
        <div className="wd-heading__actions">
          <PillSwitch id="wd-area" label="Show" items={AREAS} value={area} onChange={changeArea} />
          <button type="button" className="btn-ghost" onClick={refresh} disabled={loading} aria-label="Refresh">
            <Icon name="RefreshCw" size={16} className={loading ? 'animate-spin' : ''} /><span className="wd-hide-narrow">Refresh</span>
          </button>
        </div>
      </header>

      {statsFailed && (
        <div className="wd-alert" role="alert"><Icon name="CloudOff" size={18} /><span>{statsError === 'not-available' ? 'Statistics are not available on the server yet.' : statsError}</span>
          <button type="button" className="wd-link" onClick={refresh}>Try again</button></div>
      )}

      {nothingYet && <EmptyStart />}

      {area === 'search' ? (
        <>
          <section className="wd-hero" aria-label="Summary">
            <div className="wd-hero__text">
              <span className="wd-eyebrow">{firstName ? `${firstName}, here's your search story` : 'Your search story'}{d.trackingSince && ` · since ${shortDate(d.trackingSince)}`}</span>
              <p className="wd-hero__headline"><strong className={pending ? 'wd-shimmer' : ''}>{count(d.searches)}</strong> {d.searches === 1 ? 'search' : 'searches'}</p>
              <p className="wd-hero__sentence">
                You looked through <b>{count(d.filesProcessed)}</b> files and found results in <b>{count(d.filesMatched)}</b> of them,
                {' '}<b>{count(d.passages)}</b> matching passages in all.
              </p>
              <div className="wd-hero__facts">
                <span><Icon name="Clock3" size={15} />Last search <b>{d.lastSearchAt ? relative(d.lastSearchAt) : '—'}</b></span>
                {!activityMissing && <span><Icon name="TrendingUp" size={15} />This week <b>{count(week.last)}</b> · <Trend change={week.change} /></span>}
                <span><Icon name="Timer" size={15} />Time spent searching <b>{d.timed ? duration(d.totalMs) : '—'}</b></span>
              </div>
            </div>
            <div className="wd-hero__rings">
              <Ring tone="green" value={d.successRate} label="Searches succeeded" sub={`${count(d.statuses.success)} of ${count(d.finished)}`} />
              <Ring tone="violet" value={d.matchRate} label="Files with results" sub={`${compact(d.filesMatched)} of ${compact(d.filesProcessed)}`} />
            </div>
          </section>

          <div className="wd-tiles">
            <Tile icon="Gauge" tone="gold" title="Typical search" value={duration(d.averageMs)} note={d.timed ? `Across ${count(d.timed)} timed searches` : 'No timed searches yet'} loading={pending} />
            <Tile icon="Files" tone="blue" title="Files searched" value={compact(d.filesProcessed)} note={d.filesPerSearch ? `About ${compact(Math.round(d.filesPerSearch))} per search` : 'Across all your searches'} loading={pending} />
            <Tile icon="FileSearch" tone="teal" title="Files with results" value={compact(d.filesMatched)} note={d.matchRate == null ? 'Shows after your first search' : `${percent(d.filesMatched, d.filesProcessed)} of files read`} loading={pending} />
            <Tile icon="FileWarning" tone="red" title="Couldn't be read" value={count(d.filesFailed)} note={d.filesFailed ? 'Locked, damaged or protected files' : 'Every file opened fine'} loading={pending} />
          </div>
        </>
      ) : (
        <>
          <section className="wd-hero wd-hero--pdf" aria-label="Summary">
            <div className="wd-hero__text">
              <span className="wd-eyebrow">{firstName ? `${firstName}, here's your PDF editing` : 'Your PDF editing'}{e.trackingSince && ` · since ${shortDate(e.trackingSince)}`}</span>
              <p className="wd-hero__headline"><strong className={pending ? 'wd-shimmer' : ''}>{count(e.filesChanged)}</strong> {e.filesChanged === 1 ? 'PDF changed' : 'PDFs changed'}</p>
              <p className="wd-hero__sentence">
                <b>{count(e.saves)}</b> PDF Editor {e.saves === 1 ? 'save' : 'saves'} and <b>{count(e.runs)}</b> Bulk Edit {e.runs === 1 ? 'run' : 'runs'},
                {' '}changing <b>{count(e.pagesChanged)}</b> pages and replacing <b>{count(e.matches)}</b> matches.
              </p>
              <div className="wd-hero__facts">
                <span><Icon name="Clock3" size={15} />Last edit <b>{e.lastEditAt ? relative(e.lastEditAt) : '—'}</b></span>
                {!activityMissing && <span><Icon name="TrendingUp" size={15} />This week <b>{count(week.last)}</b> · <Trend change={week.change} /></span>}
                <span><Icon name="ScanSearch" size={15} />Checks before running <b>{count(e.checks)}</b></span>
              </div>
            </div>
          </section>
          <div className="wd-tiles">
            <Tile icon="FilePen" tone="gold" title="PDF Editor saves" value={count(e.saves)} note={e.averageSaveMs ? `Typical save ${duration(e.averageSaveMs)}` : 'Edit a PDF in the app'} loading={pending} />
            <Tile icon="Files" tone="blue" title="Bulk Edit runs" value={count(e.runs)} note={e.averageRunMs ? `Typical run ${duration(e.averageRunMs)}` : 'Change many PDFs at once'} loading={pending} />
            <Tile icon="BookOpen" tone="teal" title="Pages changed" value={compact(e.pagesChanged)} note={`${compact(e.itemsAdded)} items added, ${compact(e.itemsChanged)} changed`} loading={pending} />
            <Tile icon="FileWarning" tone="red" title="Problems" value={count(e.failures)} note={e.failures ? 'Saves or runs that failed' : 'Everything went through'} loading={pending} />
          </div>
        </>
      )}

      <div className="wd-row wd-row--2-1">
        <ActivityChart days={days} area={area} loading={pending} unavailable={activityMissing} />
        <Panel title="Achievements" icon="Award" hint={`${ach.earned} of ${ach.total} earned · rank ${ach.rank.name}`}
          action={<Link to="/dashboard/achievements" className="wd-link">View all →</Link>}>
          <div className="wd-badges-strip">{strip.map(item => <AchievementBadge key={item.id} item={item} compactView />)}</div>
          <div className="wd-progress"><span style={{ width: `${(ach.earned / ach.total) * 100}%` }} /></div>
          <p className="wd-small wd-quiet">{ach.next ? `${ach.next.at - ach.earned} more to reach ${ach.next.name}` : 'Top rank reached'}</p>
        </Panel>
      </div>

      <div className="wd-row wd-row--2">
        {area === 'search' ? (
          <>
            <ModesPanel d={d} />
            <FormatBars formats={d.formats} />
          </>
        ) : (
          <>
            <TypeBars rows={e.editTypes} title="What you edit" icon="PenLine" hint="PDF Editor changes, by kind" empty="Kinds of edits appear after your first PDF Editor save." />
            <TypeBars rows={[...e.ruleTypes, ...e.stepTypes]} title="Bulk Edit rules and steps" icon="ListChecks" hint="How often each rule or page step was used" empty="Rules and steps appear after your first Bulk Edit run." />
          </>
        )}
      </div>

      <div className="wd-row wd-row--2">
        <RecentActivity events={activity?.recent} area={area} unavailable={activityMissing} />
        <CommunityPanel community={activity?.community} unavailable={activityMissing} />
      </div>

      <div className="wd-footer"><Icon name="ShieldCheck" size={15} />
        Everything above is totals and counts. Your search words, file names, folders and file contents stay on your PC; your detailed history is only in the desktop app.
      </div>
    </div>
  );
}
