import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { useNavigate } from 'react-router-dom';
import {
  ArrowRight, Box, CheckCircle2, ChevronDown, CornerDownLeft, ExternalLink, FileStack, Folder, FolderOpen,
  History, Home as HomeIcon, LayoutDashboard, Lightbulb, Loader2, RotateCcw, Search, Settings, ShieldCheck,
  Square, User, X,
} from 'lucide-react';
import { useSharedSearchEngine } from '../../context/SearchEngineContext';
import { describeWhere, fileName } from '../../services/history.service';
import SearchModePicker, { SEARCH_MODES } from '../common/SearchModePicker';

const ease = [0.22, 1, 0.36, 1];

export const MODES = SEARCH_MODES;

const PAGES = [
  { id: 'search', label: 'Search files', path: '/functions/search', icon: Search, desc: 'Open the full search page' },
  { id: 'dashboard', label: 'Dashboard', path: '/dashboard', icon: LayoutDashboard, desc: 'Your statistics' },
  { id: 'history', label: 'Your history', path: '/dashboard', state: { focus: 'history' }, icon: History, desc: 'Every search and file, on this PC' },
  { id: 'functions', label: 'Functions', path: '/functions', icon: Box, desc: 'Search, OCR and PDF tools' },
  { id: 'settings', label: 'Settings', path: '/settings', icon: Settings, desc: 'Folders, accent colour, semantic search' },
  { id: 'profile', label: 'Profile', path: '/profile', icon: User, desc: 'Name, photo and links' },
  { id: 'profile-password', label: 'Change password', path: '/profile#password', icon: ShieldCheck, desc: 'Profile' },
  { id: 'profile-social', label: 'Social links', path: '/profile#social', icon: ExternalLink, desc: 'Profile' },
  { id: 'home', label: 'Home', path: '/', icon: HomeIcon, desc: 'This page' },
];

const TIPS = [
  ['Separate words with a comma to look for several at once.', 'invoice, VAT'],
  ['Fuzzy search still finds a word when it is misspelled in the file.', null],
  ['Semantic search finds passages by meaning, even with none of your words in them.', null],
  ['Drop a folder or files onto the search page to search only those.', null],
  ['Every search is saved privately on this PC. Pick one below and run it again in one click.', null],
  ['Press Ctrl+K anywhere on Home to jump to this box.', null],
];

const splitWords = text => text.split(',').map(word => word.trim()).filter(Boolean);

/* The big search box: words + search type + where, Enter searches. It also works as a
   command bar: matching pages and earlier searches show under it. */
export function HomeSearch({ recent = [] }) {
  const engine = useSharedSearchEngine();
  const navigate = useNavigate();
  const inputRef = useRef(null);
  const [text, setText] = useState('');
  const [mode, setMode] = useState(() => engine?.searchType || 'standard');
  const [focused, setFocused] = useState(false);
  const [active, setActive] = useState(0);
  const [whereOpen, setWhereOpen] = useState(false);
  // With nothing typed, the list only opens from the keyboard (Ctrl+K or arrow down), not on a click.
  const [browse, setBrowse] = useState(false);
  const busy = Boolean(engine?.isSearching);

  // Where to look: what the search page has now, else the folders of the latest search.
  const lastKept = (recent[0]?.paths || []).filter(path => recent[0]?.pathStates?.[path] !== 'missing');
  const where = engine?.targetPaths?.length ? engine.targetPaths : lastKept;
  const current = MODES.find(m => m.key === mode) || MODES[0];

  useEffect(() => {
    const onKey = event => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); setBrowse(true); inputRef.current?.focus(); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  useEffect(() => {
    if (!whereOpen) return undefined;
    const close = event => { if (!event.target.closest?.('.hm-where')) setWhereOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [whereOpen]);

  const q = text.trim().toLowerCase();
  const items = useMemo(() => {
    const list = [];
    if (q) list.push({ kind: 'search', id: 'run' });
    const pages = PAGES.filter(p => !q || p.label.toLowerCase().includes(q) || p.desc.toLowerCase().includes(q) || p.id.includes(q));
    const past = recent.filter(item => !q || item.keywords.some(word => word.toLowerCase().includes(q))).slice(0, 3);
    past.forEach(item => list.push({ kind: 'recent', id: `r-${item.id}`, item }));
    pages.slice(0, q ? 4 : 5).forEach(page => list.push({ kind: 'page', id: page.id, page }));
    return list;
  }, [q, recent]);

  useEffect(() => { setActive(0); }, [q]);
  const open = focused && items.length > 0 && (Boolean(q) || browse);

  const run = async (paths = null) => {
    const words = splitWords(text);
    if (!engine || !words.length) { inputRef.current?.focus(); return; }
    let target = paths || (where.length ? where : null);
    if (!target) {
      const picked = await window.pywebview?.api?.select_folder?.();
      if (typeof picked !== 'string' || !picked) {
        engine.startQuickSearch(words, mode, null);
        navigate('/functions/search');
        return;
      }
      target = [picked];
    }
    engine.startQuickSearch(words, mode, target);
    setText('');
    navigate('/functions/search');
  };

  const choose = entry => {
    if (!entry) return;
    if (entry.kind === 'search') run();
    else if (entry.kind === 'recent') navigate('/functions/search', { state: { historyId: entry.item.id, run: true } });
    else navigate(entry.page.path, entry.page.state ? { state: entry.page.state } : undefined);
  };

  const onKeyDown = event => {
    if (event.key === 'ArrowDown' && !open) { event.preventDefault(); setBrowse(true); }
    else if (event.key === 'ArrowDown' && open) { event.preventDefault(); setActive(i => (i + 1) % items.length); }
    else if (event.key === 'ArrowUp' && open) { event.preventDefault(); setActive(i => (i - 1 + items.length) % items.length); }
    else if (event.key === 'Enter') {
      event.preventDefault();
      if (open && items[active] && !(items[active].kind === 'search')) choose(items[active]);
      else if (!busy) run();
    } else if (event.key === 'Escape') { if (open) { setBrowse(false); setText(''); } else inputRef.current?.blur(); }
  };

  const pickFolder = async () => {
    setWhereOpen(false);
    const picked = await window.pywebview?.api?.select_folder?.();
    if (typeof picked === 'string' && picked) engine?.setTargetPaths([picked]);
  };
  const pickFiles = async () => {
    setWhereOpen(false);
    const picked = await window.pywebview?.api?.select_files?.();
    if (Array.isArray(picked) && picked.length) engine?.setTargetPaths(picked);
  };

  const group = (title, kind) => {
    const rows = items.map((entry, idx) => ({ entry, idx })).filter(({ entry }) => entry.kind === kind);
    if (!rows.length) return null;
    return <div className="hm-palette__group" key={kind}>
      {title && <p className="hm-palette__title">{title}</p>}
      {rows.map(({ entry, idx }) => {
        const selected = idx === active;
        const common = { type: 'button', className: `hm-palette__item${selected ? ' is-active' : ''}`,
          onMouseEnter: () => setActive(idx), onMouseDown: event => event.preventDefault(), onClick: () => choose(entry) };
        if (entry.kind === 'search') {
          const Icon = current.icon;
          return <button key={entry.id} {...common} className={`${common.className} hm-palette__item--run hm-mode--${mode}`}>
            <span className="hm-palette__icon"><Icon size={17} aria-hidden="true"/></span>
            <span className="hm-palette__text"><b>Search for {splitWords(text).map((word, i) => <q key={i}>{word}</q>)}</b>
              <small>{current.label} search · {where.length ? `in ${describeWhere(where)}` : 'you will pick a folder first'}</small></span>
            <kbd><CornerDownLeft size={13} aria-hidden="true"/>Enter</kbd>
          </button>;
        }
        if (entry.kind === 'recent') {
          const m = MODES.find(x => x.key === (entry.item.options?.search_type || 'standard')) || MODES[0];
          const Icon = m.icon;
          return <button key={entry.id} {...common} className={`${common.className} hm-mode--${m.key}`}>
            <span className="hm-palette__icon"><Icon size={16} aria-hidden="true"/></span>
            <span className="hm-palette__text"><b>{entry.item.keywords.map((word, i) => <q key={i}>{word}</q>)}</b>
              <small>{m.label} · {describeWhere(entry.item.paths)}</small></span>
            <span className="hm-palette__go"><RotateCcw size={13} aria-hidden="true"/>Search again</span>
          </button>;
        }
        const Icon = entry.page.icon;
        return <button key={entry.id} {...common}>
          <span className="hm-palette__icon hm-palette__icon--page"><Icon size={16} aria-hidden="true"/></span>
          <span className="hm-palette__text"><b>{entry.page.label}</b><small>{entry.page.desc}</small></span>
          <ArrowRight size={15} className="hm-palette__arrow" aria-hidden="true"/>
        </button>;
      })}
    </div>;
  };

  return <div className={`hm-search sm-tone sm-mode--${mode}${focused ? ' is-focused' : ''}`}>
    <div className="hm-search__top">
      <SearchModePicker id="hm-mode" value={mode} onChange={key => { setMode(key); inputRef.current?.focus(); }}/>
      <span className="hm-search__kbd" aria-hidden="true"><kbd>Ctrl</kbd><kbd>K</kbd></span>
    </div>

    <div className="hm-search__bar">
      <Search className="hm-search__icon" size={22} aria-hidden="true"/>
      <input ref={inputRef} className="hm-search__input" value={text} onChange={event => setText(event.target.value)}
        onFocus={() => setFocused(true)} onBlur={() => { setFocused(false); setBrowse(false); }} onKeyDown={onKeyDown}
        placeholder={current.placeholder} aria-label="Search your files, or type a page name" role="combobox"
        aria-expanded={open} aria-controls="hm-palette" autoComplete="off" spellCheck={false}/>
      {text && <button type="button" className="hm-search__clear" onClick={() => { setText(''); inputRef.current?.focus(); }} aria-label="Clear"><X size={15}/></button>}
      <div className="hm-where">
        <button type="button" className={`hm-where__btn${where.length ? '' : ' is-empty'}`} onClick={() => setWhereOpen(v => !v)} aria-expanded={whereOpen}
          title={where.length ? where.join('\n') : 'Choose a folder or files to search in'}>
          {where.length > 1 && !engine?.targetPaths?.length ? <FileStack size={15} aria-hidden="true"/> : <Folder size={15} aria-hidden="true"/>}
          <span>{where.length ? describeWhere(where) : 'Choose where'}</span>
          <ChevronDown size={14} aria-hidden="true"/>
        </button>
        <AnimatePresence>
          {whereOpen && <motion.div className="hm-where__menu" initial={{ opacity: 0, transform: 'translateY(-4px)' }} animate={{ opacity: 1, transform: 'translateY(0px)' }}
            exit={{ opacity: 0, transform: 'translateY(-4px)' }} transition={{ duration: .16, ease }}>
            {where.length > 0 && <p className="hm-where__now"><span>Searching in</span>{where.slice(0, 3).map(path => <b key={path} title={path}>{fileName(path)}</b>)}{where.length > 3 && <small>and {where.length - 3} more</small>}</p>}
            <button type="button" onClick={pickFolder}><FolderOpen size={15} aria-hidden="true"/>Choose a folder…</button>
            <button type="button" onClick={pickFiles}><FileStack size={15} aria-hidden="true"/>Choose files…</button>
          </motion.div>}
        </AnimatePresence>
      </div>
      <button type="button" className="hm-search__go" onClick={() => (busy ? navigate('/functions/search') : run())} disabled={!busy && !text.trim()}>
        {busy ? <>View search<ArrowRight size={16} aria-hidden="true"/></> : <>Search<ArrowRight size={16} aria-hidden="true"/></>}
      </button>

      <AnimatePresence>
        {open && <motion.div id="hm-palette" className="hm-palette" role="listbox"
          initial={{ opacity: 0, transform: 'translateY(-6px)' }} animate={{ opacity: 1, transform: 'translateY(0px)' }} exit={{ opacity: 0, transform: 'translateY(-6px)' }}
          transition={{ duration: .18, ease }}>
          {group(null, 'search')}
          {group(q ? 'From your history' : 'Recent searches', 'recent')}
          {group('Go to', 'page')}
          <p className="hm-palette__foot"><span><kbd>↑</kbd><kbd>↓</kbd> choose</span><span><kbd>Enter</kbd> open</span><span><kbd>Esc</kbd> close</span></p>
        </motion.div>}
      </AnimatePresence>
    </div>
  </div>;
}

/* Rotating tip with dots. Pauses while pointed at. */
export function ProTip() {
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  useEffect(() => {
    if (paused) return undefined;
    const timer = setInterval(() => setIndex(i => (i + 1) % TIPS.length), 9000);
    return () => clearInterval(timer);
  }, [paused]);
  const [tip, example] = TIPS[index];
  return <div className="hm-tip" onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}>
    <span className="hm-tip__badge"><Lightbulb size={15} aria-hidden="true"/>Pro tip</span>
    <span className="hm-tip__text" aria-live="polite">
      <AnimatePresence mode="wait" initial={false}>
        <motion.span key={index} initial={{ opacity: 0, transform: 'translateY(6px)' }} animate={{ opacity: 1, transform: 'translateY(0px)' }}
          exit={{ opacity: 0, transform: 'translateY(-6px)' }} transition={{ duration: .3, ease }}>
          {tip}{example && <> <code>{example}</code></>}
        </motion.span>
      </AnimatePresence>
    </span>
    <span className="hm-tip__dots" role="tablist" aria-label="Tips">
      {TIPS.map((_, i) => <button key={i} type="button" role="tab" aria-selected={i === index} aria-label={`Tip ${i + 1}`}
        className={i === index ? 'is-on' : ''} onClick={() => setIndex(i)}/>)}
    </span>
  </div>;
}

/* A search running (or just finished) while Home is open. */
export function LiveSearch() {
  const engine = useSharedSearchEngine();
  const navigate = useNavigate();
  const [finished, setFinished] = useState(false);
  const was = useRef(engine?.isSearching);
  useEffect(() => {
    if (was.current && !engine?.isSearching) setFinished(true);
    if (engine?.isSearching) setFinished(false);
    was.current = engine?.isSearching;
  }, [engine?.isSearching]);
  if (!engine) return null;
  const running = engine.isSearching;
  const show = running || finished;
  const percent = Math.min(100, Math.max(0, Math.round(Number(engine.searchProgress) || 0)));
  const mode = engine.searchType || 'standard';
  const found = engine.results.length;
  return <AnimatePresence initial={false}>
    {show && <motion.div className={`hm-live sm-tone sm-mode--${mode}${running ? '' : ' is-done'}`} key="live"
      initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={{ duration: .35, ease }}>
      <div className="hm-live__inner">
        <span className="hm-live__icon" aria-hidden="true">{running ? <Loader2 size={17} className="animate-spin"/> : <CheckCircle2 size={17}/>}</span>
        <span className="hm-live__text" aria-live="polite">
          <b>{running ? 'Searching' : 'Search finished'} {engine.keywords.slice(0, 3).map((word, i) => <q key={i}>{word}</q>)}</b>
          <small>{running ? `${percent}% · ` : ''}{found} {found === 1 ? 'file' : 'files'} found{engine.targetPaths.length ? ` · ${describeWhere(engine.targetPaths)}` : ''}</small>
        </span>
        <span className="hm-live__bar" aria-hidden="true"><motion.i animate={{ width: `${running ? Math.max(percent, 3) : 100}%` }} transition={{ duration: .5, ease }}/></span>
        {running && <button type="button" className="ui-button ui-button--sm" onClick={() => engine.handleCancelSearch()}><Square size={12} aria-hidden="true"/>Stop</button>}
        <button type="button" className="ui-button ui-button--sm hm-live__go" onClick={() => navigate('/functions/search')}>{running ? 'Watch' : 'See results'}<ArrowRight size={14} aria-hidden="true"/></button>
        {!running && <button type="button" className="hm-live__close" onClick={() => setFinished(false)} aria-label="Hide"><X size={14}/></button>}
      </div>
    </motion.div>}
  </AnimatePresence>;
}
