import React, { useState, useEffect, useRef } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { getHistorySearch, fileName } from '../services/history.service';
import { motion, AnimatePresence } from 'framer-motion';
import { Virtuoso } from 'react-virtuoso';
import Dropdown from '../components/common/Dropdown';
import Modal from '../components/common/Modal';
import Loader from '../components/common/Loader';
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
  Download
} from 'lucide-react';

const pageTransitionVariants = {
  initial: { opacity: 0, y: 12 },
  animate: { opacity: 1, y: 0, transition: { duration: 0.35, ease: [0.16, 1, 0.3, 1] } },
  exit: { opacity: 0, y: -10, transition: { duration: 0.2, ease: [0.16, 1, 0.3, 1] } }
};

const DocumentTextPreview = ({ file }) => {
  const [blocks, setBlocks] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    window.pywebview.api.get_document_preview(file.path).then((res) => {
      if (res && res.blocks) {
        setBlocks(res.blocks);
      }
      setLoading(false);
    });
  }, [file.path]);

  const renderHighlightedText = (text) => {
    if (!file.allMatches || file.allMatches.length === 0) return text;
    const keywords = [...new Set(file.allMatches.map(m => m.keyword))];
    const regexStr = keywords.map(kw => kw.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
    const regex = new RegExp(`(${regexStr})`, 'gi');
    
    const parts = text.split(regex);
    return parts.map((part, i) => {
      const isMatch = keywords.some(kw => kw.toLowerCase() === part.toLowerCase());
      return isMatch ? (
        <mark key={i} className="bg-[#8735a8]/55 text-white rounded-[2px] px-[2px] ">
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
    <div className="w-full h-full p-6 overflow-y-auto custom-scrollbar bg-[#110e19]">
      <div className="max-w-3xl mx-auto space-y-4">
        {blocks.length === 0 ? (
          <p className="text-center text-[var(--text-muted)] italic mt-10">No readable text found.</p>
        ) : (
          blocks.map((block, idx) => (
            <p key={idx} className="text-[13px] text-[var(--text-secondary)] leading-relaxed break-words font-sans">
              {renderHighlightedText(block)}
            </p>
          ))
        )}
      </div>
    </div>
  );
};
  
export const FILE_TYPE_FILTERS = [
  { label: 'All Supported Files', exts: null },
  { label: 'PDF (.pdf)', exts: ['.pdf'] },
  { label: 'Word (.docx, .doc, .rtf)', exts: ['.docx', '.doc', '.rtf'] },
  { label: 'PowerPoint (.pptx)', exts: ['.pptx'] },
  { label: 'E-Book (.epub)', exts: ['.epub'] },
  { label: 'Text (.txt)', exts: ['.txt'] },
  { label: 'Excel (.xlsx, .xls, .ods)', exts: ['.xlsx', '.xls', '.xlsm', '.xlsb', '.ods'] },
  { label: 'Email (.eml, .msg)', exts: ['.eml', '.msg'] },
  { label: 'Zip archives (.zip)', exts: ['.zip'] },
  { label: 'CSV (.csv)', exts: ['.csv'] },
  { label: 'JSON (.json)', exts: ['.json'] },
  { label: 'XML (.xml)', exts: ['.xml'] },
  { label: 'Web Pages', exts: ['.html', '.htm', '.css', '.md'] },
  { label: 'Programming Files', exts: ['.py', '.js', '.jsx', '.ts', '.tsx', '.java', '.c', '.cpp', '.cs', '.go', '.rs', '.php', '.rb', '.sh'] }
];

// Shared by streamed, replaced and final results so every path keeps the semantic score.
const mapFileResult = (fileResult, id) => {
  const fileName = fileResult.file.split('\\').pop().split('/').pop();
  return {
    id,
    name: fileName,
    path: fileResult.file,
    type: fileName.split('.').pop().toUpperCase(),
    matches: fileResult.matches.length,
    score: fileResult.score,
    snippet: fileResult.matches[0].context,
    snippetMatch: fileResult.matches[0],
    allMatches: fileResult.matches
  };
};

// A meaning-based match: the sentence closest to the description (`focus`) and the
// words it shares with the description (`terms`), as character offsets into `context`.
// `excerpt` starts the text at the marked sentence, for two-line result cards.
export const renderSemanticMatch = (match, { excerpt = false } = {}) => {
  let text = String(match?.context || '');
  if (!text) return null;
  let focus = match.focus && match.focus.end > match.focus.start ? [match.focus.start, match.focus.end] : null;
  let terms = Array.isArray(match.terms) ? match.terms.filter(t => Array.isArray(t) && t[1] > t[0]) : [];
  let prefix = '';
  if (excerpt) {
    let from = focus ? focus[0] : (terms.length ? terms[0][0] : 0);
    if (!focus && from > 0) {
      // Begin a few words before the first shared word, on a word boundary.
      const back = text.lastIndexOf(' ', Math.max(0, from - 40));
      from = back > 0 ? back + 1 : 0;
    }
    if (from > 0) {
      text = text.slice(from);
      prefix = '\u2026 ';
      focus = focus && [focus[0] - from, focus[1] - from];
      terms = terms.filter(t => t[0] >= from).map(t => [t[0] - from, t[1] - from]);
    }
  }
  const cuts = new Set([0, text.length]);
  if (focus) { cuts.add(focus[0]); cuts.add(focus[1]); }
  terms.forEach(([a, b]) => { cuts.add(a); cuts.add(b); });
  const points = [...cuts].filter(n => n >= 0 && n <= text.length).sort((a, b) => a - b);
  const parts = [];
  if (prefix) parts.push(<span key="prefix">{prefix}</span>);
  for (let i = 0; i < points.length - 1; i++) {
    const [a, b] = [points[i], points[i + 1]];
    const piece = text.slice(a, b);
    const inFocus = focus && a >= focus[0] && b <= focus[1];
    const isTerm = terms.some(([ta, tb]) => a >= ta && b <= tb);
    if (!inFocus && !isTerm) { parts.push(<span key={a}>{piece}</span>); continue; }
    const cls = `search-semantic-mark${inFocus ? ' search-semantic-mark--focus' : ''}${isTerm ? ' search-semantic-mark--term' : ''}`;
    parts.push(<mark key={a} className={cls} title={inFocus ? 'Closest in meaning to your description' : 'Also in your description'}>{piece}</mark>);
  }
  return parts;
};

const decodeResultPayload = (value, isBase64) => {
  const text = isBase64 ? decodeURIComponent(escape(atob(value))) : value;
  const parsed = typeof text === 'string' ? JSON.parse(text) : text;
  return Array.isArray(parsed) ? parsed : [parsed];
};

// Failed tab rows. `reason` comes from the engine (worker.failure_reason).
export const FAILURE_LABELS = {
  scan: 'Scanned PDF, no text',
  password: 'Password protected',
  access: 'Access denied',
  missing: 'Not found',
  damaged: 'Damaged file',
  unsupported: 'Unsupported type',
  crash: 'Crashed the reader',
  unreadable: 'Could not be read',
};

export const mapFailure = (fileResult, idx) => {
  const name = fileResult.file.split('\\').pop().split('/').pop() || fileResult.file;
  return {
    id: `failed-${idx}`,
    name,
    path: fileResult.file,
    folder: Boolean(fileResult.folder),
    reason: FAILURE_LABELS[fileResult.reason] ? fileResult.reason : 'unreadable',
    message: fileResult.error,
  };
};

// The page a match sits on, when its location says one ("3", 3, "Page 3", "Pages 3-4").
export const matchPage = (match) => {
  const value = match?.location ?? match?.page;
  if (typeof value === 'number' && Number.isFinite(value)) return Math.max(1, Math.floor(value));
  const found = /^(?:pages?\s*)?(\d+)\b/i.exec(String(value ?? '').trim());
  return found ? Math.max(1, parseInt(found[1], 10)) : null;
};

// What the PDF preview should highlight: the exact text each match hit (so fuzzy
// spellings are found too) and, for meaning-based results, the passage itself.
export const previewTerms = (file) => {
  const terms = new Map();
  (file?.allMatches || []).forEach((m) => {
    if (m.semantic) {
      // The sentence closest to the description; the whole passage only when none was picked.
      const text = m.focus?.text || m.context;
      if (text) terms.set(`s:${text}`, { text, kind: 'semantic' });
      return;
    }
    const tagged = [...String(m.context || '').matchAll(/\[(FUZZY_)?HIGHLIGHT\](.*?)\[\/(?:FUZZY_)?HIGHLIGHT\]/gi)];
    tagged.forEach(([, fuzzy, text]) => {
      const kind = fuzzy ? 'fuzzy' : 'exact';
      if (text && !terms.has(`${kind}:${text.toLowerCase()}`)) terms.set(`${kind}:${text.toLowerCase()}`, { text, kind });
    });
    if (!tagged.length && m.keyword) terms.set(`exact:${m.keyword.toLowerCase()}`, { text: m.keyword, kind: 'exact' });
  });
  return [...terms.values()].slice(0, 60);
};

const isEditable = (element) => {
  if (!element) return false;
  const tag = element.tagName;
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || element.isContentEditable;
};

const keepSelection = (mapped) => (prev) => (prev && mapped.find(r => r.path === prev.path)) || mapped[0] || null;

// Which file-type choices in the dropdown reproduce a saved list of extensions.
export const filtersForExtensions = (extensions) => {
  if (!Array.isArray(extensions) || extensions.length === 0) return [0];
  const saved = new Set(extensions.map(ext => String(ext).toLowerCase()));
  const picked = FILE_TYPE_FILTERS.map((filter, idx) => idx).filter(idx => idx > 0 && FILE_TYPE_FILTERS[idx].exts.every(ext => saved.has(ext)));
  return picked.length ? picked : [0];
};

// Lives in AppLayout (see SearchEngineContext), so a running search keeps going and its
// results stay when the user opens another page. `active` is true on the search page only:
// shortcuts, URL syncing and history loading only act there.
export function useSearchEngine({ active = true } = {}) {
  const [searchParams, setSearchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const activeRef = useRef(active);
  activeRef.current = active;
  
  // Keyword pills state
  const [keywords, setKeywords] = useState(() => {
    const q = searchParams.get('q');
    return q ? q.split(',').filter(Boolean) : [];
  });
  
  // The current text in the input box
  const [query, setQuery] = useState('');
  
  // Advanced Toggles
  const [isCaseSensitive, setIsCaseSensitive] = useState(false);
  const [isWholeWord, setIsWholeWord] = useState(false);
  const [searchType, setSearchType] = useState('standard');
  const [semanticLimit, setSemanticLimit] = useState(20);
  const [matchAll, setMatchAll] = useState(false); // false = ANY, true = ALL
  const [showExclude, setShowExclude] = useState(false);
  const [excludeKeywords, setExcludeKeywords] = useState([]);
  const [excludeQuery, setExcludeQuery] = useState('');
  const [fuzzyTolerance, setFuzzyTolerance] = useState(2); // 1=Strict, 2=Normal, 3=Loose
  
  // Target folder/files from PyWebView
  const [targetPaths, setTargetPaths] = useState([]);
  
  const [results, setResults] = useState([]);
  const [failures, setFailures] = useState([]);
  const [leftPaneTab, setLeftPaneTab] = useState('results'); // 'results' | 'failed'
  const [selectedFile, setSelectedFile] = useState(null);
  const [previewPage, setPreviewPage] = useState(1);
  const [isDraggingFiles, setIsDraggingFiles] = useState(false);
  const [dropNotice, setDropNotice] = useState('');
  const [showShortcuts, setShowShortcuts] = useState(false);
  const [selectedFilterIdx, setSelectedFilterIdx] = useState([0]);
  
  const [isSearching, setIsSearching] = useState(false);
  const [searchProgress, setSearchProgress] = useState(0);
  const [semanticProgress,setSemanticProgress] = useState(null);
  useEffect(()=>{
    if(!isSearching || searchType!=='semantic')return;
    let active=true,pending=false;
    const poll=async()=>{
      if(pending)return;pending=true;
      try{const value=await window.pywebview?.api?.get_semantic_progress?.();if(active)setSemanticProgress(value||null);}catch{}finally{pending=false;}
    };
    setSemanticProgress(null);poll();const timer=setInterval(poll,750);
    return()=>{active=false;clearInterval(timer);};
  },[isSearching,searchType]);
  const [hasSearched, setHasSearched] = useState(false);
  const [latency, setLatency] = useState(0);
  const [errorMsg, setErrorMsg] = useState('');
  const [sortOption, setSortOption] = useState('matches');
  const [copiedStates, setCopiedStates] = useState({});
  const [rightPaneTab, setRightPaneTab] = useState('matches');
  const [dateFilter, setDateFilter] = useState('any');
  const [sizeFilter, setSizeFilter] = useState('any');
  const [searchScope, setSearchScope] = useState('content');
  const [exportState, setExportState] = useState({ isOpen: false, status: 'idle', path: '' });
  
  const inputRef = useRef(null);
  const searchActiveRef = useRef(false);
  const searchIdRef = useRef(null);
  const searchBusyRef = useRef(false);

  // Reset tab to matches when selecting a new file; PDFs preview at their first matching page.
  useEffect(() => {
    setRightPaneTab('matches');
    const pages = (selectedFile?.allMatches || []).map(matchPage).filter(Boolean);
    setPreviewPage(pages.length ? Math.min(...pages) : 1);
  }, [selectedFile?.path]);

  // Show a match in the Document Preview tab (PDFs jump to its page).
  const showMatchInPreview = (match) => {
    const page = matchPage(match);
    if (page) setPreviewPage(page);
    setRightPaneTab('preview');
  };

  // Files or folders dropped anywhere on the window become the search target.
  // main.py reads their full paths and calls window.__fileflowDrop.
  const searchingRef = useRef(false);
  searchingRef.current = isSearching;
  useEffect(() => {
    window.__fileflowDrop = ({ paths = [], error } = {}) => {
      setIsDraggingFiles(false);
      // Another screen (Bulk Edit) can take dropped files while it is open.
      if (typeof window.__fileflowDropTarget === 'function') { window.__fileflowDropTarget({ paths, error }); return; }
      if (error) { setErrorMsg(error); return; }
      if (!paths.length) return;
      if (searchingRef.current) { setErrorMsg('Wait for the current search to finish, then drop the files again.'); return; }
      setTargetPaths(paths);
      if (!activeRef.current) navigate('/functions/search');
      setErrorMsg('');
      const label = paths.length === 1 ? paths[0].split('\\').pop().split('/').pop() || paths[0] : `${paths.length} items`;
      setDropNotice(`Ready to search ${label}. Press Search or Ctrl+Enter.`);
      inputRef.current?.focus();
    };
    if (typeof document === 'undefined') return () => { delete window.__fileflowDrop; };
    let depth = 0;
    const hasFiles = (event) => Array.from(event.dataTransfer?.types || []).includes('Files');
    const enter = (event) => { if (hasFiles(event)) { depth += 1; setIsDraggingFiles(true); } };
    const leave = (event) => { if (hasFiles(event)) { depth = Math.max(0, depth - 1); if (!depth) setIsDraggingFiles(false); } };
    const drop = () => { depth = 0; setIsDraggingFiles(false); };
    document.addEventListener('dragenter', enter);
    document.addEventListener('dragleave', leave);
    document.addEventListener('drop', drop);
    return () => {
      delete window.__fileflowDrop;
      document.removeEventListener('dragenter', enter);
      document.removeEventListener('dragleave', leave);
      document.removeEventListener('drop', drop);
    };
  }, []);

  useEffect(() => {
    if (!dropNotice) return undefined;
    const timer = setTimeout(() => setDropNotice(''), 6000);
    return () => clearTimeout(timer);
  }, [dropNotice]);

  useEffect(() => {
    window.updateSearchProgress = (percent, searchId) => {
      if (searchActiveRef.current && searchId === searchIdRef.current) setSearchProgress(percent);
    };
    
    window.addSearchResult = (fileResultStr, isBase64 = false, searchId) => {
      if (!searchActiveRef.current || searchId !== searchIdRef.current) return;
      try {
        const parsedData = decodeResultPayload(fileResultStr, isBase64);
        const newMappedResults = parsedData
          .filter(fileResult => fileResult.matches && fileResult.matches.length > 0)
          .map(fileResult => mapFileResult(fileResult, Math.random().toString(36).substr(2, 9)));
        
        if (newMappedResults.length > 0) {
          setResults(prev => {
            const newResults = [...prev, ...newMappedResults];
            newResults.sort((a, b) => searchType === 'semantic' ? (b.score || 0) - (a.score || 0) : b.matches - a.matches);
            return newResults;
          });
          setSelectedFile(prev => prev ? prev : newMappedResults[0]);
        }
      } catch(e) { console.error('Failed to parse streaming result', e); }
    };
    
    // Semantic search sends its best passages so far; each update replaces the list.
    window.replaceSearchResults = (payload, searchId) => {
      if (!searchActiveRef.current || searchId !== searchIdRef.current) return;
      try {
        const mapped = decodeResultPayload(payload, true)
          .filter(fileResult => fileResult.matches && fileResult.matches.length > 0)
          .map((fileResult, idx) => mapFileResult(fileResult, `live-${idx}`));
        setResults(mapped);
        setSelectedFile(keepSelection(mapped));
      } catch(e) { console.error('Failed to parse partial results', e); }
    };

    window.clearSearchResults = () => {
      setResults([]);
      setSelectedFile(null);
    };
    
    return () => {
      searchActiveRef.current = false;
      window.pywebview?.api?.cancel_search().catch(() => {});
      delete window.updateSearchProgress;
      delete window.addSearchResult;
      delete window.replaceSearchResults;
      delete window.clearSearchResults;
    };
  }, []);

  // Sync keywords to URL (search page only; elsewhere it would rewrite another page's URL)
  useEffect(() => {
    if (!active) return;
    if (keywords.length > 0) {
      setSearchParams({ q: keywords.join(',') });
    } else {
      setSearchParams({});
    }
  }, [keywords, setSearchParams, active]);

  const handleSelectFolder = async () => {
    if (window.pywebview && window.pywebview.api) {
      try {
        const folder = await window.pywebview.api.select_folder();
        if (folder?.error) setErrorMsg(folder.error);
        else if (typeof folder === 'string' && folder) setTargetPaths([folder]);
      } catch (err) { setErrorMsg(String(err)); }
    }
  };

  const handleSelectFiles = async () => {
    if (window.pywebview && window.pywebview.api) {
      try {
        const files = await window.pywebview.api.select_files();
        if (files?.error) setErrorMsg(files.error);
        else if (Array.isArray(files)) setTargetPaths(files);
      } catch (err) { setErrorMsg(String(err)); }
    }
  };

  const addKeyword = (kw) => {
    const trimmed = kw.trim();
    if (trimmed && !keywords.includes(trimmed)) {
      setKeywords([...keywords, trimmed]);
    }
    setQuery('');
  };

  const removeKeyword = (idxToRemove) => {
    setKeywords(keywords.filter((_, idx) => idx !== idxToRemove));
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      if (query.trim()) {
        addKeyword(query);
      }
    } else if (e.key === ',') {
      e.preventDefault();
      addKeyword(query);
    } else if (e.key === 'Backspace' && query === '' && keywords.length > 0) {
      e.preventDefault();
      removeKeyword(keywords.length - 1);
    }
  };

  const handleBlur = () => {
    if (query.trim()) {
      addKeyword(query);
    }
  };

  const handleExport = async (specificFiles = null) => {
    const dataToExport = specificFiles || results;
    if (!dataToExport || dataToExport.length === 0) return;
    try {
      // Create dynamic customized filename
      const totalMatches = dataToExport.reduce((acc, curr) => acc + curr.matches, 0);
      let fileTypeLabel = 'Files';
      if (selectedFilterIdx.includes(0)) fileTypeLabel = 'All';
      else if (selectedFilterIdx.length === 1) fileTypeLabel = FILE_TYPE_FILTERS[selectedFilterIdx[0]].label.split(' ')[0].replace(/[^a-zA-Z0-9]/g, '');
      else fileTypeLabel = 'Multi'; 
      const typeStr = fileTypeLabel === 'All' ? 'All_Files' : fileTypeLabel;
      const date = new Date();
      const dateStr = `${(date.getMonth()+1).toString().padStart(2, '0')}-${date.getDate().toString().padStart(2, '0')}-${date.getFullYear()}`;
      
      const dynamicName = specificFiles && specificFiles.length === 1 
        ? `FileFlow_1_File_${totalMatches}_Matches_${dateStr}.xlsx`
        : `FileFlow_${totalMatches}_Matches_${typeStr}_${dateStr}.xlsx`;

      // 1. Ask Python for a save path (Native Dialog)
      const savePath = await window.pywebview.api.select_export_path(dynamicName);
      
      // If user cancelled the dialog, do nothing
      if (!savePath) return;

      // 2. Open Modal in Loading State
      setExportState({ isOpen: true, status: 'loading', path: savePath });

      // 3. Ask Python to generate the file
      // Adding a tiny artificial delay just so the loader animation is visible and smooth
      await new Promise(resolve => setTimeout(resolve, 800));
      const res = await window.pywebview.api.generate_excel(savePath, dataToExport);
      
      if (res && res.error) {
        setExportState({ isOpen: true, status: 'error', path: res.error });
        if (res.traceback) console.error("Python Traceback:\n", res.traceback);
      } else {
        setExportState({ isOpen: true, status: 'success', path: savePath });
      }
    } catch (err) {
      console.error(err);
      setExportState({ isOpen: true, status: 'error', path: 'Unexpected error occurred' });
    }
  };

  const handleClear = () => {
    searchActiveRef.current = false;
    setResults([]);
    setFailures([]);
    setLeftPaneTab('results');
    setSearchProgress(0);
    setErrorMsg('');
    setKeywords([]);
    setExcludeKeywords([]);
    setExcludeQuery('');
    setQuery('');
    setSelectedFile(null);
    setHasSearched(false);
    if (window.pywebview && window.pywebview.api && window.pywebview.api.cancel_search) {
      window.pywebview.api.cancel_search();
    }
  };

  const handleCancelSearch = async () => {
    if (window.pywebview && window.pywebview.api) {
      await window.pywebview.api.cancel_search();
    }
  };

  const handleCopy = (text, id) => {
    navigator.clipboard.writeText(text);
    setCopiedStates(prev => ({ ...prev, [id]: true }));
    setTimeout(() => {
      setCopiedStates(prev => ({ ...prev, [id]: false }));
    }, 2000);
  };

  const handleOpenFile = async (path) => {
    if (window.pywebview && window.pywebview.api) {
      try {
        const res = await window.pywebview.api.open_file(path);
        if (res?.error) setErrorMsg(res.error);
      } catch (err) { setErrorMsg(String(err)); }
    }
  };

  const handleShowInExplorer = async (path) => {
    if (window.pywebview && window.pywebview.api) {
      try {
        const res = await window.pywebview.api.show_in_explorer(path);
        if (res?.error) setErrorMsg(res.error);
      } catch (err) { setErrorMsg(String(err)); }
    }
  };

  const executeSearch = async () => {
    if (searchBusyRef.current) return;
    // If there's text in the input that hasn't been pillified yet, add it
    let finalKeywords = [...keywords];
    if (query.trim()) {
      const trimmed = query.trim();
      if (!finalKeywords.includes(trimmed)) {
        finalKeywords.push(trimmed);
        setKeywords(finalKeywords);
      }
      setQuery('');
    }

    let finalExcludeKeywords = [...excludeKeywords];
    if (showExclude && excludeQuery.trim()) {
      const trimmed = excludeQuery.trim();
      if (!finalExcludeKeywords.includes(trimmed)) {
        finalExcludeKeywords.push(trimmed);
        setExcludeKeywords(finalExcludeKeywords);
      }
      setExcludeQuery('');
    }

    if (finalKeywords.length === 0) {
      setResults([]);
      return;
    }
    
    if (targetPaths.length === 0) {
      setErrorMsg("Please select a target folder or files first.");
      return;
    }
    
    searchIdRef.current = `${Date.now()}-${Math.random()}`;
    searchBusyRef.current = true;
    searchActiveRef.current = true;
    setErrorMsg('');
    setDropNotice('');
    setFailures([]);
    setLeftPaneTab('results');
    setIsSearching(true);
    setSearchProgress(0);
    setHasSearched(true);
    if (window.clearSearchResults) {
      window.clearSearchResults();
    }
    const startTime = performance.now();
    
    try {
      if (window.pywebview && window.pywebview.api) {
        let exts = [];
        let hasAll = false;
        for (let idx of selectedFilterIdx) {
          if (FILE_TYPE_FILTERS[idx].exts === null) {
            hasAll = true;
            break;
          }
          exts.push(...FILE_TYPE_FILTERS[idx].exts);
        }
        if (hasAll || exts.length === 0) exts = null;
        
        const options = {
          case_sensitive: searchType === 'semantic' ? false : isCaseSensitive,
          whole_word: searchType === 'semantic' ? false : isWholeWord,
          search_type: searchType,
          semantic_limit: semanticLimit,
          match_all: searchType === 'semantic' ? false : matchAll,
          exclude_keywords: searchType !== 'semantic' && showExclude ? finalExcludeKeywords : [],
          fuzzy_tolerance: fuzzyTolerance,
          date_filter: dateFilter,
          size_filter: sizeFilter,
          search_scope: searchType === 'semantic' ? 'content' : searchScope,
          skip_junk: (() => { try { return localStorage.getItem('fileflow_skip_junk') !== 'false'; } catch { return true; } })()
        };
        
        const response = await window.pywebview.api.run_search(targetPaths, finalKeywords, exts, options, searchIdRef.current);
        if (!searchActiveRef.current) return;
        if (response.diagnostics_warning) setErrorMsg(response.diagnostics_warning);
        const endTime = performance.now();
        setLatency(Math.round(endTime - startTime));
        
        if (response.error) {
          setErrorMsg(response.error);
        } else if (response.files) {
          const failed = response.files.filter(f => f.error);
          if (response.cancelled) setErrorMsg('Search cancelled. Showing any results found before cancellation.');
          if (failed.length) {
            // Unreadable folders and files go to the Failed tab; the rest of the search still ran.
            setFailures(failed.map(mapFailure));
            const folders = failed.filter(f => f.folder).length;
            const files = failed.length - folders;
            const parts = [files && `${files} file${files === 1 ? '' : 's'}`, folders && `${folders} folder${folders === 1 ? '' : 's'}`].filter(Boolean).join(' and ');
            const first = failed[0];
            const firstName = first.file.split('\\').pop().split('/').pop() || first.file;
            setErrorMsg(`${parts} could not be read and ${failed.length === 1 ? 'was' : 'were'} skipped; everything else was searched. See the Failed tab for why (first: ${firstName}: ${first.error}).`);
          }
          if (searchType === 'semantic' && !response.cancelled) {
            // The final ranking supersedes partial results streamed during preparation.
            const finalResults = response.files
              .filter(f => f.matches && f.matches.length > 0)
              .map((f, idx) => mapFileResult(f, 'final-' + idx))
              .sort((a, b) => (b.score || 0) - (a.score || 0));
            setResults(finalResults);
            setSelectedFile(keepSelection(finalResults));
          } else
          // Map final results just in case some are missed, but mainly rely on streaming
          setResults(prevResults => {
            const existingPaths = new Set(prevResults.map(r => r.path));
            let newResults = [...prevResults];
            
            response.files.forEach((f, idx) => {
              if (f.matches && f.matches.length > 0 && !existingPaths.has(f.file)) {
                newResults.push(mapFileResult(f, 'final-' + idx));
              }
            });
            
              newResults.sort((a, b) => searchType === 'semantic' ? (b.score || 0) - (a.score || 0) : b.matches - a.matches);
              if (newResults.length > 0) {
                setSelectedFile(prev => prev || newResults[0]);
              }
              return newResults;
            });
          }
        } else {
          // Fallback for web mode
          setTimeout(() => {
            setResults([
              {
                id: 1,
                name: 'Dummy_Web_Mode.pdf',
                type: 'PDF',
                path: 'C:\\Fake\\Path',
                matches: 1,
                snippet: '... [HIGHLIGHT]test[/HIGHLIGHT] ...',
                allMatches: [{
                  keyword: 'test',
                  page: 1,
                  context: '... [HIGHLIGHT]test[/HIGHLIGHT] ...'
                }]
              }
            ]);
            setIsSearching(false);
            setLatency(Math.round(performance.now() - startTime));
          }, 500);
          return;
        }
      } catch (err) {
        if (searchActiveRef.current) setErrorMsg(err.toString());
      } finally {
        searchActiveRef.current = false;
        searchBusyRef.current = false;
        setIsSearching(false);
      }
  };

  // Helper to sort left pane results
  const getSortedResults = () => {
    return [...results].sort((a, b) => {
      if (sortOption === 'matches') return searchType === 'semantic' ? (b.score || 0) - (a.score || 0) : b.matches - a.matches;
      if (sortOption === 'type') {
        if (a.type === b.type) return b.matches - a.matches;
        return a.type.localeCompare(b.type);
      }
      if (sortOption === 'name') return a.name.localeCompare(b.name);
      return 0;
    });
  };

  // Helper to group and sort right pane matches
  const getSortedMatches = () => {
    if (!selectedFile || !selectedFile.allMatches) return [];
    return [...selectedFile.allMatches].sort((a, b) => {
      if (searchType === 'semantic') return (b.score || 0) - (a.score || 0);
      const kwCmp = a.keyword.localeCompare(b.keyword);
      if (kwCmp !== 0) return kwCmp;
      return (a.page || 0) - (b.page || 0);
    });
  };

  // Typography badge component for file types
  const getFileBadge = (type, extraClass = "") => {
    let colorClass = "text-gray-400";
    let text = "FILE.";
    
    if (type === 'PDF') { colorClass = "text-red-400"; text = "PDF."; }
    else if (type === 'DOCX' || type === 'DOC' || type === 'RTF') { colorClass = "text-blue-400"; text = type === 'RTF' ? "RTF." : "DOC."; }
    else if (['XLSX', 'XLS', 'XLSM', 'XLSB', 'ODS', 'CSV'].includes(type)) { 
      colorClass = "text-green-400"; 
      text = type === 'CSV' ? "CSV." : type === 'ODS' ? "ODS." : "XLS."; 
    }
    else if (type === 'EML' || type === 'MSG') { colorClass = "text-amber-300"; text = "MAIL."; }
    else if (type === 'ZIP') { colorClass = "text-slate-300"; text = "ZIP."; }

    return (
      <span className={`font-black text-[13px] tracking-wider w-11 shrink-0 ${colorClass} ${extraClass}`}>
        {text}
      </span>
    );
  };

  const highlightText = (text, match) => {
    if (match?.semantic) return renderSemanticMatch(match);
    if (!text) return null;
    const parts = text.split(/(\[(?:FUZZY_)?HIGHLIGHT\].*?\[\/(?:FUZZY_)?HIGHLIGHT\])/gi);
    return parts.map((part, i) => {
      const upperPart = part.toUpperCase();
      if (upperPart.startsWith('[HIGHLIGHT]') && upperPart.endsWith('[/HIGHLIGHT]')) {
        const matchText = part.slice(11, -12);
        return (
          <mark key={i} className="bg-[#8735a8]/55 text-white font-semibold px-1 rounded ">
            {matchText}
          </mark>
        );
      }
      if (upperPart.startsWith('[FUZZY_HIGHLIGHT]') && upperPart.endsWith('[/FUZZY_HIGHLIGHT]')) {
        const matchText = part.slice(17, -18);
        return (
          <mark key={i} className="bg-amber-500/40 text-white font-semibold px-1 rounded border border-amber-500/50 " title="Fuzzy Match">
            {matchText}
          </mark>
        );
      }
      return <span key={i}>{part}</span>;
    });
  };

  const copyToClipboard = async (text, id) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedStates(prev => ({ ...prev, [id]: true }));
      setTimeout(() => {
        setCopiedStates(prev => ({ ...prev, [id]: false }));
      }, 2000);
    } catch (err) {
      console.error('Failed to copy', err);
    }
  };

  // Keyboard shortcuts for the search screen (listed in SEARCH_SHORTCUTS).
  const shortcutsRef = useRef(null);
  shortcutsRef.current = (e) => {
    if (!activeRef.current) return;
    const mod = e.ctrlKey || e.metaKey;
    const key = e.key || '';
    const lower = key.toLowerCase();
    const inField = isEditable(e.target);
    const inEmptyKeywordBox = e.target === inputRef.current && query === '';
    if (key === 'Escape') {
      if (showShortcuts) setShowShortcuts(false);
      else if (isSearching) { e.preventDefault(); handleCancelSearch(); }
      return;
    }
    if (mod && key === 'Enter') { e.preventDefault(); executeSearch(); return; }
    if (mod && !e.shiftKey && lower === 'f') { e.preventDefault(); inputRef.current?.focus(); return; }
    if (mod && !e.shiftKey && lower === 'e') { if (results.length) { e.preventDefault(); handleExport(); } return; }
    if (mod && e.shiftKey && lower === 'c') { if (selectedFile) { e.preventDefault(); copyToClipboard(selectedFile.path, 'path'); } return; }
    if (mod && e.shiftKey && lower === 'e') { if (selectedFile) { e.preventDefault(); handleShowInExplorer(selectedFile.path); } return; }
    if (mod || e.altKey) return;
    if (key === 'ArrowDown' || key === 'ArrowUp') {
      if (inField && !inEmptyKeywordBox) return;
      const list = getSortedResults();
      if (!list.length || leftPaneTab !== 'results') return;
      e.preventDefault();
      const idx = list.findIndex(r => r.id === selectedFile?.id);
      const next = idx < 0 ? 0 : key === 'ArrowDown' ? Math.min(list.length - 1, idx + 1) : Math.max(0, idx - 1);
      setSelectedFile(list[next]);
      return;
    }
    if (inField) return;
    if (key === '?') { e.preventDefault(); setShowShortcuts(v => !v); return; }
    if ((key === 'ArrowRight' || key === 'ArrowLeft') && selectedFile) { e.preventDefault(); setRightPaneTab(key === 'ArrowRight' ? 'preview' : 'matches'); return; }
    if (key === 'Enter' && selectedFile) { e.preventDefault(); handleOpenFile(selectedFile.path); }
  };
  useEffect(() => {
    if (typeof document === 'undefined') return undefined;
    const onKey = (e) => shortcutsRef.current?.(e);
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);

  // Load a search from this account's local history: same words, folders/files, file types
  // and options. With run=true it searches straight away; otherwise the user edits first.
  const [runRequest, setRunRequest] = useState(0);
  const applyHistory = (entry, { run = false } = {}) => {
    if (!entry || isSearching) return;
    const options = entry.options || {};
    const states = entry.pathStates || {};
    const kept = (entry.paths || []).filter(path => states[path] !== 'missing');
    const missing = (entry.paths || []).filter(path => states[path] === 'missing');
    searchActiveRef.current = false;
    setResults([]); setFailures([]); setSelectedFile(null); setHasSearched(false); setLeftPaneTab('results');
    setQuery(''); setExcludeQuery('');
    setKeywords([...(entry.keywords || [])]);
    setTargetPaths(kept);
    setSelectedFilterIdx(filtersForExtensions(entry.extensions));
    setSearchType(['standard', 'fuzzy', 'semantic'].includes(options.search_type) ? options.search_type : 'standard');
    setIsCaseSensitive(Boolean(options.case_sensitive));
    setIsWholeWord(Boolean(options.whole_word));
    setMatchAll(Boolean(options.match_all));
    setExcludeKeywords([...(options.exclude_keywords || [])]);
    setShowExclude(Boolean(options.exclude_keywords?.length));
    setFuzzyTolerance([1, 2, 3].includes(options.fuzzy_tolerance) ? options.fuzzy_tolerance : 2);
    if (options.semantic_limit) setSemanticLimit(options.semantic_limit);
    setDateFilter(options.date_filter || 'any');
    setSizeFilter(options.size_filter || 'any');
    setSearchScope(options.search_scope === 'name' ? 'name' : 'content');
    if (!kept.length) {
      setErrorMsg(`${missing.length === 1 ? `"${fileName(missing[0])}" is` : 'The folders and files of this search are'} no longer on this PC. Pick a folder or files, then press Search.`);
      setDropNotice('');
      return;
    }
    setErrorMsg('');
    const note = missing.length ? ` ${missing.length} ${missing.length === 1 ? 'item was' : 'items were'} left out because ${missing.length === 1 ? 'it is' : 'they are'} no longer on this PC.` : '';
    if (run) {
      setDropNotice(`Running your earlier search again.${note}`);
      setRunRequest(value => value + 1);
    } else {
      setDropNotice(`Loaded your earlier search. Change anything you like, then press Search.${note}`);
      inputRef.current?.focus();
    }
  };
  useEffect(() => { if (runRequest) executeSearch(); }, [runRequest]); // eslint-disable-line react-hooks/exhaustive-deps

  // Home's search box: fresh words and search type with the default options. `paths` replaces
  // where to look; the search starts at once when there is somewhere to look.
  const startQuickSearch = (words, mode = 'standard', paths = null) => {
    const clean = [...new Set((words || []).map(word => String(word).trim()).filter(Boolean))];
    if (!clean.length || isSearching) return false;
    const where = paths && paths.length ? paths : targetPaths;
    searchActiveRef.current = false;
    setResults([]); setFailures([]); setSelectedFile(null); setHasSearched(false); setLeftPaneTab('results');
    setQuery(''); setExcludeQuery(''); setExcludeKeywords([]); setShowExclude(false);
    setKeywords(clean);
    setSearchType(['standard', 'fuzzy', 'semantic'].includes(mode) ? mode : 'standard');
    if (paths && paths.length) setTargetPaths(paths);
    setErrorMsg('');
    if (!where.length) {
      setDropNotice('Pick a folder or files to search in, then press Search.');
      return false;
    }
    setDropNotice('');
    setRunRequest(value => value + 1);
    return true;
  };

  // Opening the search page from the Dashboard history: /functions/search with state {historyId, run}.
  useEffect(() => {
    const { historyId, run } = location.state || {};
    if (!historyId || !active) return;
    navigate(location.pathname + location.search, { replace: true, state: null });
    getHistorySearch(historyId).then(res => {
      if (res?.search) applyHistory(res.search, { run: Boolean(run) });
      else setErrorMsg(res?.error || 'That search is no longer in your history.');
    });
  }, [location.state, active]); // eslint-disable-line react-hooks/exhaustive-deps

  return {
    applyHistory,
    startQuickSearch,
    handleShortcut: (e) => shortcutsRef.current?.(e),
    failures, leftPaneTab, setLeftPaneTab, previewPage, setPreviewPage, showMatchInPreview,
    isDraggingFiles, dropNotice, setDropNotice, showShortcuts, setShowShortcuts,
    keywords, setKeywords,
    query, setQuery,
    isCaseSensitive, setIsCaseSensitive,
    isWholeWord, setIsWholeWord,
    searchType, setSearchType, semanticLimit, setSemanticLimit, semanticProgress,
    matchAll, setMatchAll,
    showExclude, setShowExclude,
    excludeKeywords, setExcludeKeywords,
    excludeQuery, setExcludeQuery,
    fuzzyTolerance, setFuzzyTolerance,
    targetPaths, setTargetPaths,
    results, setResults,
    selectedFile, setSelectedFile,
    selectedFilterIdx, setSelectedFilterIdx,
    isSearching, setIsSearching,
    searchProgress, setSearchProgress,
    hasSearched, setHasSearched,
    latency, setLatency,
    errorMsg, setErrorMsg,
    sortOption, setSortOption,
    copiedStates, setCopiedStates,
    rightPaneTab, setRightPaneTab,
    exportState, setExportState, dateFilter, setDateFilter, sizeFilter, setSizeFilter, searchScope, setSearchScope, inputRef,
    handleExport,
    addKeyword,
    removeKeyword,
    handleKeyDown,
    handleBlur,
    handleSelectFolder,
    handleSelectFiles,
    handleOpenFile,
    handleShowInExplorer,
    handleCancelSearch,
    handleClear,
    executeSearch,
    copyToClipboard,
    getSortedResults,
    getSortedMatches,
    getFileBadge,
    highlightText
  };
}

