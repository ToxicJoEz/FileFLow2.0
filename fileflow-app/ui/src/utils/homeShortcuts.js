const DEFAULT_SHORTCUTS = ['search', 'history', 'dashboard', 'settings'];
const VALID_SHORTCUTS = new Set(['search', 'dashboard', 'history', 'profile', 'settings', 'functions', 'ocr', 'bulk', 'metadata']);
export function readHomeShortcuts(saved) {
  if (saved === null) return [...DEFAULT_SHORTCUTS];
  try {
    const items = JSON.parse(saved);
    if (!Array.isArray(items)) return [...DEFAULT_SHORTCUTS];
    // Older versions saved action names that only opened Settings.
    const migrated = items.map(id => id === 'reindex' || id === 'updates' ? 'settings' : id);
    return [...new Set(migrated.filter(id => VALID_SHORTCUTS.has(id)))];
  } catch { return [...DEFAULT_SHORTCUTS]; }
}
