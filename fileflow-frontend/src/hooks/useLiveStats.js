import { useEffect, useState } from 'react';
import { useAuthStore } from '../store/useAuthStore';
import { useMyStats } from '../store/useMyStats';

// Loads the shared live numbers on mount and refreshes them quietly every minute while the tab is visible.
export function useLiveStats() {
  const user = useAuthStore(state => state.user);
  const owner = user?._id || null;
  const store = useMyStats();
  const { load } = store;
  useEffect(() => {
    if (!owner) return undefined;
    load(owner);
    const timer = setInterval(() => { if (document.visibilityState === 'visible') load(owner, { force: true }); }, 60000);
    const onFocus = () => load(owner);
    window.addEventListener('focus', onFocus);
    return () => { clearInterval(timer); window.removeEventListener('focus', onFocus); };
  }, [owner, load]);
  const ready = store.owner === owner && (store.loadedAt || store.stats || store.activity);
  return { ...store, user, owner, ready: Boolean(ready), refresh: () => load(owner, { force: true }) };
}

// Re-renders every 30 s so "5 min ago" labels stay true.
export const useNow = (ms = 30000) => {
  const [, setTick] = useState(0);
  useEffect(() => { const t = setInterval(() => setTick(v => v + 1), ms); return () => clearInterval(t); }, [ms]);
};
