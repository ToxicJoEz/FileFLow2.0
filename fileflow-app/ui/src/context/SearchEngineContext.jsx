import React, { createContext, useContext } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Search as SearchIcon, CheckCircle2 } from 'lucide-react';
import { useSearchEngine } from '../hooks/useSearchEngine';
import { useAuthStore } from '../store/useAuthStore';
import { searchFinished } from '../lib/queryClient';

const SearchEngineContext = createContext(null);
export const useSharedSearchEngine = () => useContext(SearchEngineContext);
const SEARCH_PATH = '/functions/search';

// One search engine for the whole signed-in app. Leaving the Search tab no longer cancels a
// search: it keeps running here, and its results are waiting when the user comes back.
export function SearchEngineProvider({ children }) {
  const location = useLocation();
  const active = location.pathname.startsWith(SEARCH_PATH);
  const engine = useSearchEngine({ active });
  // When a search ends, the cached history, storage info and totals are marked out of date.
  const actor = useAuthStore(state => state.user?._id || null);
  const wasSearching = React.useRef(false);
  React.useEffect(() => {
    if (wasSearching.current && !engine.isSearching) searchFinished(actor);
    wasSearching.current = engine.isSearching;
  }, [engine.isSearching, actor]);
  return <SearchEngineContext.Provider value={engine}>
    {children}
    {/* Home shows the running search in its own search box, so the reminder stays away there. */}
    <BackgroundSearchPill engine={engine} hidden={!active && location.pathname !== '/'}/>
  </SearchEngineContext.Provider>;
}

// Small reminder on other pages while a search runs (or just finished) in the background.
// `hidden` means the search page itself is not showing.
function BackgroundSearchPill({ engine, hidden }) {
  const navigate = useNavigate();
  const reduced = useReducedMotion();
  const [doneSeen, setDoneSeen] = React.useState(true);
  React.useEffect(() => {
    if (!hidden) setDoneSeen(true);
    else if (engine.isSearching) setDoneSeen(false);
  }, [engine.isSearching, hidden]);
  const percent = Math.min(100, Math.max(0, Math.round(Number(engine.searchProgress) || 0)));
  const show = hidden && (engine.isSearching || (!doneSeen && engine.hasSearched));
  return <AnimatePresence>
    {show && <motion.button type="button" className={`bg-search-pill${engine.isSearching ? '' : ' is-done'}`} onClick={() => navigate(SEARCH_PATH)}
      initial={{opacity: 0, y: reduced ? 0 : 16, scale: reduced ? 1 : .96}} animate={{opacity: 1, y: 0, scale: 1}} exit={{opacity: 0, y: reduced ? 0 : 12}}
      transition={{duration: .22, ease: [0.16, 1, 0.3, 1]}} aria-live="polite">
      {engine.isSearching ? <>
        <span className="bg-search-pill__ring" style={{'--p': percent}} aria-hidden="true"><SearchIcon size={14}/></span>
        <span className="bg-search-pill__text"><b>Searching in the background</b><small>{percent}% · {engine.results.length} {engine.results.length === 1 ? 'file' : 'files'} found so far</small></span>
      </> : <>
        <span className="bg-search-pill__ring is-done" aria-hidden="true"><CheckCircle2 size={16}/></span>
        <span className="bg-search-pill__text"><b>Search finished</b><small>{engine.results.length} {engine.results.length === 1 ? 'file' : 'files'} found</small></span>
      </>}
      <span className="bg-search-pill__go">View</span>
    </motion.button>}
  </AnimatePresence>;
}
