// Accent theme: Purple (default), Green or Ocean. The colours themselves are generated at
// build time (see theme-accents.postcss.js); this only flips <html data-accent> and remembers it.
export const ACCENT_THEMES = [
  { id: 'purple', label: 'Purple', color: '#8735a8' },
  { id: 'emerald', label: 'Green', color: '#017360' },
  { id: 'ocean', label: 'Ocean', color: '#0260b9' },
];
const KEY = 'fileflow_accent_theme';

export function readAccent() {
  try {
    const value = localStorage.getItem(KEY);
    return ACCENT_THEMES.some(t => t.id === value) ? value : 'purple';
  } catch { return 'purple'; }
}

export function saveAccent(id) {
  try { localStorage.setItem(KEY, id); } catch { /* storage unavailable */ }
}

export function applyAccent(id) {
  const root = document.documentElement;
  if (!id || id === 'purple') root.removeAttribute('data-accent');
  else root.setAttribute('data-accent', id);
}

// Cross-fade the whole window into the new colours instead of snapping.
export function switchAccent(id, apply) {
  const run = () => { applyAccent(id); apply?.(); };
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  if (!reduced && typeof document.startViewTransition === 'function') document.startViewTransition(run);
  else run();
}
