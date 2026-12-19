// Helpers for the live dashboard numbers. Every input is a numeric total from the cloud:
// /users/me/statistics (kept forever) and /users/me/activity (daily counts for the last 90 days).
// Nothing here ever sees a search word, file name or path.

export const MODES = ['standard', 'fuzzy', 'semantic'];
export const MODE_TEXT = {
  standard: { name: 'Standard', hint: 'Exact words and phrases' },
  fuzzy: { name: 'Fuzzy', hint: 'Forgives typos and spelling variants' },
  semantic: { name: 'Semantic', hint: 'Finds passages by meaning' },
};
export const OUTCOMES = [
  ['success', 'Succeeded'], ['partial_failure', 'Some files could not be read'], ['failed', 'Failed'],
  ['cancelled', 'Cancelled'], ['interrupted', 'Interrupted'],
];
const FORMAT_NAMES = {
  pdf: 'PDF', docx: 'Word', doc: 'Word 97–2003', rtf: 'Rich text', xlsx: 'Excel', xls: 'Excel 97–2003', xlsm: 'Excel macro', xlsb: 'Excel binary',
  ods: 'OpenDocument sheet', py: 'Python', js: 'JavaScript', jsx: 'React JSX', ts: 'TypeScript', tsx: 'React TSX', java: 'Java', c: 'C', cpp: 'C++',
  cs: 'C#', go: 'Go', rs: 'Rust', php: 'PHP', rb: 'Ruby', sh: 'Shell script', css: 'CSS', csv: 'CSV', pptx: 'PowerPoint', txt: 'Text', md: 'Markdown',
  epub: 'EPUB', eml: 'Email', msg: 'Outlook email', zip: 'ZIP archive', json: 'JSON', xml: 'XML', html: 'HTML', htm: 'HTML', other: 'Other',
};
export const formatName = format => FORMAT_NAMES[format] || (format || 'other').toUpperCase();
const FORMAT_COLORS = {
  pdf: '#f0596e', docx: '#4f8ff7', doc: '#8db4ff', rtf: '#7b83ff', xlsx: '#2fbf71', xls: '#86dfa8', xlsm: '#86dfa8', xlsb: '#86dfa8', ods: '#86dfa8',
  csv: '#b8d335', pptx: '#f28c38', txt: '#b3a6cc', md: '#c58afc', eml: '#22c1c3', msg: '#22c1c3', epub: '#d9a066', zip: '#c9965a',
  py: '#e8c547', js: '#f472b6', jsx: '#f9a8d4', ts: '#38bdf8', tsx: '#7dd3fc', java: '#e07b53', c: '#94a3b8', cpp: '#a5b4fc', cs: '#a78bfa',
  go: '#5eead4', rs: '#d6a07a', php: '#818cf8', rb: '#ef6b6b', sh: '#9be36b', html: '#ff9f6b', htm: '#ff9f6b', css: '#6ec1ff', json: '#cfc36b', xml: '#9fb3c8',
};
export const formatColor = format => FORMAT_COLORS[format] || '#8a7fa0';

export const count = value => Math.round(value || 0).toLocaleString();
export const compact = value => {
  const number = value || 0;
  if (number < 10000) return count(number);
  return new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(number);
};
export const share = (part, whole) => (whole ? (part / whole) * 100 : 0);
export const percent = (part, whole) => {
  if (!whole) return '—';
  const value = (part / whole) * 100;
  return `${value > 0 && value < 1 ? '<1' : Math.round(value)}%`;
};
export const duration = value => {
  if (value == null || Number.isNaN(value)) return '—';
  if (value < 1000) return `${Math.round(value)} ms`;
  if (value < 60000) return `${(value / 1000).toFixed(value < 10000 ? 1 : 0)} s`;
  if (value < 3600000) return `${Math.floor(value / 60000)} min ${Math.round((value % 60000) / 1000)} s`;
  return `${Math.floor(value / 3600000)} h ${Math.round((value % 3600000) / 60000)} min`;
};
export const average = (sum, n) => (n ? sum / n : null);
export const shortDate = value => (value ? new Date(value).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '—');
export const relative = value => {
  if (!value) return '';
  const seconds = Math.round((Date.now() - new Date(value).getTime()) / 1000);
  if (seconds < 60) return 'just now';
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  const days = Math.floor(seconds / 86400);
  return days === 1 ? 'yesterday' : days < 30 ? `${days} days ago` : shortDate(value);
};

// Search totals turned into the numbers the pages show. Tolerates older records that lack fields.
export function digest(data) {
  const totals = data?.totals || {};
  const statuses = data?.statuses || {};
  const modes = data?.modes || {};
  const modeTotals = data?.modeTotals || {};
  const searches = totals.searches || 0;
  const finished = OUTCOMES.reduce((sum, [key]) => sum + (statuses[key] || 0), 0) || searches;
  const modeRows = MODES.map(mode => {
    const scopes = modes[mode] || {};
    const fromScopes = Object.values(scopes).reduce((sum, value) => sum + (value || 0), 0);
    const detail = modeTotals[mode] || {};
    const n = detail.searches || fromScopes;
    return {
      mode, searches: n, content: scopes.content || 0, name: scopes.name || 0,
      averageMs: average(detail.durationMs, detail.timedSearches), filesPerSearch: average(detail.filesProcessed, detail.searches),
      matchRate: detail.filesProcessed ? share(detail.filesMatched || 0, detail.filesProcessed) : null,
    };
  });
  const formats = Object.entries(data?.formats || {})
    .map(([format, value]) => ({ format, processed: value.processed || 0, matched: value.matched || 0, failed: value.failed || 0 }))
    .filter(item => item.processed > 0 || item.failed > 0)
    .sort((a, b) => b.processed - a.processed);
  return {
    searches, finished, statuses,
    successRate: finished ? share(statuses.success || 0, finished) : null,
    filesProcessed: totals.filesProcessed || 0, filesMatched: totals.filesMatched || 0, filesFailed: totals.filesFailed || 0,
    passages: totals.passages || 0,
    matchRate: totals.filesProcessed ? share(totals.filesMatched || 0, totals.filesProcessed) : null,
    averageMs: average(totals.durationMs, totals.timedSearches), totalMs: totals.durationMs || 0, timed: totals.timedSearches || 0,
    filesPerSearch: average(totals.filesProcessed, searches),
    modeRows, formats,
    trackingSince: data?.trackingSince, lastSearchAt: data?.lastSearchAt,
  };
}

// PDF editing totals (PDF Editor saves + Bulk Edit runs and checks).
export function editDigest(editing) {
  const totals = editing?.totals || {};
  const single = editing?.single || {};
  const bulk = editing?.bulk || {};
  const top = obj => Object.entries(obj || {}).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  return {
    edits: totals.edits || 0, saves: single.saves || totals.single || 0, runs: bulk.runs || totals.runs || 0, checks: bulk.checks || totals.checks || 0,
    filesChanged: totals.filesChanged || 0, filesWritten: totals.filesWritten || 0, pagesChanged: totals.pagesChanged || 0,
    matches: totals.matches || 0, itemsAdded: totals.itemsAdded || 0, itemsChanged: totals.itemsChanged || 0,
    failures: (single.failures || 0) + (bulk.failures || 0),
    averageRunMs: average(bulk.durationMs, bulk.timed), averageSaveMs: average(single.durationMs, single.timed),
    editTypes: top(editing?.editTypes), ruleTypes: top(editing?.ruleTypes), stepTypes: top(editing?.stepTypes),
    trackingSince: editing?.trackingSince, lastEditAt: editing?.lastEditAt,
  };
}

export const EDIT_TYPE_NAMES = {
  addText: 'Added text', addImage: 'Added pictures', addShape: 'Added shapes', whiteout: 'White-out', highlight: 'Highlights',
  underline: 'Underlines', strike: 'Strike-through', editText: 'Edited text', moveItem: 'Moved items', resizeItem: 'Resized items',
  restyleItem: 'Restyled items', deleteItem: 'Deleted items', rotatePages: 'Rotated pages', deletePages: 'Deleted pages',
  addPages: 'Added pages', reorderPages: 'Reordered pages',
  find: 'Find', replace: 'Replace', format: 'Restyle', move: 'Move', delete: 'Delete',
  text: 'Add text', pageNumbers: 'Page numbers', watermark: 'Watermark', stamp: 'Stamp', rotate: 'Rotate', metadata: 'Metadata',
};

// ---------- Daily activity (last 90 days, in the visitor's own time zone) ----------
const dayKey = date => {
  const y = date.getFullYear(), m = String(date.getMonth() + 1).padStart(2, '0'), d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
};

// A full run of days ending today, with zero for days that had no activity.
export function fillDays(activity, length = 90) {
  const map = new Map((activity?.days || []).map(day => [day.day, day]));
  const out = [];
  const today = new Date();
  for (let i = length - 1; i >= 0; i -= 1) {
    const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() - i);
    const key = dayKey(date);
    const row = map.get(key);
    out.push({ day: key, date, searches: row?.searches || 0, edits: row?.edits || 0, failed: row?.failed || 0 });
  }
  return out;
}

export function streaks(days) {
  const active = days.map(day => day.searches + day.edits > 0);
  let longest = 0, run = 0;
  for (const on of active) { run = on ? run + 1 : 0; longest = Math.max(longest, run); }
  // Today still counts as "kept" until it is over, so start from yesterday if today is empty.
  let current = 0;
  let i = active.length - 1;
  if (i >= 0 && !active[i]) i -= 1;
  for (; i >= 0 && active[i]; i -= 1) current += 1;
  return { current, longest, activeDays: active.filter(Boolean).length, today: Boolean(active.at(-1)) };
}

export function weekChange(days, field = 'searches') {
  const last = days.slice(-7).reduce((sum, d) => sum + d[field], 0);
  const before = days.slice(-14, -7).reduce((sum, d) => sum + d[field], 0);
  if (!before) return { last, before, change: last ? null : 0 };
  return { last, before, change: Math.round(((last - before) / before) * 100) };
}

// ---------- Achievements, worked out from the live totals (nothing extra is collected) ----------
export const RARITY = { common: 'Common', rare: 'Rare', epic: 'Epic', legendary: 'Legendary' };

const sumFormats = (formats, keys) => keys.reduce((sum, key) => sum + (formats?.[key]?.processed || 0), 0);
const modeCount = (stats, mode) => stats?.modeTotals?.[mode]?.searches
  || Object.values(stats?.modes?.[mode] || {}).reduce((sum, n) => sum + (n || 0), 0);

export const ACHIEVEMENT_GROUPS = [
  { key: 'search', title: 'Search milestones', icon: 'Search' },
  { key: 'files', title: 'File mastery', icon: 'FolderOpen' },
  { key: 'modes', title: 'Search types', icon: 'Sparkles' },
  { key: 'pdf', title: 'PDF editing', icon: 'FilePen' },
  { key: 'habit', title: 'Habits', icon: 'Flame' },
  { key: 'community', title: 'Community', icon: 'MessageSquare' },
];

// value(ctx) returns the current number; goal is what unlocks it.
export const ACHIEVEMENTS = [
  { id: 'first-search', group: 'search', icon: 'Search', title: 'First search', desc: 'Run your very first search', rarity: 'common', goal: 1, value: c => c.searches },
  { id: 'searches-100', group: 'search', icon: 'Hash', title: '100 searches', desc: 'Complete 100 searches', rarity: 'common', goal: 100, value: c => c.searches },
  { id: 'searches-500', group: 'search', icon: 'Rocket', title: '500 searches', desc: 'Complete 500 searches', rarity: 'rare', goal: 500, value: c => c.searches },
  { id: 'searches-1000', group: 'search', icon: 'Zap', title: '1,000 searches', desc: 'Complete 1,000 searches', rarity: 'rare', goal: 1000, value: c => c.searches },
  { id: 'searches-5000', group: 'search', icon: 'Target', title: '5,000 searches', desc: 'Complete 5,000 searches', rarity: 'epic', goal: 5000, value: c => c.searches },
  { id: 'searches-10000', group: 'search', icon: 'Crown', title: '10,000 searches', desc: 'The ultimate searcher', rarity: 'legendary', goal: 10000, value: c => c.searches },

  { id: 'files-1k', group: 'files', icon: 'Files', title: 'Digger', desc: 'Look through 1,000 files', rarity: 'common', goal: 1000, value: c => c.filesProcessed },
  { id: 'files-100k', group: 'files', icon: 'Archive', title: 'Archive diver', desc: 'Look through 100,000 files', rarity: 'epic', goal: 100000, value: c => c.filesProcessed },
  { id: 'found-100', group: 'files', icon: 'FileSearch', title: 'Finder', desc: 'Find results in 100 files', rarity: 'common', goal: 100, value: c => c.filesMatched },
  { id: 'pdf-100', group: 'files', icon: 'FileText', title: 'PDF master', desc: 'Search 100 PDFs', rarity: 'common', goal: 100, value: c => sumFormats(c.formats, ['pdf']) },
  { id: 'word-50', group: 'files', icon: 'FileType', title: 'Word wrangler', desc: 'Search 50 Word files', rarity: 'common', goal: 50, value: c => sumFormats(c.formats, ['docx', 'doc', 'rtf']) },
  { id: 'excel-50', group: 'files', icon: 'Sheet', title: 'Excel hunter', desc: 'Search 50 Excel files', rarity: 'common', goal: 50, value: c => sumFormats(c.formats, ['xlsx', 'xls', 'xlsm', 'xlsb', 'ods', 'csv']) },
  { id: 'types-10', group: 'files', icon: 'Layers', title: 'Format explorer', desc: 'Search 10 different file types', rarity: 'rare', goal: 10, value: c => c.formatKinds },
  { id: 'types-20', group: 'files', icon: 'Shapes', title: 'Polyglot', desc: 'Search 20 different file types', rarity: 'epic', goal: 20, value: c => c.formatKinds },

  { id: 'fuzzy', group: 'modes', icon: 'Wand2', title: 'Typo tamer', desc: 'Run a fuzzy search', rarity: 'common', goal: 1, value: c => c.fuzzy },
  { id: 'semantic', group: 'modes', icon: 'BrainCircuit', title: 'Mind reader', desc: 'Run a semantic search', rarity: 'common', goal: 1, value: c => c.semantic },
  { id: 'all-modes', group: 'modes', icon: 'Sparkles', title: 'All-rounder', desc: 'Use all three search types', rarity: 'rare', goal: 3, value: c => c.modesUsed },
  { id: 'semantic-100', group: 'modes', icon: 'Brain', title: 'Meaning seeker', desc: 'Run 100 semantic searches', rarity: 'epic', goal: 100, value: c => c.semantic },

  { id: 'first-save', group: 'pdf', icon: 'FilePen', title: 'First edit', desc: 'Save a PDF in the PDF Editor', rarity: 'common', goal: 1, value: c => c.saves },
  { id: 'first-run', group: 'pdf', icon: 'Files', title: 'Bulk beginner', desc: 'Run Bulk Edit once', rarity: 'common', goal: 1, value: c => c.runs },
  { id: 'runs-10', group: 'pdf', icon: 'Repeat', title: 'Batch regular', desc: 'Run Bulk Edit 10 times', rarity: 'rare', goal: 10, value: c => c.runs },
  { id: 'pdfs-100', group: 'pdf', icon: 'Copy', title: 'Mass editor', desc: 'Change 100 PDFs', rarity: 'rare', goal: 100, value: c => c.filesChanged },
  { id: 'pages-1000', group: 'pdf', icon: 'BookOpen', title: 'Page turner', desc: 'Change 1,000 pages', rarity: 'epic', goal: 1000, value: c => c.pagesChanged },
  { id: 'matches-10000', group: 'pdf', icon: 'Replace', title: 'Find & replace legend', desc: 'Replace 10,000 matches', rarity: 'legendary', goal: 10000, value: c => c.matches },

  { id: 'streak-3', group: 'habit', icon: 'Flame', title: 'Warming up', desc: 'Use FileFlow 3 days in a row', rarity: 'common', goal: 3, value: c => c.longest },
  { id: 'streak-7', group: 'habit', icon: 'Flame', title: 'Week streak', desc: 'Use FileFlow 7 days in a row', rarity: 'rare', goal: 7, value: c => c.longest },
  { id: 'streak-30', group: 'habit', icon: 'Flame', title: 'Month streak', desc: 'Use FileFlow 30 days in a row', rarity: 'legendary', goal: 30, value: c => c.longest },
  { id: 'active-20', group: 'habit', icon: 'CalendarCheck', title: 'Regular', desc: 'Be active on 20 days in 90', rarity: 'rare', goal: 20, value: c => c.activeDays },

  { id: 'first-topic', group: 'community', icon: 'MessageSquarePlus', title: 'Conversation starter', desc: 'Start a community thread', rarity: 'common', goal: 1, value: c => c.topics },
  { id: 'replies-10', group: 'community', icon: 'MessagesSquare', title: 'Helpful soul', desc: 'Post 10 replies', rarity: 'common', goal: 10, value: c => c.replies },
  { id: 'upvotes-25', group: 'community', icon: 'ThumbsUp', title: 'Well liked', desc: 'Receive 25 upvotes', rarity: 'rare', goal: 25, value: c => c.upvotesReceived },
  { id: 'first-vote', group: 'community', icon: 'Vote', title: 'Voice heard', desc: 'Vote on the roadmap', rarity: 'common', goal: 1, value: c => c.roadmapVotes },
  { id: 'suggestion', group: 'community', icon: 'Lightbulb', title: 'Idea maker', desc: 'Suggest a feature', rarity: 'common', goal: 1, value: c => c.suggestions },
];

export const RANKS = [
  { name: 'Beginner', at: 0 }, { name: 'Explorer', at: 4 }, { name: 'Seeker', at: 9 },
  { name: 'Master', at: 15 }, { name: 'Expert', at: 22 }, { name: 'Legend', at: ACHIEVEMENTS.length },
];

export function achievementContext(stats, activity) {
  const d = digest(stats);
  const e = editDigest(stats?.editing);
  const s = streaks(fillDays(activity));
  const community = activity?.community || {};
  const modeNumbers = { fuzzy: modeCount(stats, 'fuzzy'), semantic: modeCount(stats, 'semantic'), standard: modeCount(stats, 'standard') };
  return {
    searches: d.searches, filesProcessed: d.filesProcessed, filesMatched: d.filesMatched, formats: stats?.formats || {},
    formatKinds: d.formats.filter(f => f.format !== 'other' && f.processed > 0).length,
    ...modeNumbers, modesUsed: Object.values(modeNumbers).filter(n => n > 0).length,
    saves: e.saves, runs: e.runs, filesChanged: e.filesChanged, pagesChanged: e.pagesChanged, matches: e.matches,
    longest: s.longest, activeDays: s.activeDays,
    topics: community.topics || 0, replies: community.replies || 0, upvotesReceived: community.upvotesReceived || 0,
    roadmapVotes: community.roadmapVotes || 0, suggestions: community.suggestions || 0,
  };
}

export function evaluateAchievements(stats, activity) {
  const ctx = achievementContext(stats, activity);
  const list = ACHIEVEMENTS.map(item => {
    const value = Math.max(0, item.value(ctx) || 0);
    return { ...item, current: value, earned: value >= item.goal, progress: Math.min(100, (value / item.goal) * 100) };
  });
  const earned = list.filter(item => item.earned).length;
  let rank = RANKS[0], next = RANKS[1];
  for (let i = 0; i < RANKS.length; i += 1) if (earned >= RANKS[i].at) { rank = RANKS[i]; next = RANKS[i + 1] || null; }
  const byRarity = Object.fromEntries(Object.keys(RARITY).map(key => [key, list.filter(item => item.earned && item.rarity === key).length]));
  return { list, earned, total: list.length, rank, next, byRarity };
}
