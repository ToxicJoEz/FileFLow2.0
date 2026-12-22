import React, { useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { ChevronRight, ExternalLink, FolderOpen } from 'lucide-react';
import { fileName, parentFolder } from '../../services/history.service';
import { relative } from '../dashboard/dashFormat';

// Turns "...[HIGHLIGHT]word[/HIGHLIGHT]..." into text with the word marked.
export const Highlighted = ({ text, className = '' }) => {
  if (!text) return null;
  const parts = text.split(/\[HIGHLIGHT\]|\[\/HIGHLIGHT\]/);
  return <span className={className}>{parts.map((part, idx) => idx % 2 ? <mark key={idx}>{part}</mark> : <React.Fragment key={idx}>{part}</React.Fragment>)}</span>;
};

const ext = path => (fileName(path).split('.').pop() || '').toLowerCase().slice(0, 5);

function ResultFile({ file, open, onToggle, compact, onOpened }) {
  const reduced = useReducedMotion();
  const api = window.pywebview?.api;
  // Searches saved before match details were kept only have one snippet.
  const oldEntry = !file.hits;
  const hits = file.hits || (file.snippet ? [{page: null, text: file.snippet}] : []);
  const gone = file.exists === false;
  const stop = action => event => { event.stopPropagation(); action(); };
  return <li className={`saved-file${open ? ' is-open' : ''}${gone ? ' is-missing' : ''}`}>
    <div className="saved-file__row" role="button" tabIndex={0} aria-expanded={open} onClick={onToggle}
      onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onToggle(); } }}>
      <ChevronRight size={15} className="saved-file__chevron" aria-hidden="true"/>
      <span className={`saved-file__tag saved-file__tag--${ext(file.path)}`}>{ext(file.path) || 'file'}</span>
      <span className="saved-file__main">
        <span className="saved-file__name"><strong title={file.path}>{fileName(file.path)}</strong>
          <small>{gone ? 'No longer on this PC' : parentFolder(file.path)}</small></span>
        {!open && !compact && <Highlighted className="saved-file__snippet" text={file.snippet}/>}
      </span>
      <span className="saved-file__count"><b>{file.matches}</b> {file.matches === 1 ? 'match' : 'matches'}</span>
      <span className="saved-file__actions">
        <button type="button" className="saved-file__icon" disabled={gone} aria-label={`Show ${fileName(file.path)} in folder`} title="Show in folder"
          onClick={stop(() => api?.show_in_explorer(file.path))}><FolderOpen size={15}/></button>
        <button type="button" className="saved-file__icon" disabled={gone} aria-label={`Open ${fileName(file.path)}`} title="Open file"
          onClick={stop(async () => { await api?.open_file(file.path); onOpened?.(); })}><ExternalLink size={15}/></button>
      </span>
    </div>
    <AnimatePresence initial={false}>
      {open && <motion.div className="saved-file__hits" initial={{height: 0, opacity: 0}} animate={{height: 'auto', opacity: 1}} exit={{height: 0, opacity: 0}}
        transition={{duration: reduced ? 0 : .26, ease: [0.16, 1, 0.3, 1]}}>
        <ol>
          {hits.length ? hits.map((hit, idx) => <motion.li key={idx} initial={{opacity: 0, x: reduced ? 0 : -6}} animate={{opacity: 1, x: 0}}
            transition={{delay: reduced ? 0 : .04 * idx, duration: .2}}>
            <span className="saved-file__page">{hit.where || (hit.page ? `Page ${hit.page}` : `#${idx + 1}`)}</span>
            <Highlighted text={hit.text}/>
          </motion.li>) : <li className="saved-file__empty">No match details were saved for this file.</li>}
        </ol>
        {oldEntry ? <p className="saved-file__foot"><span>This search was saved before match details were kept, so only one match is here. Search again to save its top 5.</span></p>
          : file.matches > hits.length && hits.length > 0 && <p className="saved-file__foot">
            <span>Top {hits.length} of {file.matches} matches. Open the file or search again to see them all.</span></p>}
      </motion.div>}
    </AnimatePresence>
  </li>;
}

// The files a saved search found last time, read from this PC's history (no new search).
// Click a file to slide down its matches with context.
export default function SavedResults({ item, limit = 8, compact = false, onOpened }) {
  const [all, setAll] = useState(false);
  const [openPath, setOpenPath] = useState(null);
  const found = item.last?.found || [];
  const shown = all ? found : found.slice(0, limit);
  const more = (item.last?.matched || 0) - found.length;
  if (!found.length) return <p className="saved-results__note">No files were found by this search.</p>;
  return <div className={`saved-results${compact ? ' saved-results--compact' : ''}`}>
    <p className="saved-results__note">Results from {relative(item.lastRun * 1000)}. Click a file to see its matches. Search again for fresh results.</p>
    <ul className="saved-results__list">
      {shown.map(file => <ResultFile key={file.path} file={file} compact={compact} onOpened={onOpened}
        open={openPath === file.path} onToggle={() => setOpenPath(value => value === file.path ? null : file.path)}/>)}
    </ul>
    {(found.length > limit || more > 0) && <p className="saved-results__more">
      {found.length > limit && <button type="button" className="ui-link" onClick={() => setAll(value => !value)}>{all ? 'Show fewer' : `Show all ${found.length}`}</button>}
      {more > 0 && (all || found.length <= limit) && <span>{more} more {more === 1 ? 'file was' : 'files were'} found; search again to see every result.</span>}
    </p>}
  </div>;
}
