import { QueryClient, focusManager } from '@tanstack/react-query';
import { useAuthStore } from '../store/useAuthStore';

/*
 * One in-memory cache for the whole app (TanStack Query).
 * - A page shows what it loaded last time straight away, then checks for news in the background.
 * - Unchanged answers keep the same objects (structural sharing), so nothing re-renders.
 * - Nothing here is written to disk: closing the app empties it.
 * - Every account's data sits under a key that starts with that account's id, and the whole
 *   cache is emptied when the signed-in account changes or signs out.
 */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30 * 1000,
      gcTime: 30 * 60 * 1000,
      refetchOnWindowFocus: true,
      refetchOnReconnect: true,
      retry: 1,
    },
  },
});

// Coming back to the app window counts as a reason to re-check (TanStack only watches tab visibility,
// which a desktop window switch does not change).
focusManager.setEventListener(handleFocus => {
  const onFocus = () => handleFocus(true);
  const onBlur = () => handleFocus(false);
  const onVisibility = () => handleFocus(document.visibilityState === 'visible');
  window.addEventListener('focus', onFocus);
  window.addEventListener('blur', onBlur);
  document.addEventListener('visibilitychange', onVisibility);
  return () => { window.removeEventListener('focus', onFocus); window.removeEventListener('blur', onBlur); document.removeEventListener('visibilitychange', onVisibility); };
});

// Query keys. Account data: ['account', accountId, ...]. Public data: ['public', ...].
export const keys = {
  account: actor => ['account', actor || 'signed-out'],
  statistics: actor => ['account', actor || 'signed-out', 'statistics'],
  history: actor => ['account', actor || 'signed-out', 'history'],
  historyOverview: actor => ['account', actor || 'signed-out', 'history', 'overview'],
  historyRecent: (actor, limit) => ['account', actor || 'signed-out', 'history', 'recent', limit],
  historyHome: (actor, limit) => ['account', actor || 'signed-out', 'history', 'home', limit],
  historyEdits: actor => ['account', actor || 'signed-out', 'history', 'edits'],
  historyEdit: (actor, id) => ['account', actor || 'signed-out', 'history', 'edit', id],
  textIndex: actor => ['account', actor || 'signed-out', 'device', 'text-index'],
  semanticCache: actor => ['account', actor || 'signed-out', 'device', 'semantic-cache'],
  semanticSettings: actor => ['account', actor || 'signed-out', 'device', 'semantic-settings'],
  delivery: actor => ['account', actor || 'signed-out', 'device', 'diagnostics-delivery'],
  adminLogs: (actor, params) => ['account', actor || 'signed-out', 'admin', 'logs', params],
  adminFacets: actor => ['account', actor || 'signed-out', 'admin', 'facets'],
  adminAccountStats: (actor, target) => ['account', actor || 'signed-out', 'admin', 'account-stats', target],
  featuredPost: ['public', 'featured-post'],
};

// Signing out, signing in as someone else or deleting the account drops every account's cached
// data at once, so the next account can never be shown the previous one's numbers or history.
let lastAccount = useAuthStore.getState().user?._id || null;
useAuthStore.subscribe(state => {
  const account = state.user?._id || null;
  if (account === lastAccount) return;
  lastAccount = account;
  queryClient.cancelQueries({ queryKey: ['account'] });
  queryClient.removeQueries({ queryKey: ['account'] });
});

// A search just finished: history is written by the engine right away, the cloud totals arrive a
// little later (the diagnostics outbox sends them), so the totals are checked again shortly after.
let statsTimer = null;
export function searchFinished(actor) {
  if (!actor) return;
  queryClient.invalidateQueries({ queryKey: keys.history(actor) });
  queryClient.invalidateQueries({ queryKey: keys.textIndex(actor) });
  queryClient.invalidateQueries({ queryKey: keys.semanticCache(actor) });
  queryClient.invalidateQueries({ queryKey: keys.statistics(actor) });
  clearTimeout(statsTimer);
  statsTimer = setTimeout(() => queryClient.invalidateQueries({ queryKey: keys.statistics(actor) }), 20 * 1000);
}

// A file was opened, previewed or exported: that adds to the local history.
export function historyChanged(actor) {
  if (actor) queryClient.invalidateQueries({ queryKey: keys.history(actor) });
}
