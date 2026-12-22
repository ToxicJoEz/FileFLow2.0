import React from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { AlertTriangle, Brain, ChevronDown, Clock3, Folder, Pencil, Repeat, RotateCcw, SpellCheck, TextSearch } from 'lucide-react';
import SavedResults from './SavedResults';
import { describeOptions, describeWhere, MODE_NAMES } from '../../services/history.service';
import { relative } from '../dashboard/dashFormat';

export const MODE_ICONS = {standard: TextSearch, fuzzy: SpellCheck, semantic: Brain};
const MODE_HINTS = {standard: 'Exact words', fuzzy: 'Forgives typos', semantic: 'By meaning'};

// One saved search: a colored box for the search type, the words, where it looked, the
// settings used, and how many files it found (click to see them without searching again).
export default function HistorySearchCard({ item, expanded, onToggle, onEdit, onRun, compact = false, onOpened }) {
  const reduced = useReducedMotion();
  const mode = MODE_ICONS[item.options?.search_type] ? item.options.search_type : 'standard';
  const Icon = MODE_ICONS[mode];
  const missing = Object.values(item.pathStates || {}).filter(value => value === 'missing').length;
  const allMissing = missing > 0 && missing === item.paths.length;
  const found = item.last?.matched ?? 0;
  const options = describeOptions(item);

  // Clicking anywhere on the card opens its results; buttons inside keep their own action.
  const toggleFromCard = event => {
    if (!found || event.target.closest('button, a, input')) return;
    onToggle();
  };
  const stop = action => event => { event.stopPropagation(); action(); };

  return <li className={`hsearch hsearch--${mode}${expanded ? ' is-open' : ''}${compact ? ' hsearch--compact' : ''}${found ? ' is-clickable' : ''}`}>
    <div className="hsearch__row" onClick={toggleFromCard}>
      <span className="hsearch__mode" title={MODE_HINTS[mode]}>
        <Icon size={compact ? 16 : 19} aria-hidden="true"/>
        <span><b>{MODE_NAMES[mode]}</b>{!compact && <small>{MODE_HINTS[mode]}</small>}</span>
      </span>
      <span className="hsearch__body">
        <span className="hsearch__terms">{item.keywords.map((term, idx) => <q key={idx}>{term}</q>)}</span>
        <span className="hsearch__meta">
          <span title={item.paths.join('\n')} className={missing ? 'is-warn' : ''}>
            {missing ? <AlertTriangle size={13} aria-label={allMissing ? 'No longer on this PC' : 'Some items are no longer on this PC'}/> : <Folder size={13} aria-hidden="true"/>}
            {describeWhere(item.paths)}
          </span>
          <span><Clock3 size={13} aria-hidden="true"/>{relative(item.lastRun * 1000)}</span>
          {item.runs > 1 && <span><Repeat size={13} aria-hidden="true"/>Ran {item.runs} times</span>}
        </span>
        {options.length > 0 && <span className="hsearch__opts">{options.map(text => <span key={text}>{text}</span>)}</span>}
      </span>
      <span className="hsearch__side">
        <button type="button" className="hsearch__found" aria-expanded={expanded} disabled={!found} onClick={stop(onToggle)}
          title={found ? 'Show the files this search found' : 'This search found no files'}>
          <b>{found}</b><span>{found === 1 ? 'file found' : 'files found'}</span>
          {found > 0 && <ChevronDown size={15} aria-hidden="true"/>}
        </button>
        <span className="hsearch__actions">
          <button type="button" className="hsearch__btn" onClick={stop(onEdit)} title="Load these settings and change anything before searching"><Pencil size={14} aria-hidden="true"/>Edit</button>
          <button type="button" className="hsearch__btn hsearch__btn--primary" onClick={stop(onRun)} disabled={allMissing}
            title={allMissing ? 'These folders and files are no longer on this PC' : 'Run the same search again'}><RotateCcw size={14} aria-hidden="true"/>Search again</button>
        </span>
      </span>
    </div>
    <AnimatePresence initial={false}>
      {expanded && <motion.div className="hsearch__results" initial={{height: 0, opacity: 0}} animate={{height: 'auto', opacity: 1}} exit={{height: 0, opacity: 0}}
        transition={{duration: reduced ? 0 : .3, ease: [0.16, 1, 0.3, 1]}}>
        <div className="hsearch__results-inner"><SavedResults item={item} limit={compact ? 5 : 8} compact={compact} onOpened={onOpened}/></div>
      </motion.div>}
    </AnimatePresence>
  </li>;
}
