import React, { useState, useEffect, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { Virtuoso } from 'react-virtuoso';
import Dropdown from '../common/Dropdown';
import Modal from '../common/Modal';
import Loader from '../common/Loader';
import { 
  Search as SearchIcon, 
  FileText, 
  FileSpreadsheet, 
  ExternalLink, 
  Maximize2,
  FolderOpen,
  Folder,
  Copy,
  Check,
  X,
  Download,
  Keyboard,
  AlertTriangle,
  UploadCloud,
  Construction,
  ArrowRight
} from 'lucide-react';
import RecentSearches from './RecentSearches';
import SearchModePicker, { modeInfo } from '../common/SearchModePicker';
import { FILE_TYPE_FILTERS, FAILURE_LABELS, previewTerms, renderSemanticMatch } from '../../hooks/useSearchEngine';

// Shown by the keyboard button on the search screen and by pressing "?".
const SEARCH_SHORTCUTS = [
  ['Ctrl + Enter', 'Run the search'],
  ['Ctrl + F', 'Jump to the search box'],
  ['\u2191 / \u2193', 'Previous or next result'],
  ['\u2190 / \u2192', 'Matching passages or document preview'],
  ['Enter', 'Open the selected file'],
  ['Ctrl + Shift + E', 'Show the selected file in its folder'],
  ['Ctrl + Shift + C', 'Copy the selected file path'],
  ['Ctrl + E', 'Export all results to Excel'],
  ['Esc', 'Cancel a running search'],
  ['?', 'Show or hide this list'],
];

const normalizeSpace = (text) => String(text || '').replace(/\s+/g, ' ').trim().toLowerCase();

const pageTransitionVariants = {
  initial: { opacity: 0, y: 12 },
  animate: { opacity: 1, y: 0, transition: { duration: 0.35, ease: [0.16, 1, 0.3, 1] } },
  exit: { opacity: 0, y: -10, transition: { duration: 0.2, ease: [0.16, 1, 0.3, 1] } }
};

// Only PDFs have a preview for now. Other types show this instead, and the engine is not asked
// for a preview of them. It is built hidden, then faded in (app motion rule).
const PreviewWorkInProgress = ({ file, onOpen }) => (
  <motion.div
    key={file.path}
    className="search-preview__wip ui-empty"
    initial={{ opacity: 0, y: 8 }}
    animate={{ opacity: 1, y: 0 }}
    transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
  >
    <span className="ui-empty__icon" aria-hidden="true"><Construction size={26} /></span>
    <h3>Work in progress</h3>
    <p>Preview for {file.type ? `${file.type} files` : 'this file type'} is coming soon. For now, only PDFs can be previewed here.</p>
    <button type="button" className="ui-button ui-button--ghost ui-button--sm search-preview__wip-open" onClick={() => onOpen(file.path)}>
      <ExternalLink size={15} aria-hidden="true" /> Open file
    </button>
  </motion.div>
);

// Not used while non-PDF preview is a work in progress; kept for when it comes back.
// eslint-disable-next-line no-unused-vars
const DocumentTextPreview = ({ file, focus }) => {
  const containerRef = useRef(null);
  const [blocks, setBlocks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    setLoading(true);
    setBlocks([]);
    setError('');
    window.pywebview.api.get_document_preview(file.path).then((res) => {
      if (!active) return;
      if (res?.error) setError(res.error);
      else setBlocks(res?.blocks || []);
    }).catch((err) => {
      if (active) setError(String(err));
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [file.path]);

  // Meaning-based matches have no exact words to mark: mark the blocks of each passage.
  const passages = (file.allMatches || []).filter(m => m.semantic).map(m => normalizeSpace(m.context)).filter(Boolean);
  const inPassage = (block) => {
    const text = normalizeSpace(block);
    return text.length >= 3 && passages.some(p => p.includes(text) || (text.length > 40 && text.includes(p.slice(0, 40))));
  };
  const focusText = normalizeSpace(String(focus?.context || '').replace(/\[\/?(?:FUZZY_)?HIGHLIGHT\]/gi, ''));

  // Scroll to the passage the user clicked in "Matching passages".
  useEffect(() => {
    if (loading || !focusText || !containerRef.current) return;
    const target = containerRef.current.querySelector('[data-focus="true"]');
    target?.scrollIntoView({ block: 'center' });
  }, [loading, focusText, blocks]);

  const renderHighlightedText = (text) => {
    if (!file.allMatches || file.allMatches.length === 0) return text;
    const matchedStrings = new Set();
    file.allMatches.filter(m => !m.semantic).forEach(m => {
       const parts = m.context.match(/\[(?:FUZZY_)?HIGHLIGHT\](.*?)\[\/(?:FUZZY_)?HIGHLIGHT\]/gi);
       if (parts) {
           parts.forEach(p => {
               const inner = p.replace(/\[\/?(?:FUZZY_)?HIGHLIGHT\]/gi, '');
               matchedStrings.add(inner);
           });
       }
       matchedStrings.add(m.keyword);
    });
    const keywords = [...matchedStrings].filter(Boolean);
    if (!keywords.length) return text;
    const regexStr = keywords.map(kw => kw.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
    const regex = new RegExp(`(${regexStr})`, 'gi');
    
    const parts = text.split(regex);
    return parts.map((part, i) => {
      const isMatch = keywords.some(kw => kw.toLowerCase() === part.toLowerCase());
      return isMatch ? (
        <mark key={i} className="bg-[#8735a8]/40 text-white rounded-[2px] px-[2px] ">
          {part}
        </mark>
      ) : part;
    });
  };

  if (loading) {
    return (
      <Loader className="w-full h-full" text="Loading clean text…" />
    );
  }

  return (
    <div ref={containerRef} className="w-full h-full p-6 overflow-y-auto custom-scrollbar bg-[#110e19]">
      <div className="max-w-3xl mx-auto space-y-4">
        {error ? <p role="alert" className="text-red-400 text-sm">{error}</p> : blocks.length === 0 ? (
          <p className="text-center text-[var(--text-muted)] italic mt-10">No readable text found.</p>
        ) : (
          blocks.map((block, idx) => {
            const semantic = passages.length > 0 && inPassage(block);
            const focused = Boolean(focusText) && (focusText.includes(normalizeSpace(block)) || normalizeSpace(block).includes(focusText));
            return (
              <p key={idx} data-focus={focused ? 'true' : undefined}
                className={`text-[13px] text-[var(--text-secondary)] leading-relaxed break-words font-sans ${semantic ? 'search-preview__semantic' : ''} ${focused ? 'search-preview__focused' : ''}`}
                title={semantic ? 'Part of a passage that matched by meaning' : undefined}>
                {renderHighlightedText(block)}
              </p>
            );
          })
        )}
      </div>
    </div>
  );
};

export default function SearchLayoutClassic({ engine }) {
  const {
    keywords, setKeywords, query, setQuery, isCaseSensitive, setIsCaseSensitive,
    isWholeWord, setIsWholeWord, searchType, setSearchType, matchAll, setMatchAll, showExclude, setShowExclude,
    excludeKeywords, setExcludeKeywords, excludeQuery, setExcludeQuery,
    fuzzyTolerance, setFuzzyTolerance, semanticLimit, setSemanticLimit, semanticProgress,
    targetPaths, results, setResults, setHasSearched, selectedFile, setSelectedFile, selectedFilterIdx, setSelectedFilterIdx,
    isSearching, searchProgress, hasSearched, latency, errorMsg, setErrorMsg, sortOption, setSortOption,
    copiedStates, rightPaneTab, setRightPaneTab, exportState, setExportState, inputRef, dateFilter, setDateFilter, sizeFilter, setSizeFilter, searchScope, setSearchScope,
    handleExport, removeKeyword, handleKeyDown, handleBlur, handleSelectFolder,
    handleSelectFiles, handleOpenFile, handleShowInExplorer, handleCancelSearch, handleClear, executeSearch, copyToClipboard,
    getSortedResults, getSortedMatches, getFileBadge, highlightText,
    failures, leftPaneTab, setLeftPaneTab, previewPage, showMatchInPreview,
    isDraggingFiles, dropNotice, showShortcuts, setShowShortcuts, applyHistory
  } = engine;
  const [focusMatch, setFocusMatch] = useState(null);
  const [pdfHighlighted, setPdfHighlighted] = useState(false);
  const resultsListRef = useRef(null);
  const failureCounts = failures.reduce((acc, f) => ({ ...acc, [f.reason]: (acc[f.reason] || 0) + 1 }), {});

  useEffect(() => { setFocusMatch(null); }, [selectedFile?.path]);

  // Keep the result picked with the arrow keys in view.
  useEffect(() => {
    if (!selectedFile || !resultsListRef.current) return;
    const row = resultsListRef.current.querySelector(`[data-result-id="${CSS.escape(String(selectedFile.id))}"]`);
    row?.scrollIntoView({ block: 'nearest' });
  }, [selectedFile?.id]);

  const openMatch = (match) => {
    setFocusMatch(match);
    // Only PDFs have a preview for now; other types stay on the matches list.
    if (selectedFile?.type === 'PDF') showMatchInPreview(match);
  };

  const [pdfPreviewUrl, setPdfPreviewUrl] = useState('');
  const [pdfPreviewError, setPdfPreviewError] = useState('');
  useEffect(() => {
    let active = true;
    setPdfPreviewUrl('');
    setPdfPreviewError('');
    setPdfHighlighted(false);
    if (selectedFile?.type === 'PDF' && rightPaneTab === 'preview') {
      // The served copy carries highlights for every hit; the file itself is not changed.
      window.pywebview.api.get_pdf_preview_url(selectedFile.path, previewTerms(selectedFile)).then((res) => {
        if (!active) return;
        if (res.error) setPdfPreviewError(res.error);
        else { setPdfPreviewUrl(res.url); setPdfHighlighted(Boolean(res.highlighted)); }
      }).catch((err) => { if (active) setPdfPreviewError(String(err)); });
    }
    return () => { active = false; };
  }, [selectedFile?.path, rightPaneTab]);

  return (
    <motion.div 
      initial="initial"
      animate="animate"
      exit="exit"
      variants={pageTransitionVariants}
      className={`search-page sp sm-tone sm-mode--${searchType} absolute inset-0 flex flex-col overflow-hidden pb-6`}
    >
      {/* Appears only while files are dragged over the window; the whole screen accepts the drop. */}
      <AnimatePresence>
        {isDraggingFiles && (
          <motion.div
            key="drop-hint"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="search-drop-hint"
            aria-hidden="true"
          >
            <div className="search-drop-hint__label"><UploadCloud size={22} /> Drop files or folders to search them</div>
          </motion.div>
        )}
      </AnimatePresence>
      <header className="search-header sp-hero flex flex-col shrink-0 relative z-10 gap-3">
        {/* Search type (coloured, like Home), what it does, and the recent searches */}
        <div className="sp-top">
          <SearchModePicker id="sp-mode" value={searchType} onChange={setSearchType} disabled={isSearching} />
          <AnimatePresence mode="wait" initial={false}>
            <motion.p key={searchType} className="sp-about" initial={{ opacity: 0, transform: 'translateY(4px)' }} animate={{ opacity: 1, transform: 'translateY(0px)' }}
              exit={{ opacity: 0, transform: 'translateY(-4px)' }} transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}>
              {modeInfo(searchType).about}
            </motion.p>
          </AnimatePresence>
          <RecentSearches onApply={applyHistory} disabled={isSearching} />
        </div>
        {/* TOP ROW: Core Search (Input + Actions) */}
        <div className="flex items-start gap-3 w-full">
          {/* Input box */}
          <div 
            className="search-keyword-field relative flex items-start bg-[var(--bg-input)] border border-[var(--border-default)] focus-within:border-[#8735a8] rounded-lg transition-all duration-200 px-3 py-2 cursor-text flex-1 min-w-0"
            onClick={() => inputRef.current?.focus()}
          >
            <SearchIcon size={20} className="sp-field__icon mr-2 shrink-0 mt-[3px]" />
            
            <div className="flex items-center flex-wrap gap-1.5 flex-1 min-w-0 max-h-[100px] overflow-y-auto" style={{scrollbarWidth: 'none'}}>
              {keywords.map((kw, idx) => (
                <span 
                  key={idx} 
                  className="search-keyword-chip flex items-center gap-1.5 bg-[#8735a8]/20 border border-[#8735a8]/30 text-[var(--text-primary)] px-2 py-0.5 rounded-md text-sm font-normal"
                >
                  {kw}
                  <button 
                    type="button" aria-label={`Remove keyword ${kw}`} onClick={(e) => { e.stopPropagation(); removeKeyword(idx); inputRef.current?.focus(); }}
                    className="hover:text-white text-[var(--ui-violet)] transition-colors"
                  >
                    <X size={14} />
                  </button>
                </span>
              ))}
              
              <input 
                ref={inputRef}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={handleKeyDown}
                onBlur={handleBlur}
                className="search-keyword-input bg-transparent border-none outline-none text-[var(--text-primary)] text-sm flex-1 min-w-[120px] placeholder-[var(--text-muted)]"
                placeholder={keywords.length === 0 ? (searchType === 'semantic' ? modeInfo('semantic').placeholder : 'Type a word and press Enter, add as many as you like…') : ""} 
                type="text"
                autoFocus
              />
            </div>
            
            
              {targetPaths.length > 0 && (
                <div 
                  className="hidden md:flex items-center gap-1.5 px-3 py-1.5 bg-[var(--bg-input)] rounded-md border border-[var(--border-default)] shrink-0 max-w-[30%] overflow-hidden cursor-default"
                  title={targetPaths.length === 1 ? targetPaths[0] : `${targetPaths.length} items selected`}
                >
                  <span className="text-[12.5px] uppercase font-bold tracking-wider text-[var(--text-muted)] shrink-0">Target</span>
                  <div className="w-px h-3 bg-[var(--border-default)] shrink-0"></div>
                  <span className="text-[12.5px] text-[#a59eb8] truncate">
                    {targetPaths.length === 1 ? targetPaths[0] : `${targetPaths.length} items selected`}
                  </span>
                </div>
              )}

              {(keywords.length > 0 || query) && (
              <button 
                onClick={(e) => {
                  e.stopPropagation();
                  handleClear();
                  inputRef.current?.focus();
                }}
                className="sp-clear shrink-0"
                title="Clear search" aria-label="Clear search"
              >
                <X size={16} />
              </button>
            )}
          </div>
          <div className="sp-where flex items-center bg-[var(--bg-input)] border border-[var(--border-default)] rounded-lg overflow-hidden h-[42px] shrink-0">
            <button 
              onClick={handleSelectFolder}
              className="flex items-center gap-2 hover:bg-[var(--border-default)] text-[var(--text-muted)] hover:text-white px-4 h-[42px] transition-all text-sm font-normal border-r border-[var(--border-default)]"
              title="Select Folder"
            >
              <FolderOpen size={16} />
              <span className="hidden sm:inline">Folder</span>
            </button>
            <button 
              onClick={handleSelectFiles}
              className="flex items-center gap-2 hover:bg-[var(--border-default)] text-[var(--text-muted)] hover:text-white px-4 h-[42px] transition-all text-sm font-normal"
              title="Select Files"
            >
              <FileText size={16} />
              <span className="hidden sm:inline">Files</span>
            </button>
          </div>
          <div className="flex items-center gap-2 shrink-0 h-[42px]">
            {!isSearching ? (
              <>
                <button 
                  onClick={() => executeSearch()}
                  className="sp-go flex items-center justify-center gap-2 px-7 h-[42px] rounded-lg font-normal shrink-0"
                >
                  Search <ArrowRight size={16} aria-hidden="true" />
                </button>

                {results.length > 0 && (
                  <>
                    <button onClick={() => handleExport()} className="flex items-center justify-center gap-2 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 hover:border-emerald-500/50 px-4 h-[42px] rounded-lg text-sm font-normal transition-all shrink-0" title="Export Results to Excel">
                      <Download size={16} />
                      Export
                    </button>
                    <button 
                      onClick={handleClear}
                      className="flex items-center justify-center bg-red-500/10 hover:bg-red-500/20 text-red-400 border border-red-500/30 hover:border-red-500/50 px-4 h-[42px] rounded-lg text-sm font-normal transition-all shrink-0"
                      title="Clear Search"
                    >
                      Clear
                    </button>
                  </>
                )}
              </>
            ) : (
              <div className="search-running">
                <div className="search-running__status" role="progressbar" aria-label="Search progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(100,Math.max(0,Math.round(Number(searchProgress)||0)))}>
                  <div className="search-running__heading"><span><i aria-hidden="true" />{searchProgress >= 100 ? 'Finishing up' : searchType === 'semantic' ? 'Preparing & searching' : 'Searching'}</span><strong>{Math.min(100,Math.max(0,Math.round(Number(searchProgress)||0)))}<small>%</small></strong></div>
                  {searchType==='semantic'&&semanticProgress&&<small className="search-running__detail" title="Percentage advances as files complete">{semanticProgress.stage} · {semanticProgress.filesDone}/{semanticProgress.filesTotal} files{semanticProgress.stage==='preparing'?` · ${semanticProgress.passages} passages`:''}{semanticProgress.device?` · ${semanticProgress.device==='gpu'?'GPU':'CPU'}`:''}</small>}
                  {searchType==='semantic'&&semanticProgress?.fallback&&<small className="search-running__detail">{semanticProgress.fallback}</small>}
                  <div className="search-running__track"><div className="search-running__fill" style={{width:`${Math.min(100,Math.max(0,Number(searchProgress)||0))}%`}} /></div>
                </div>
                <button onClick={handleCancelSearch} className="search-running__cancel">Cancel</button>
              </div>
            )}
          </div>
        </div>

        {/* BOTTOM ROW: Filters and Scope */}
        {!isSearching && (
          <div className="flex items-center flex-wrap gap-x-3 gap-y-3 w-full z-20">
            
            {searchType === 'fuzzy' && (
              <div className="flex items-center bg-[var(--bg-input)] border border-[var(--border-default)] rounded-lg h-[36px] px-3 gap-3 shrink-0">
                <span className="text-[12.5px] font-normal text-[var(--text-muted)]">Tolerance:</span>
                <input type="range" min="1" max="3" step="1" value={fuzzyTolerance} onChange={(e) => setFuzzyTolerance(parseInt(e.target.value))} className="sp-range w-24" />
                <span className="sp-range__value text-[12.5px] font-normal w-12">{fuzzyTolerance === 1 ? 'Strict' : fuzzyTolerance === 2 ? 'Normal' : 'Loose'}</span>
              </div>
            )}
            
            <Dropdown
              options={FILE_TYPE_FILTERS.map((f, i) => ({ label: f.label, value: i }))}
              value={selectedFilterIdx}
              onChange={(val) => setSelectedFilterIdx(prev => {
                  if (val === 0) return [0];
                  let next = Array.isArray(prev) && prev.includes(0) ? [] : [...(Array.isArray(prev) ? prev : [prev])];
                  if (next.includes(val)) {
                    next = next.filter(v => v !== val);
                    if (next.length === 0) return [0];
                  } else {
                    next.push(val);
                  }
                  return next;
                })}
                isMulti={true}
              className="min-w-[170px] w-fit shrink-0 h-[36px]"
            />
            
            {searchType !== 'semantic' && <>
            {/* Advanced Search Options Inline Capsule */}
            <div className="search-filter-group flex items-center shrink-0">
              <button onClick={() => setMatchAll(!matchAll)} className={`flex items-center justify-center px-4 h-full text-[12.5px] font-normal transition-all duration-200 ${matchAll ? 'search-mode-selected' : 'text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--border-default)]'}`}>{matchAll ? 'Match All' : 'Match Any'}</button>
              {searchType !== 'fuzzy' && (
                <>
                  <div className="w-px h-full bg-[var(--border-default)]"></div>
                  <button onClick={() => setIsCaseSensitive(!isCaseSensitive)} className={`flex items-center justify-center px-4 h-full text-[12.5px] font-normal transition-all duration-200 ${isCaseSensitive ? 'search-mode-selected' : 'text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--border-default)]'}`}>Case Sensitive</button>
                  <div className="w-px h-full bg-[var(--border-default)]"></div>
                  <button onClick={() => setIsWholeWord(!isWholeWord)} className={`flex items-center justify-center px-4 h-full text-[12.5px] font-normal transition-all duration-200 ${isWholeWord ? 'search-mode-selected' : 'text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--border-default)]'}`} title="Match Exact Whole Word">Exact Match</button>
                </>
              )}
              <div className="w-px h-full bg-[var(--border-default)]"></div>
              <button onClick={() => setShowExclude(!showExclude)} className={`flex items-center justify-center px-4 h-full text-[12.5px] font-normal transition-all duration-200 ${showExclude ? 'search-mode-selected' : 'text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--border-default)]'}`}>Exclude</button>
            </div>
            
            </>}
            {searchType === 'standard' && (
              <Dropdown options={[{ label: 'Search Content', value: 'content' }, { label: 'Search Name', value: 'name' }]} value={searchScope} onChange={setSearchScope} className="min-w-[160px] w-fit shrink-0 h-[36px]" />
            )}
            <Dropdown options={[{ label: 'Any Date', value: 'any' }, { label: 'Past 24h', value: '24h' }, { label: 'Past Week', value: 'week' }, { label: 'Past Month', value: 'month' }, { label: 'Past Year', value: 'year' }]} value={dateFilter} onChange={setDateFilter} className="min-w-[128px] w-fit shrink-0 h-[36px]" />
            <Dropdown options={[{ label: 'Any Size', value: 'any' }, { label: '< 1MB', value: 'small' }, { label: '1 - 10MB', value: 'medium' }, { label: '10 - 100MB', value: 'large' }, { label: '> 100MB', value: 'huge' }]} value={sizeFilter} onChange={setSizeFilter} className="min-w-[128px] w-fit shrink-0 h-[36px]" />
  
            {searchType === 'semantic' && <><Dropdown options={[{label:'Up to 10 passages',value:10},{label:'Up to 20 passages',value:20},{label:'Up to 50 passages',value:50}]} value={semanticLimit} onChange={setSemanticLimit} className="min-w-[170px] h-[36px]"/><span className="sp-note">The first search in a folder prepares its files, later ones are fast.</span></>}
            {/* Exclude Input Box (Slide Out) */}
            <AnimatePresence>
              {showExclude && searchType !== 'semantic' && (
                <motion.div
                  initial={{ opacity: 0, width: 0 }}
                  animate={{ opacity: 1, width: 'auto' }}
                  exit={{ opacity: 0, width: 0 }}
                  className="flex items-center max-w-[300px] h-[36px] bg-[var(--bg-input)] border border-[var(--border-default)] focus-within:border-[#8735a8]/50 rounded-lg px-2 cursor-text overflow-hidden transition-colors shrink-0"
                  onClick={() => document.getElementById('exclude-input')?.focus()}
                >
                  <div className="flex items-center flex-nowrap gap-1 w-full h-full overflow-x-auto" style={{scrollbarWidth: 'none'}}>
                    {excludeKeywords.map((kw, i) => (
                      <motion.span 
                        initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1 }}
                        key={i} 
                        className="bg-red-500/10 border border-red-500/30 text-red-400 px-1.5 h-6 rounded text-[12.5px] font-normal tracking-wide flex items-center gap-1 shrink-0"
                      >
                        {kw}
                        <button onClick={(e) => { e.stopPropagation(); setExcludeKeywords(excludeKeywords.filter((_, idx) => idx !== i)); }} className="hover:text-white transition-colors"><X size={10} /></button>
                      </motion.span>
                    ))}
                    
                    <input 
                      id="exclude-input"
                      type="text"
                      value={excludeQuery}
                      onChange={(e) => setExcludeQuery(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' && excludeQuery.trim()) {
                          const val = excludeQuery.trim();
                          if (keywords.includes(val)) {
                            setErrorMsg(`Wait, you are already searching for "${val}"! You can't exclude it.`);
                            setExcludeQuery('');
                          } else if (!excludeKeywords.includes(val)) {
                            setExcludeKeywords([...excludeKeywords, val]);
                            setExcludeQuery('');
                            setErrorMsg(''); // clear error if valid
                          } else {
                            setExcludeQuery('');
                          }
                        } else if (e.key === 'Backspace' && !excludeQuery && excludeKeywords.length > 0) {
                          setExcludeKeywords(excludeKeywords.slice(0, -1));
                        }
                      }}
                      className="bg-transparent border-none outline-none text-[var(--text-primary)] text-[12.5px] min-w-[80px] flex-1 h-full placeholder-red-500/40"
                      placeholder={excludeKeywords.length === 0 ? "Exclude..." : ""}
                    />
                  </div>
                </motion.div>
              )}
            </AnimatePresence>

            
          </div>
        )}
        {errorMsg && (
          <div className="text-[12.5px] text-red-400 bg-red-400/10 px-3 py-2 rounded-md border border-red-500/20 inline-block w-fit">
            {errorMsg}
            {failures.length > 0 && leftPaneTab !== 'failed' && (
              <button type="button" onClick={() => setLeftPaneTab('failed')} className="ml-2 underline underline-offset-2 hover:text-red-300">Show failed</button>
            )}
          </div>
        )}
        {dropNotice && !errorMsg && (
          <div role="status" className="text-[12.5px] text-emerald-300 bg-emerald-400/10 px-3 py-2 rounded-md border border-emerald-500/20 inline-block w-fit">
            {dropNotice}
          </div>
        )}
      </header>

      {/* Main Content Area (Split Panes) */}
      <div className="flex-1 min-h-0 flex gap-4 pr-1 mt-2">
        {/* LEFT PANE: results and failures */}
        <div className="sp-results shrink-0 border-r border-[var(--border-default)] flex flex-col">
          <div className="flex items-center justify-between mb-4 gap-2">
            {failures.length > 0 ? (
              <div className="search-pane-tabs" role="tablist" aria-label="Search outcome">
                <button type="button" role="tab" aria-selected={leftPaneTab === 'results'} onClick={() => setLeftPaneTab('results')}>
                  {results.length} found
                </button>
                <button type="button" role="tab" aria-selected={leftPaneTab === 'failed'} onClick={() => setLeftPaneTab('failed')} className="search-pane-tabs__failed">
                  <AlertTriangle size={13} /> {failures.length} failed
                </button>
              </div>
            ) : (
              <span className="sp-count text-sm text-[var(--text-muted)] font-normal whitespace-nowrap"><b>{results.length}</b> {results.length === 1 ? 'file' : 'files'} found</span>
            )}
            
            <div className="flex items-center gap-2 relative">
              <button type="button" onClick={() => setShowShortcuts(v => !v)} aria-expanded={showShortcuts}
                className="search-shortcuts-toggle" title="Keyboard shortcuts (?)" aria-label="Keyboard shortcuts">
                <Keyboard size={15} />
              </button>
              {showShortcuts && (
                <div className="search-shortcuts" role="dialog" aria-label="Keyboard shortcuts">
                  <div className="search-shortcuts__title">Keyboard shortcuts</div>
                  {SEARCH_SHORTCUTS.map(([keys, action]) => (
                    <div key={keys} className="search-shortcuts__row"><kbd>{keys}</kbd><span>{action}</span></div>
                  ))}
                </div>
              )}
              {results.length > 0 && failures.length === 0 && (
                <Dropdown
                  options={[
                    { label: 'Most matches', value: 'matches' },
                    { label: 'File type', value: 'type' },
                    { label: 'Name', value: 'name' }
                  ]}
                  value={sortOption}
                  onChange={(val) => setSortOption(val)}
                  className="min-w-[140px] w-fit h-[34px]"
                />
              )}
              <span className="text-[12.5px] text-[var(--text-muted)] bg-[#ffffff05] px-2 py-1 rounded-full font-normal whitespace-nowrap shrink-0">{(latency / 1000).toFixed(1)}s</span>
            </div>
          </div>
          {results.length > 0 && failures.length > 0 && leftPaneTab === 'results' && (
            <div className="mb-3">
                <Dropdown
                  options={[
                    { label: 'Most matches', value: 'matches' },
                    { label: 'File type', value: 'type' },
                    { label: 'Name', value: 'name' }
                  ]}
                  value={sortOption}
                  onChange={(val) => setSortOption(val)}
                  className="min-w-[140px] w-fit h-[34px]"
                />
            </div>
          )}
          
          {leftPaneTab === 'failed' && failures.length > 0 ? (
            <div className="flex-1 overflow-y-auto flex flex-col gap-2 pr-2" style={{scrollbarWidth: 'thin', scrollbarColor: '#2d2a3d transparent'}}>
              <p className="search-failed__summary">
                These were skipped; everything else was searched.{' '}
                {Object.entries(failureCounts).map(([reason, count]) => `${count} ${FAILURE_LABELS[reason].toLowerCase()}`).join(' \u00b7 ')}
              </p>
              {failures.map((item) => (
                <div key={item.id} className={`search-failed__item search-failed__item--${item.reason}`}>
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span className="font-semibold truncate text-[13px] text-[var(--text-primary)]" title={item.name}>
                      {item.folder ? <Folder size={12} className="inline mr-1 -mt-0.5" /> : null}{item.name}
                    </span>
                    <span className="search-failed__badge">{FAILURE_LABELS[item.reason]}</span>
                  </div>
                  <div className="text-[12.5px] text-[var(--text-muted)] truncate mb-1.5 opacity-70" title={item.path}>{item.path}</div>
                  <p className="text-[12.5px] text-[#c4bdd6] leading-relaxed break-words">{item.message}</p>
                  <div className="flex gap-2 mt-2">
                    <button type="button" className="search-failed__action" onClick={() => handleShowInExplorer(item.path)}><Folder size={12} /> Open in folder</button>
                    <button type="button" className="search-failed__action" onClick={() => copyToClipboard(item.path, item.id)}>
                      {copiedStates[item.id] ? <Check size={12} className="text-green-400" /> : <Copy size={12} />} Copy path
                    </button>
                  </div>
                </div>
              ))}
            </div>
          ) : (
          <div ref={resultsListRef} className="flex-1 overflow-y-auto flex flex-col gap-2 pr-2" style={{scrollbarWidth: 'thin', scrollbarColor: '#2d2a3d transparent'}}>
            {getSortedResults().map((res, idx) => (
              <motion.button 
                initial={{ opacity: 0, x: -10 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: Math.min(idx * 0.05, 0.5) }}
                key={res.id} 
                data-result-id={res.id}
                onClick={() => setSelectedFile(res)}
                className={`search-result-item flex flex-col p-4 rounded-xl border border-transparent text-left transition-all w-full ${
                  selectedFile?.id === res.id 
                    ? 'search-result-item--selected' 
                    : ''
                }`}
              >
                <div className="flex items-start w-full gap-3">
                  {getFileBadge(res.type, 'mt-[3px]')}
                  
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between mb-1.5">
                      <span className={`font-semibold truncate text-[14px] ${selectedFile?.id === res.id ? 'text-white' : 'text-[var(--text-primary)]'}`}>
                        {res.name}
                      </span>
                      <span className={`text-[12.5px] uppercase tracking-wider px-2 py-0.5 rounded-full font-bold shrink-0 ml-2 ${
                        selectedFile?.id === res.id 
                          ? 'search-mode-selected' 
                          : 'bg-[#ffffff0a] text-[var(--text-muted)]'
                      }`}>
                        {res.matches} {res.matches === 1 ? 'Passage' : 'Passages'}
                      </span>
                    </div>
                    
                    <div className="flex items-center text-[12.5px] text-[var(--text-muted)] truncate mb-2.5 gap-1.5 opacity-70">
                      <FolderOpen size={12} className="shrink-0" />
                      <span className="truncate">{res.path}</span>
                    </div>
                    <p className="text-[12.5px] text-[#a59eb8] line-clamp-2 leading-relaxed">
                      {res.snippetMatch?.semantic ? renderSemanticMatch(res.snippetMatch, { excerpt: true }) : highlightText(res.snippet)}
                    </p>
                  </div>
                </div>
              </motion.button>
            ))}
          </div>
          )}
        </div>

        {/* RIGHT PANE: preview */}
        <div className="flex-1 bg-[var(--bg-input)] border border-[var(--border-default)] rounded-xl overflow-hidden flex flex-col">
          {selectedFile ? (
            <>
                {/* Preview Header */}
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pt-4 px-6 mb-2">
                  <div className="flex items-center min-w-0 gap-4">
                    {getFileBadge(selectedFile.type)}
                    <div className="min-w-0">
                      <h3 className="text-white font-semibold text-[15px] truncate mb-1" title={selectedFile.name}>{selectedFile.name}</h3>
                      <p className="text-[12.5px] text-[var(--text-muted)] truncate flex items-center gap-1.5" title={selectedFile.path}>
                        <FolderOpen size={12} />
                        {selectedFile.path}
                      </p>
                    </div>
                  </div>
                  
                  <div className="flex items-center shrink-0 gap-2 pl-4">
                    <button 
                        onClick={() => handleExport([selectedFile])}
                        className="h-8 px-3 rounded-md bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/30 hover:border-emerald-500/50 text-emerald-400 hover:text-emerald-300 flex items-center justify-center gap-2 transition-colors" 
                        title="Export File Results"
                      >
                        <Download size={14} />
                        <span className="text-[12.5px] font-normal hidden lg:inline">Export</span>
                      </button>
                      <button 
                      onClick={() => copyToClipboard(selectedFile.path, 'path')}
                      className="h-8 px-3 rounded-md bg-[#ffffff05] hover:bg-[#ffffff0a] border border-[var(--border-default)] hover:border-[#8735a8]/50 text-[var(--text-muted)] hover:text-white flex items-center justify-center gap-2 transition-colors" 
                      title="Copy File Path"
                    >
                      {copiedStates['path'] ? <Check size={14} className="text-green-400" /> : <Copy size={14} />}
                      <span className="text-[12.5px] font-normal hidden lg:inline">Copy Path</span>
                    </button>
                    <button 
                      onClick={() => handleShowInExplorer(selectedFile.path)}
                      className="h-8 px-3 rounded-md bg-[#ffffff05] hover:bg-[#ffffff0a] border border-[var(--border-default)] hover:border-[#8735a8]/50 text-[var(--text-muted)] hover:text-white flex items-center justify-center gap-2 transition-colors" 
                      title="Open in Folder"
                    >
                      <Folder size={14} />
                      <span className="text-[12.5px] font-normal hidden lg:inline">Open in Folder</span>
                    </button>
                    <button 
                      onClick={() => handleOpenFile(selectedFile.path)}
                      className="h-8 px-3 rounded-md bg-[#8735a8] hover:bg-[#8735a8] text-white flex items-center justify-center gap-2 transition-colors " 
                      title="Open File"
                    >
                      <ExternalLink size={14} />
                      <span className="text-[12.5px] font-normal hidden lg:inline">Open File</span>
                    </button>
                  </div>
                </div>

                {/* Tabs */}
                <div className="search-preview-tabs flex items-center border-b border-[var(--border-default)]">
                  <button 
                    onClick={() => setRightPaneTab('matches')}
                    aria-pressed={rightPaneTab === 'matches'} className="search-preview-tab"
                  >
                    Matching passages ({selectedFile.matches})
                  </button>
                  <button 
                    onClick={() => setRightPaneTab('preview')}
                    aria-pressed={rightPaneTab === 'preview'} className="search-preview-tab"
                  >
                    Document Preview
                  </button>
                </div>

              {/* Preview Body */}
              <div className="flex-1 overflow-y-auto p-6 custom-scrollbar">
                {rightPaneTab === 'matches' ? (
                  <div className="w-full h-full">
                    <Virtuoso
                      style={{ height: '100%', width: '100%' }}
                      data={(() => {
                        const flatItems = [];
                        const grouped = getSortedMatches().reduce((acc, match) => {
                          if (!acc[match.keyword]) acc[match.keyword] = [];
                          acc[match.keyword].push(match);
                          return acc;
                        }, {});
                        
                        Object.entries(grouped).forEach(([kw, matches]) => {
                          flatItems.push({ type: 'header', keyword: kw, count: matches.length });
                          matches.forEach(m => flatItems.push({ type: 'match', data: m }));
                        });
                        return flatItems;
                      })()}
                      itemContent={(index, item) => {
                        if (item.type === 'header') {
                          return (
                            <div className="flex items-center gap-3 mb-5 mt-6 first:mt-2 bg-[var(--bg-input)] pb-1">
                              <div className="h-[1px] flex-1 bg-gradient-to-r from-[var(--border-default)] to-transparent"></div>
                              <span className="sp-kw px-3 py-1 text-[12.5px] font-bold uppercase tracking-widest rounded-full">
                                "{item.keyword}"
                              </span>
                              <span className="text-[12.5px] text-[var(--text-muted)] font-normal">
                                {item.count} {item.count === 1 ? 'passage' : 'passages'}
                              </span>
                              <div className="h-[1px] flex-1 bg-gradient-to-l from-[var(--border-default)] to-transparent"></div>
                            </div>
                          );
                        } else {
                          const match = item.data;
                          return (
                            <div className="relative group pl-5 pr-4 mb-4 cursor-pointer" role="button" tabIndex={0}
                              title={selectedFile.type === 'PDF' ? 'Show this page in the preview' : undefined}
                              onClick={() => openMatch(match)}
                              onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); openMatch(match); } }}>
                              <div className="flex items-center gap-2 mb-1.5 pl-1">
                                <span className="text-[12.5px] font-semibold text-[var(--text-muted)] tracking-wider select-none">
                                  {match.location !== undefined 
                                    ? (typeof match.location === 'number' ? `Page ${match.location}` : match.location) 
                                    : `Page ${match.page || 1}`
                                  }
                                </span>
                              </div>
                              <div className="sp-passage border-l-[2px] transition-colors pl-4 py-1">
                                <p className="text-[13px] text-[var(--text-secondary)] leading-relaxed break-words">
                                  {highlightText(match.context, match)}
                                </p>
                              </div>
                            </div>
                          );
                        }
                      }}
                    />
                  </div>
                ) : (
                  <div className="w-full h-full min-h-[400px] bg-[#1e1b2e]/30 rounded-lg border border-[#2d2a3d]/50 flex flex-col overflow-hidden relative">
                    {selectedFile.type === 'PDF' ? (pdfPreviewError ? <p role="alert" className="p-4 text-red-400 text-sm">{pdfPreviewError}</p> : !pdfPreviewUrl ? <p className="p-4 text-sm">Loading PDF preview...</p> : (
                      <>
                        {pdfHighlighted && (
                          <div className="search-preview__legend">
                            <span><i className="is-exact" />Exact</span><span><i className="is-fuzzy" />Fuzzy</span><span><i className="is-semantic" />By meaning</span>
                            <em>Opened at page {previewPage}</em>
                          </div>
                        )}
                        <iframe 
                          key={`${pdfPreviewUrl}-${previewPage}`}
                          src={`${pdfPreviewUrl}#page=${previewPage}`}
                          className="w-full flex-1 min-h-0 border-none"
                          title="PDF Preview"
                        />
                      </>
                    )) : (
                      <PreviewWorkInProgress file={selectedFile} onOpen={handleOpenFile} />
                    )}
                  </div>
                )}
              </div>
            </>
          ) : (
            <div className={`search-preview__empty flex-1 flex flex-col items-center justify-center transition-colors ${
              hasSearched && results.length === 0 && !isSearching 
                ? 'bg-red-500/5 border border-dashed border-red-500/20 m-4 rounded-xl' 
                : ''
            }`}>
              {hasSearched && results.length === 0 && !isSearching ? (
                <>
                  <div className="w-20 h-20 rounded-full bg-red-500/10 flex items-center justify-center text-red-400 mb-5">
                    <SearchIcon size={32} />
                  </div>
                  <h3 className="text-xl text-white font-normal mb-2">{searchType === 'semantic' ? 'No Relevant Matches Found' : 'No Matches Found'}</h3>
                  <p className="text-[#a59eb8] text-sm max-w-sm text-center leading-relaxed">
                    We couldn't find any documents matching <span className="text-white font-normal">"{keywords.join(', ')}"</span> in the selected target.
                  </p>
                </>
              ) : (
                isSearching && !results.length ? <div className="ui-empty sp-searching">
                  <span className="ui-empty__icon" aria-hidden="true"><SearchIcon size={24} /></span>
                  <h3>Searching your files…</h3>
                  <p>Files show up on the left as soon as they match. You can leave this page, the search keeps going.</p>
                </div> : hasSearched ? <div className="ui-empty">
                  <span className="ui-empty__icon" aria-hidden="true"><SearchIcon size={24} /></span>
                  <h3>Pick a result to preview it</h3>
                  <p>Matches are highlighted in the preview. Use ↑ and ↓ to move between results.</p>
                </div> : <div className="ui-empty">
                  <span className="ui-empty__icon" aria-hidden="true"><SearchIcon size={24} /></span>
                  <h3>Search inside your files</h3>
                  <ol className="search-steps">
                    <li><b>1</b>Choose a folder or files</li>
                    <li><b>2</b>Type keywords and press Enter after each</li>
                    <li><b>3</b>Press Search</li>
                  </ol>
                  <p>Everything is read on this computer. Nothing is uploaded.</p>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Export Progress Modal */}
      <Modal 
        isOpen={exportState.isOpen} 
        onClose={() => setExportState(prev => ({ ...prev, isOpen: false }))}
        showCloseButton={exportState.status !== 'loading'}
      >
        <div className="flex flex-col items-center justify-center py-6">
          {exportState.status === 'loading' && (
            <Loader 
              size="lg" 
              text="Crunching the numbers…" 
              subtext="Generating your customized Excel report" 
            />
          )}

          {exportState.status === 'success' && (
            <div className="flex flex-col items-center text-center animate-in fade-in zoom-in duration-300">
              <div className="w-16 h-16 rounded-full bg-green-500/20 flex items-center justify-center text-green-400 mb-4 border border-green-500/30">
                <Check size={32} />
              </div>
              <h3 className="text-xl text-white font-semibold mb-2">Export Complete!</h3>
              <p className="text-[#a59eb8] text-sm mb-6 max-w-[280px]">
                Your results have been perfectly formatted and saved to your computer.
              </p>
              
              <div className="flex gap-3 w-full">
                <button 
                  onClick={() => setExportState(prev => ({ ...prev, isOpen: false }))}
                  className="flex-1 py-2.5 rounded-lg bg-[var(--border-default)] hover:bg-[#3f3b52] text-white font-normal transition-colors"
                >
                  Close
                </button>
                <button 
                  onClick={() => handleShowInExplorer(exportState.path)}
                  className="flex-1 py-2.5 rounded-lg bg-[#8735a8] hover:bg-[#8735a8] text-white font-normal transition-colors "
                >
                  Show in Folder
                </button>
              </div>
            </div>
          )}

          {exportState.status === 'error' && (
            <div className="flex flex-col items-center text-center animate-in fade-in zoom-in duration-300">
              <div className="w-16 h-16 rounded-full bg-red-500/20 flex items-center justify-center text-red-400 mb-4 border border-red-500/30">
                <X size={32} />
              </div>
              <h3 className="text-xl text-white font-semibold mb-2">Export Failed</h3>
              <p className="text-[#a59eb8] text-sm mb-6">
                {exportState.path}
              </p>
              <button 
                onClick={() => setExportState(prev => ({ ...prev, isOpen: false }))}
                className="w-full py-2.5 rounded-lg bg-[var(--border-default)] hover:bg-[#3f3b52] text-white font-normal transition-colors"
              >
                Close
              </button>
            </div>
          )}
        </div>
      </Modal>

    </motion.div>
  );
}








