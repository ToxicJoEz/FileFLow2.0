import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { useNavigate } from 'react-router-dom';
import { History, Lock } from 'lucide-react';
import HistorySearchCard from '../history/HistorySearchCard';
import { useRecentSearches } from '../../hooks/queries';

// "Recent" button on the search page: this account's last searches, kept only on this PC.
// Search again = same words, folders/files, file types and options, run now.
// Edit = load them so the user can change anything (e.g. Semantic -> Fuzzy) before searching.
export default function RecentSearches({ onApply, disabled }) {
  const [open, setOpen] = useState(false);
  // In-memory cache for this account: reopening the popover shows the list at once, then re-reads it.
  const recent = useRecentSearches(8, open);
  const state = { loading: recent.isFetching, items: recent.data?.items || [], error: recent.data?.error || (recent.isError ? 'History is not available.' : '') };
  const [expanded, setExpanded] = useState(null);
  const box = useRef(null);
  const navigate = useNavigate();
  const reduced = useReducedMotion();

  useEffect(() => {
    if (!open) return undefined;
    const outside = event => { if (box.current && !box.current.contains(event.target)) setOpen(false); };
    const escape = event => { if (event.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', outside);
    document.addEventListener('keydown', escape);
    return () => { document.removeEventListener('mousedown', outside); document.removeEventListener('keydown', escape); };
  }, [open]);

  const use = (item, run) => { setOpen(false); onApply(item, { run }); };

  return <div className="recent-searches" ref={box}>
    <button type="button" className="recent-searches__toggle" onClick={() => setOpen(value => !value)} disabled={disabled}
      aria-expanded={open} aria-haspopup="dialog" title="Your recent searches on this PC">
      <History size={16} aria-hidden="true" /><span className="hidden sm:inline">Recent</span>
    </button>
    <AnimatePresence>
      {open && <motion.div className="recent-searches__panel" role="dialog" aria-label="Recent searches"
        initial={{ opacity: 0, y: reduced ? 0 : -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: reduced ? 0 : -4 }}
        transition={{ duration: .16, ease: [0.16, 1, 0.3, 1] }}>
        <header className="recent-searches__head">
          <strong>Recent searches</strong>
          <span><Lock size={12} aria-hidden="true" />Only on this PC, only for you</span>
        </header>
        {state.loading && !state.items.length && <p className="recent-searches__note">Loading…</p>}
        {!state.loading && state.error && <p className="recent-searches__note">{state.error}</p>}
        {!state.loading && !state.error && !state.items.length && <p className="recent-searches__note">Your searches will show up here after you run them.</p>}
        {state.items.length > 0 && <ul className="recent-searches__list hsearch-list hsearch-list--compact">
          {state.items.map(item => <HistorySearchCard key={item.id} item={item} compact expanded={expanded === item.id}
            onToggle={() => setExpanded(expanded === item.id ? null : item.id)} onEdit={() => use(item, false)} onRun={() => use(item, true)}/>)}
        </ul>}
        <footer className="recent-searches__foot">
          <button type="button" className="ui-link" onClick={() => { setOpen(false); navigate('/dashboard', { state: { focus: 'history' } }); }}>See all your history</button>
        </footer>
      </motion.div>}
    </AnimatePresence>
  </div>;
}
