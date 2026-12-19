import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import PillTabs from '../PillTabs';
import { motion, useReducedMotion } from 'framer-motion';
import {
  Activity, Archive, Award, BookOpen, Brain, BrainCircuit, CalendarCheck, ChartColumn, Circle, CircleCheck, Clock3, CloudOff, Copy, Crown, Download, FilePen, FileSearch, FileText, FileType, FileWarning, Files, Flame, FolderOpen, Gauge, Gem, Hash, Layers, Lightbulb, ListChecks, Lock, MessageSquare, MessageSquarePlus, MessagesSquare, PenLine, RefreshCw, Repeat, Replace, Rocket, ScanSearch, Search, Shapes, Sheet, ShieldCheck, Sparkles, Target, ThumbsUp, Timer, TrendingUp, Vote, Wand2, Zap,
} from 'lucide-react';

// Only the icons the live pages use, so the bundle stays small.
const Icons = { Activity, Archive, Award, BookOpen, Brain, BrainCircuit, CalendarCheck, ChartColumn, Circle, CircleCheck, Clock3, CloudOff, Copy, Crown, Download, FilePen, FileSearch, FileText, FileType, FileWarning, Files, Flame, FolderOpen, Gauge, Gem, Hash, Layers, Lightbulb, ListChecks, Lock, MessageSquare, MessageSquarePlus, MessagesSquare, PenLine, RefreshCw, Repeat, Replace, Rocket, ScanSearch, Search, Shapes, Sheet, ShieldCheck, Sparkles, Target, ThumbsUp, Timer, TrendingUp, Vote, Wand2, Zap };
import {
  MODE_TEXT, RARITY, EDIT_TYPE_NAMES, compact, count, duration, formatColor, formatName, percent, relative,
} from '../../utils/statsFormat';

export function Icon({ name, size = 18, ...rest }) {
  const Component = Icons[name] || Icons.Circle;
  return <Component size={size} aria-hidden="true" {...rest} />;
}

export function Panel({ title, icon, hint, action, children, className = '' }) {
  return (
    <section className={`wd-panel ${className}`}>
      <header className="wd-panel__header">
        <div>
          <h2><Icon name={icon} />{title}</h2>
          {hint && <p>{hint}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

export function Tile({ icon, tone = 'violet', title, value, note, loading }) {
  return (
    <div className={`wd-tile wd-tile--${tone}`}>
      <span className="wd-tile__icon"><Icon name={icon} /></span>
      <div>
        <span className="wd-tile__title">{title}</span>
        <strong className={`wd-tile__value${loading ? ' wd-shimmer' : ''}`}>{loading ? '0000' : value}</strong>
        {note && <small className="wd-tile__note">{note}</small>}
      </div>
    </div>
  );
}

export function Ring({ value, label, sub, tone }) {
  const radius = 34, circumference = 2 * Math.PI * radius;
  const filled = value == null ? 0 : Math.max(0, Math.min(100, value));
  return (
    <div className={`wd-ring wd-ring--${tone}`}>
      <div className="wd-ring__chart">
        <svg viewBox="0 0 84 84" aria-hidden="true">
          <circle cx="42" cy="42" r={radius} className="wd-ring__track" />
          {filled > 0 && <circle cx="42" cy="42" r={radius} className="wd-ring__value" strokeDasharray={`${(circumference * filled) / 100} ${circumference}`} />}
        </svg>
        <strong>{value == null ? '—' : `${filled > 0 && filled < 1 ? '<1' : Math.round(filled)}%`}</strong>
      </div>
      <div className="wd-ring__label"><span>{label}</span><small>{sub}</small></div>
    </div>
  );
}

export function PillSwitch({ items, value, onChange, id, label }) {
  return <PillTabs id={id} label={label} value={value} onChange={onChange}
    items={items.map(item => ({ ...item, icon: item.icon ? <Icon name={item.icon} size={15} /> : null }))} />;
}

const RANGES = [{ key: 14, label: '14 days' }, { key: 30, label: '30 days' }, { key: 90, label: '90 days' }];
const fmtDay = date => date.toLocaleDateString(undefined, { day: 'numeric', month: 'short' });

// Stacked daily bars: searches (violet) and PDF edits (gold). Built from the 90-day numbers-only records.
export function ActivityChart({ days, area, loading, unavailable }) {
  const [range, setRange] = useState(14);
  const [hover, setHover] = useState(null);
  const shown = days.slice(-range);
  const value = d => (area === 'pdf' ? d.edits : area === 'search' ? d.searches : d.searches + d.edits);
  const max = Math.max(1, ...shown.map(value));
  const total = shown.reduce((sum, d) => sum + value(d), 0);
  const step = range === 14 ? 1 : range === 30 ? 3 : 10;
  const active = hover != null ? shown[hover] : null;
  const noun = area === 'pdf' ? 'edits' : area === 'search' ? 'searches' : 'actions';
  return (
    <Panel
      title="Activity" icon="ChartColumn" className="wd-activity"
      hint={unavailable ? 'Daily activity will appear once the server update is live.' : `${count(total)} ${noun} in the last ${range} days`}
      action={<PillSwitch id="wd-range" label="Range" items={RANGES} value={range} onChange={setRange} />}
    >
      <div className="wd-chart" onMouseLeave={() => setHover(null)}>
        <div className="wd-chart__tip" aria-live="polite">
          {active ? (
            <><b>{active.date.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })}</b>
              {area !== 'pdf' && <span><i className="wd-key wd-key--search" />{count(active.searches)} searches</span>}
              {area !== 'search' && <span><i className="wd-key wd-key--pdf" />{count(active.edits)} PDF edits</span>}</>
          ) : <span className="wd-quiet">Hover a day to see its numbers</span>}
        </div>
        <div className={`wd-chart__bars${loading ? ' is-loading' : ''}`} style={{ '--n': shown.length }}>
          {shown.map((d, i) => {
            const s = area === 'pdf' ? 0 : d.searches, e = area === 'search' ? 0 : d.edits;
            return (
              <div key={d.day} className={`wd-chart__col${i === shown.length - 1 ? ' is-today' : ''}${hover === i ? ' is-hover' : ''}`} onMouseEnter={() => setHover(i)}>
                <div className="wd-chart__stack" style={{ height: `${((s + e) / max) * 100}%` }}>
                  {e > 0 && <span className="wd-chart__part wd-chart__part--pdf" style={{ flexGrow: e }} />}
                  {s > 0 && <span className="wd-chart__part wd-chart__part--search" style={{ flexGrow: s }} />}
                </div>
              </div>
            );
          })}
        </div>
        <div className="wd-chart__labels" style={{ '--n': shown.length }}>
          {shown.map((d, i) => <span key={d.day}>{(shown.length - 1 - i) % step === 0 ? (i === shown.length - 1 ? 'Today' : fmtDay(d.date)) : ''}</span>)}
        </div>
      </div>
    </Panel>
  );
}

export function ModesPanel({ d }) {
  const max = Math.max(1, ...d.modeRows.map(row => row.searches));
  return (
    <Panel title="How you search" icon="Zap" hint="Which search type you reach for, and how each performs">
      <div className="wd-modes">
        {d.modeRows.map(row => (
          <div key={row.mode} className={`wd-mode wd-mode--${row.mode}${row.searches ? '' : ' is-unused'}`}>
            <div className="wd-mode__head">
              <span className="wd-mode__name"><i className="wd-dot" />{MODE_TEXT[row.mode].name}</span>
              <span className="wd-mode__hint">{MODE_TEXT[row.mode].hint}</span>
              <span className="wd-mode__count"><strong>{count(row.searches)}</strong><small>{percent(row.searches, d.searches)}</small></span>
            </div>
            <div className="wd-bar"><span style={{ width: `${(row.searches / max) * 100}%` }} /></div>
            {row.searches > 0 ? (
              <dl className="wd-mode__facts">
                <div><dt>Average time</dt><dd>{duration(row.averageMs)}</dd></div>
                <div><dt>Files per search</dt><dd>{row.filesPerSearch == null ? '—' : compact(Math.round(row.filesPerSearch))}</dd></div>
                <div><dt>Files with results</dt><dd>{row.matchRate == null ? '—' : `${Math.round(row.matchRate)}%`}</dd></div>
              </dl>
            ) : <p className="wd-quiet wd-small">Not used yet.</p>}
          </div>
        ))}
      </div>
    </Panel>
  );
}

export function FormatBars({ formats, limit = 7, title = 'File types you search', hint = 'Files read per type, counted once per search' }) {
  const [all, setAll] = useState(false);
  const shown = all ? formats : formats.slice(0, limit);
  const max = Math.max(1, ...formats.map(item => item.processed));
  const total = formats.reduce((sum, item) => sum + item.processed, 0);
  return (
    <Panel title={title} icon="Layers" hint={hint}
      action={formats.length > limit ? <button type="button" className="wd-link" onClick={() => setAll(v => !v)}>{all ? `Show top ${limit}` : `Show all ${formats.length}`}</button> : null}>
      {formats.length ? (
        <div className="wd-formats">
          {shown.map(item => (
            <div key={item.format} className="wd-formats__row">
              <span className="wd-formats__type"><code style={{ '--c': formatColor(item.format) }}>{item.format === 'other' ? '•••' : item.format}</code>{formatName(item.format)}</span>
              <span className="wd-hbar"><span style={{ width: `${Math.max(1.5, (item.processed / max) * 100)}%`, background: formatColor(item.format) }} /></span>
              <b className="wd-num">{compact(item.processed)}</b>
              <small className="wd-num wd-quiet">{percent(item.processed, total)}</small>
            </div>
          ))}
        </div>
      ) : <p className="wd-empty-inline">File types appear here after your first search in the app.</p>}
    </Panel>
  );
}

export function TypeBars({ rows, title, icon, hint, empty }) {
  const max = Math.max(1, ...rows.map(([, n]) => n));
  return (
    <Panel title={title} icon={icon} hint={hint}>
      {rows.length ? (
        <div className="wd-formats">
          {rows.slice(0, 8).map(([key, n]) => (
            <div key={key} className="wd-formats__row wd-formats__row--plain">
              <span className="wd-formats__type">{EDIT_TYPE_NAMES[key] || key}</span>
              <span className="wd-hbar wd-hbar--gold"><span style={{ width: `${Math.max(1.5, (n / max) * 100)}%` }} /></span>
              <b className="wd-num">{count(n)}</b>
            </div>
          ))}
        </div>
      ) : <p className="wd-empty-inline">{empty}</p>}
    </Panel>
  );
}

const STATUS_TEXT = { success: 'Done', partial_failure: 'Some files unreadable', failed: 'Failed', cancelled: 'Cancelled', interrupted: 'Interrupted' };
function describe(event) {
  if (event.kind === 'search') {
    const mode = MODE_TEXT[event.mode]?.name || 'Search';
    return {
      icon: 'Search', tone: event.mode || 'standard',
      title: `${mode} search${event.scope === 'name' ? ' (file names)' : ''}`,
      facts: [`${compact(event.filesProcessed)} files`, `${compact(event.filesMatched)} with results`, duration(event.durationMs)],
    };
  }
  if (event.kind === 'pdf_edit') return { icon: 'FilePen', tone: 'pdf', title: 'PDF Editor save', facts: [`${compact(event.pagesChanged)} pages changed`, `${compact(event.itemsAdded + event.itemsChanged)} items`, duration(event.durationMs)] };
  const check = event.bulkRun === 'scan';
  return { icon: check ? 'ScanSearch' : 'Files', tone: 'pdf', title: check ? 'Bulk Edit check' : 'Bulk Edit run',
    facts: [`${compact(event.filesProcessed)} PDFs`, check ? `${compact(event.matches)} matches found` : `${compact(event.filesChanged)} changed`, duration(event.durationMs)] };
}

export function RecentActivity({ events, area, unavailable }) {
  const list = (events || []).filter(e => (area === 'pdf' ? e.kind !== 'search' : area === 'search' ? e.kind === 'search' : true)).slice(0, 7);
  return (
    <Panel title="Recent activity" icon="Activity" hint="Numbers only. Your search words and file names stay on your PC.">
      {list.length ? (
        <ul className="wd-recent">
          {list.map((event, i) => {
            const info = describe(event);
            return (
              <li key={`${event.at}-${i}`} className={`wd-recent__item wd-tone--${info.tone}`}>
                <span className="wd-recent__icon"><Icon name={info.icon} size={16} /></span>
                <div className="wd-recent__body">
                  <span className="wd-recent__title">{info.title}{event.status !== 'success' && <em className={`wd-status wd-status--${event.status}`}>{STATUS_TEXT[event.status]}</em>}</span>
                  <span className="wd-recent__facts">{info.facts.join(' · ')}</span>
                </div>
                <time className="wd-recent__time" dateTime={event.at}>{relative(event.at)}</time>
              </li>
            );
          })}
        </ul>
      ) : <p className="wd-empty-inline">{unavailable ? 'Recent activity will appear once the server update is live.' : 'Nothing in the last 90 days yet.'}</p>}
    </Panel>
  );
}

export function CommunityPanel({ community, unavailable }) {
  const c = community || {};
  return (
    <Panel title="Community" icon="MessageSquare" hint="Your posts, replies and roadmap votes"
      action={<Link className="wd-link" to="/community">Open community →</Link>}>
      <div className="wd-minis">
        <div><strong>{count(c.topics)}</strong><span>Threads</span></div>
        <div><strong>{count(c.replies)}</strong><span>Replies</span></div>
        <div><strong>{count(c.upvotesReceived)}</strong><span>Upvotes received</span></div>
        <div><strong>{count(c.roadmapVotes)}</strong><span>Roadmap votes</span></div>
      </div>
      {c.latestTopics?.length ? (
        <ul className="wd-topics">
          {c.latestTopics.map(topic => (
            <li key={topic._id}>
              <Link to={`/community/${topic._id}`}>{topic.title}</Link>
              <small>{count(topic.upvotes)} upvotes · {count(topic.replies)} replies · {relative(topic.createdAt)}</small>
            </li>
          ))}
        </ul>
      ) : <p className="wd-empty-inline">{unavailable ? 'Community numbers will appear once the server update is live.' : <>No threads yet. <Link className="wd-link" to="/community">Start one</Link></>}</p>}
    </Panel>
  );
}

export function AchievementBadge({ item, compactView = false }) {
  return (
    <div className={`wd-badge wd-badge--${item.rarity}${item.earned ? '' : ' is-locked'}${compactView ? ' wd-badge--compact' : ''}`}
      title={`${item.title}: ${item.desc}${item.earned ? ' (earned)' : ` (${compact(item.current)} / ${compact(item.goal)})`}`}>
      <span className="wd-badge__icon">{item.earned ? <Icon name={item.icon} size={compactView ? 18 : 22} /> : <Icon name="Lock" size={compactView ? 15 : 18} />}</span>
      {!compactView && (
        <>
          <strong className="wd-badge__title">{item.title}</strong>
          <span className="wd-badge__desc">{item.desc}</span>
          {!item.earned && <span className="wd-badge__progress"><span style={{ width: `${item.progress}%` }} /></span>}
          <span className="wd-badge__foot"><span className={`wd-rarity wd-rarity--${item.rarity}`}>{RARITY[item.rarity]}</span>{!item.earned && <small>{compact(item.current)} / {compact(item.goal)}</small>}</span>
        </>
      )}
    </div>
  );
}

export function EmptyStart({ title = 'No activity yet', text }) {
  return (
    <div className="wd-start">
      <span className="wd-start__icon"><Icon name="Rocket" size={22} /></span>
      <div>
        <strong>{title}</strong>
        <p>{text || 'Your numbers fill in here after you search or edit PDFs in the FileFlow desktop app while signed in.'}</p>
      </div>
      <Link to="/beta" className="btn-primary"><Icon name="Download" size={16} />Get the app</Link>
    </div>
  );
}
