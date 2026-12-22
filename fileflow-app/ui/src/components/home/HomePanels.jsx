import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { useNavigate } from 'react-router-dom';
import {
  ArrowRight, Box, CheckCircle2, Edit2, ExternalLink, Eye, FileDown, FileText, FolderOpen, History, Info, LayoutDashboard,
  Layers, Lock, Newspaper, Plus, ScanText, Search, Settings, Sparkles, Tags, User, X,
} from 'lucide-react';
import PillTabs from '../common/PillTabs';
import Skeleton from '../common/Skeleton';
import HistorySearchCard from '../history/HistorySearchCard';
import { fileName, parentFolder } from '../../services/history.service';
import { relative } from '../dashboard/dashFormat';
import { readHomeShortcuts } from '../../utils/homeShortcuts';
import { useHomeHistory, useSoftRefresh } from '../../hooks/queries';
import { historyChanged } from '../../lib/queryClient';
import { useActor } from '../../hooks/queries';

const ease = [0.22, 1, 0.36, 1];
const ext = path => (fileName(path).split('.').pop() || '').toLowerCase().slice(0, 5);
const OPS = { opened: ['Opened', ExternalLink], previewed: ['Previewed', Eye], exported: ['Exported', FileDown], found: ['Found', Search] };

/* Stand-ins for the very first load, only to draw the skeleton (history is never kept on disk). */
const now = Math.floor(Date.now() / 1000);
const SAMPLE_SEARCHES = [
  { id: 'a', keywords: ['quarterly report'], paths: ['Reports'], options: { search_type: 'standard' }, lastRun: now, runs: 1, last: { matched: 12 } },
  { id: 'b', keywords: ['contract terms'], paths: ['Legal'], options: { search_type: 'semantic' }, lastRun: now, runs: 1, last: { matched: 8 } },
  { id: 'c', keywords: ['recieve'], paths: ['Documents'], options: { search_type: 'fuzzy' }, lastRun: now, runs: 1, last: { matched: 3 } },
];

/* ── Jump back in: latest searches (Search again / Edit) and files ───────────── */
export function JumpBackIn() {
  const navigate = useNavigate();
  const actor = useActor();
  const reduced = useReducedMotion();
  const [tab, setTab] = useState('searches');
  const [open, setOpen] = useState(null);
  const history = useHomeHistory(6);
  const bodyRef = useRef(null);
  useSoftRefresh(bodyRef, history.data);
  const data = history.data;
  const searches = data?.searches || [];
  const files = data?.files || [];
  const runSearch = (item, run) => navigate('/functions/search', { state: { historyId: item.id, run } });
  const reload = () => historyChanged(actor);

  const tabs = [
    { key: 'searches', label: 'Searches', icon: Search, badge: searches.length || null },
    { key: 'files', label: 'Files', icon: FileText, badge: files.length || null },
  ];

  let body;
  if (history.isPending) {
    body = <Skeleton as="ul" className="hsearch-list hsearch-list--compact hm-jump__list" label="Loading your recent searches">
      {SAMPLE_SEARCHES.map(item => <HistorySearchCard key={item.id} item={{ ...item, pathStates: {} }} compact expanded={false} onToggle={() => {}} onEdit={() => {}} onRun={() => {}}/>)}
    </Skeleton>;
  } else if (data?.error) {
    body = <div className="hm-empty"><History size={22} aria-hidden="true"/><p>{data.error}</p></div>;
  } else if (tab === 'searches') {
    body = searches.length ? <ul className="hsearch-list hsearch-list--compact hm-jump__list">
      {searches.map(item => <HistorySearchCard key={item.id} item={item} compact expanded={open === item.id} onOpened={reload}
        onToggle={() => setOpen(open === item.id ? null : item.id)} onEdit={() => runSearch(item, false)} onRun={() => runSearch(item, true)}/>)}
    </ul> : <div className="hm-empty">
      <span className="hm-empty__art" aria-hidden="true"><Search size={22}/></span>
      <div><h3>Your searches will wait for you here</h3><p>Run a search and it shows up here, ready to run again in one click. It stays on this PC, only for you.</p></div>
      <button type="button" className="ui-button ui-button--gold ui-button--sm" onClick={() => document.querySelector('.hm-search__input')?.focus()}><Search size={14}/>Start a search</button>
    </div>;
  } else {
    body = files.length ? <ul className="hm-files">
      {files.map((item, i) => {
        const [text, Icon] = OPS[item.action] || OPS.found;
        const gone = item.exists === false;
        return <motion.li key={item.id} className={`hm-file${gone ? ' is-missing' : ''}`} initial={reduced ? false : { opacity: 0, transform: 'translateY(8px)' }}
          animate={{ opacity: 1, transform: 'translateY(0px)' }} transition={{ duration: .4, delay: .04 * i, ease }}
          onClick={async () => { if (!gone) { await window.pywebview?.api?.open_file(item.path); reload(); } }}>
          <span className={`saved-file__tag saved-file__tag--${ext(item.path)}`}>{ext(item.path) || 'file'}</span>
          <span className="hm-file__main"><strong title={item.path}>{fileName(item.path)}</strong>
            <small>{gone ? 'No longer on this PC' : parentFolder(item.path)}</small></span>
          <span className="hm-file__op"><Icon size={13} aria-hidden="true"/>{text} {relative(item.last * 1000)}</span>
          <span className="hm-file__actions">
            <button type="button" className="saved-file__icon" disabled={gone} title="Show in folder" aria-label={`Show ${fileName(item.path)} in folder`}
              onClick={event => { event.stopPropagation(); window.pywebview?.api?.show_in_explorer(item.path); }}><FolderOpen size={15}/></button>
            <button type="button" className="saved-file__icon" disabled={gone} title="Open file" aria-label={`Open ${fileName(item.path)}`}
              onClick={async event => { event.stopPropagation(); await window.pywebview?.api?.open_file(item.path); reload(); }}><ExternalLink size={15}/></button>
          </span>
        </motion.li>;
      })}
    </ul> : <div className="hm-empty">
      <span className="hm-empty__art" aria-hidden="true"><FileText size={22}/></span>
      <div><h3>No files yet</h3><p>Files you open, preview or export from your results show up here.</p></div>
    </div>;
  }

  return <section className="ui-panel hm-jump" aria-labelledby="hm-jump-title">
    <header className="hm-panel-head">
      <h2 id="hm-jump-title"><History size={17} aria-hidden="true"/>Jump back in</h2>
      <PillTabs id="hm-jump" label="Recent items" items={tabs} value={tab} onChange={key => { setTab(key); setOpen(null); }}/>
      <span className="hm-private" title="Stored encrypted on this PC for your account only"><Lock size={13} aria-hidden="true"/>Only on this PC</span>
    </header>
    <div className="hm-jump__body" ref={bodyRef}>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div key={tab + (history.isPending ? '-wait' : '')} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: .2 }}>
          {body}
        </motion.div>
      </AnimatePresence>
    </div>
    <footer className="hm-panel-foot">
      <button type="button" className="ui-link" onClick={() => navigate('/dashboard', { state: { focus: 'history' } })}>See all your history<ArrowRight size={14} aria-hidden="true"/></button>
    </footer>
  </section>;
}

/* ── Latest from FileFlow ──────────────────────────────────────────────── */
const BLOG = 'https://file-flow2-0-roan.vercel.app/blog';
export const SAMPLE_POST = {
  title: 'What is new in FileFlow this month',
  excerpt: 'Faster searches, new file types and a cleaner look across the app. Here is everything that changed.',
  createdAt: '2026-01-01T00:00:00Z', thumbnailUrl: null,
};

// The post's picture fills the whole card, dimmed, with the text over it. Without a picture
// (or while loading) a coloured gradient stands in.
function NewsCover({ post, skeleton = false }) {
  const [broken, setBroken] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const src = !skeleton && post?.thumbnailUrl && !broken ? post.thumbnailUrl : null;
  return <span className="hm-news__cover" aria-hidden="true" data-skel-keep="">
    <span className="hm-news__fallback"><Newspaper size={56}/></span>
    {src && <img src={src} alt="" className={loaded ? 'is-loaded' : ''} onLoad={() => setLoaded(true)} onError={() => setBroken(true)}/>}
    <span className="hm-news__dim"/>
  </span>;
}

function NewsText({ post, empty = false }) {
  if (empty) return <span className="hm-news__body">
    <b className="hm-news__title">No news right now</b>
    <span className="hm-news__excerpt">New features and tips from the FileFlow team will show up here.</span>
  </span>;
  const date = new Date(post.createdAt);
  const fresh = Date.now() - date.getTime() < 14 * 86400000;
  return <span className="hm-news__body">
    <span className="hm-news__meta">
      <span className="hm-news__tag"><Sparkles size={12} aria-hidden="true"/>{fresh ? 'New' : 'From the blog'}</span>
      <time>{date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}</time>
    </span>
    <b className="hm-news__title">{post.title}</b>
    <span className="hm-news__excerpt">{post.excerpt}</span>
    <span className="hm-news__link">Read the article<ExternalLink size={13} aria-hidden="true"/></span>
  </span>;
}

export function NewsCard({ post, loading, shape }) {
  const head = <header className="hm-panel-head hm-panel-head--plain hm-news__head">
    <h2><Sparkles size={17} aria-hidden="true"/>Latest from FileFlow</h2>
    <a className="ui-link" href={BLOG} target="_blank" rel="noreferrer">All posts<ArrowRight size={14} aria-hidden="true"/></a>
  </header>;
  if (loading) return <Skeleton as="section" className="ui-panel hm-newsbox" label="Loading latest news">
    <NewsCover skeleton/>
    {head}
    <NewsText post={shape || SAMPLE_POST} empty={shape === null}/>
  </Skeleton>;
  return <section className={`ui-panel hm-newsbox${post ? ' is-link' : ''}`} aria-label="Latest from FileFlow">
    <NewsCover post={post}/>
    {post && <a className="hm-news__hit" href={BLOG} target="_blank" rel="noreferrer" aria-label={`Read: ${post.title}`}/>}
    {head}
    <NewsText post={post} empty={!post}/>
  </section>;
}

/* ── Quick access ──────────────────────────────────────────────────────── */
export const SHORTCUTS = [
  { id: 'search', label: 'New search', sub: 'Search inside your files', path: '/functions/search', tone: '#9d7cf0', icon: Search },
  { id: 'history', label: 'Your history', sub: 'Searches and files', path: '/dashboard', state: { focus: 'history' }, tone: '#38bdf8', icon: History },
  { id: 'dashboard', label: 'Dashboard', sub: 'Your statistics', path: '/dashboard', tone: '#f7c51e', icon: LayoutDashboard },
  { id: 'settings', label: 'Settings', sub: 'Folders, colours, semantic', path: '/settings', tone: '#34d399', icon: Settings },
  { id: 'profile', label: 'Profile', sub: 'Name, photo and links', path: '/profile', tone: '#f472b6', icon: User },
  { id: 'functions', label: 'All functions', sub: 'Every FileFlow tool', path: '/functions', tone: '#818cf8', icon: Box },
  { id: 'ocr', label: 'OCR', sub: 'Text from scans (preview)', path: '/functions/ocr', tone: '#60a5fa', icon: ScanText },
  { id: 'bulk', label: 'Bulk edit', sub: 'Many files at once (preview)', path: '/functions/bulk-edit', tone: '#fb923c', icon: Layers },
  { id: 'metadata', label: 'Metadata', sub: 'File details (preview)', path: '/functions/metadata', tone: '#2dd4bf', icon: Tags },
];
const MAX_SHORTCUTS = 6;

export function QuickAccess() {
  const navigate = useNavigate();
  const reduced = useReducedMotion();
  const [editing, setEditing] = useState(false);
  const [ids, setIds] = useState(() => readHomeShortcuts(localStorage.getItem('fileflow_quick_actions')));
  useEffect(() => { localStorage.setItem('fileflow_quick_actions', JSON.stringify(ids)); }, [ids]);
  const go = item => navigate(item.path, item.state ? { state: item.state } : undefined);
  const available = SHORTCUTS.filter(s => !ids.includes(s.id));
  const full = ids.length >= MAX_SHORTCUTS;
  const pop = reduced ? { duration: 0 } : { duration: .28, ease };

  return <section className="hm-quick" aria-labelledby="hm-quick-title">
    <header className="hm-section-head">
      <h2 id="hm-quick-title"><Sparkles size={17} aria-hidden="true"/>Quick access</h2>
      <button type="button" onClick={() => setEditing(v => !v)} aria-pressed={editing}
        className={`ui-button ui-button--sm ${editing ? 'ui-button--gold' : 'ui-button--ghost'}`}>
        {editing ? <><CheckCircle2 size={14}/>Done</> : <><Edit2 size={13}/>Edit</>}
      </button>
    </header>
    <div className={`hm-quick__grid${editing ? ' is-editing' : ''}`}>
      <AnimatePresence initial={false}>
        {ids.map(id => {
          const item = SHORTCUTS.find(s => s.id === id);
          if (!item) return null;
          const Icon = item.icon;
          return <motion.div key={id} layout={!reduced} className="hm-tile" style={{ '--tone': item.tone }}
            initial={{ opacity: 0, transform: 'scale(0.96)' }} animate={{ opacity: 1, transform: 'scale(1)' }} exit={{ opacity: 0, transform: 'scale(0.96)' }} transition={pop}>
            <button type="button" className="hm-tile__btn" onClick={() => !editing && go(item)} tabIndex={editing ? -1 : 0} aria-disabled={editing || undefined}>
              <span className="hm-tile__icon" aria-hidden="true"><Icon size={19}/></span>
              <span className="hm-tile__text"><b>{item.label}</b><small>{item.sub}</small></span>
              <ArrowRight size={16} className="hm-tile__arrow" aria-hidden="true"/>
            </button>
            {editing && <button type="button" className="hm-tile__remove" onClick={() => setIds(prev => prev.filter(x => x !== id))} aria-label={`Remove ${item.label}`}><X size={13}/></button>}
          </motion.div>;
        })}
        {!editing && !full && <motion.button key="add" layout={!reduced} type="button" className="hm-tile hm-tile--add" onClick={() => setEditing(true)}
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={pop}>
          <span className="hm-tile__icon" aria-hidden="true"><Plus size={19}/></span>
          <span className="hm-tile__text"><b>Add a shortcut</b><small>Pin up to {MAX_SHORTCUTS} pages</small></span>
        </motion.button>}
      </AnimatePresence>
    </div>
    <AnimatePresence initial={false}>
      {editing && <motion.div className="hm-quick__edit" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={pop}>
        <div className="hm-quick__edit-inner">
          <p>{full ? <><Info size={13} aria-hidden="true"/>You have {MAX_SHORTCUTS} shortcuts. Remove one to add another.</> : 'Add a shortcut'}</p>
          <div className="hm-quick__choices">
            {available.map(item => {
              const Icon = item.icon;
              return <button key={item.id} type="button" disabled={full} style={{ '--tone': item.tone }} onClick={() => setIds(prev => [...prev, item.id])}>
                <Icon size={14} aria-hidden="true"/>{item.label}<Plus size={13} className="hm-quick__plus" aria-hidden="true"/>
              </button>;
            })}
            {!available.length && <span className="hm-quick__none">Every shortcut is already pinned.</span>}
          </div>
        </div>
      </motion.div>}
    </AnimatePresence>
  </section>;
}
