import { useEffect, useRef } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { keys } from '../lib/queryClient';
import { useAuthStore } from '../store/useAuthStore';
import { getMyStatistics } from '../services/user.service';
import { getFeaturedPost } from '../services/blog.service';
import { getAccountStatistics, getAdminLogs, getLogFacets } from '../services/adminLogs.service';
import { getHistoryActivity, getHistoryEdit, getHistoryEditActivity, getHistoryEdits, getHistoryFiles, getHistorySearches, getHistoryStatus } from '../services/history.service';
import { getPy } from '../utils/pywebview';

// Cached data for each page. Each hook returns TanStack Query's result: `data` is there at once
// when this page (or another page) loaded it before, and `isFetching` is true while it is checked.

export const useActor = () => useAuthStore(state => state.user?._id || null);

// Calls a Python bridge method; an {error} answer becomes a query error, so the last good value stays shown.
const bridge = async (name, ...args) => {
  const api = await getPy();
  const result = await api[name](...args);
  if (result?.error) throw Object.assign(new Error(result.error), { bridgeMessage: result.error });
  return result;
};

// The signed-in account's cloud totals (Home and Dashboard share them).
export function useMyStatistics() {
  const actor = useActor();
  return useQuery({
    queryKey: keys.statistics(actor),
    queryFn: ({ signal }) => getMyStatistics(signal),
    enabled: Boolean(actor),
  });
}

export function useFeaturedPost() {
  return useQuery({ queryKey: keys.featuredPost, queryFn: getFeaturedPost, staleTime: 5 * 60 * 1000 });
}

// Local history is read from this PC's encrypted store through the engine. It stays in memory only,
// and is re-read every time a view opens (cheap, local), so it is never out of date.
export function useHistoryOverview() {
  const actor = useActor();
  return useQuery({
    queryKey: keys.historyOverview(actor),
    enabled: Boolean(actor),
    staleTime: 0,
    queryFn: async () => {
      const status = await getHistoryStatus();
      if (status.error) return { status: null, searches: [], files: [], runs: [], error: status.error };
      const [searches, files, activity] = await Promise.all([getHistorySearches(200), getHistoryFiles(200), getHistoryActivity(182)]);
      return { status, searches: searches.searches || [], files: files.files || [], runs: activity.runs || [],
        error: searches.error || files.error || activity.error || '' };
    },
  });
}

// PDF editing history (Editor saves, Bulk Edit runs and checks) from this PC, memory only like the search history.
export function useEditHistory() {
  const actor = useActor();
  return useQuery({
    queryKey: keys.historyEdits(actor),
    enabled: Boolean(actor),
    staleTime: 0,
    queryFn: async () => {
      const [edits, activity] = await Promise.all([getHistoryEdits(200), getHistoryEditActivity(182)]);
      return { edits: edits.edits || [], runs: activity.runs || [], error: edits.edits ? '' : (edits.error || 'History is not available.') };
    },
  });
}

// One bulk run with its full file list (each file checked on this PC), read when it is opened.
export function useEditDetail(id, enabled) {
  const actor = useActor();
  return useQuery({
    queryKey: keys.historyEdit(actor, id),
    enabled: Boolean(actor && id) && enabled,
    staleTime: 0,
    queryFn: async () => {
      const res = await getHistoryEdit(id);
      if (res.error) throw new Error(res.error);
      return res.edit;
    },
  });
}

export function useRecentSearches(limit, enabled) {
  const actor = useActor();
  return useQuery({
    queryKey: keys.historyRecent(actor, limit),
    enabled: Boolean(actor) && enabled,
    staleTime: 0,
    queryFn: async () => {
      const res = await getHistorySearches(limit);
      return { items: res.searches || [], error: res.searches ? '' : (res.error || 'History is not available.') };
    },
  });
}

// Home's "Jump back in": the latest searches and files together, read from this PC (memory only).
export function useHomeHistory(limit = 6) {
  const actor = useActor();
  return useQuery({
    queryKey: keys.historyHome(actor, limit),
    enabled: Boolean(actor),
    staleTime: 0,
    queryFn: async () => {
      const [searches, files] = await Promise.all([getHistorySearches(limit), getHistoryFiles(limit)]);
      return { searches: searches.searches || [], files: files.files || [],
        error: searches.searches ? '' : (searches.error || 'History is not available.') };
    },
  });
}

// This PC's settings and storage info (read from the engine, cheap): re-read whenever shown.
function useDeviceQuery(key, method, extra = {}) {
  const actor = useActor();
  return useQuery({ queryKey: key(actor), queryFn: () => bridge(method), staleTime: 0, retry: 0, ...extra });
}
export const useTextIndexInfo = () => useDeviceQuery(keys.textIndex, 'get_text_index_info');
export const useSemanticCacheInfo = () => useDeviceQuery(keys.semanticCache, 'get_semantic_cache_info');
export const useSemanticSettings = () => useDeviceQuery(keys.semanticSettings, 'get_semantic_settings', { refetchInterval: 5000 });
export const useDiagnosticsDelivery = () => useDeviceQuery(keys.delivery, 'get_admin_log_delivery_status', { refetchInterval: 10000 });

// Admin diagnostics. Changing a filter keeps the previous view on screen until the new one arrives.
export function useAdminLogs(view) {
  const actor = useActor();
  return useQuery({
    queryKey: keys.adminLogs(actor, view),
    queryFn: ({ signal }) => {
      const { days, ...params } = view;
      if (days) params.from = new Date(Date.now() - Number(days) * 86400000).toISOString();
      return getAdminLogs(params, signal);
    },
    enabled: Boolean(actor),
    placeholderData: keepPreviousData,
  });
}

export function useLogFacets() {
  const actor = useActor();
  return useQuery({ queryKey: keys.adminFacets(actor), queryFn: ({ signal }) => getLogFacets(signal), enabled: Boolean(actor), staleTime: 5 * 60 * 1000 });
}

export function useAdminAccountStatistics(target) {
  const actor = useActor();
  return useQuery({
    queryKey: keys.adminAccountStats(actor, target),
    queryFn: ({ signal }) => getAccountStatistics(target, signal),
    enabled: Boolean(actor && target),
  });
}

/*
 * When fresh data replaces what was on screen, the area eases back in from a slightly lower
 * opacity instead of swapping in one frame. Opacity only (compositor-friendly), and never on the
 * first paint or when the answer did not change (TanStack keeps the same object then).
 */
export function useSoftRefresh(ref, data) {
  const previous = useRef(data);
  useEffect(() => {
    const before = previous.current;
    previous.current = data;
    if (!before || !data || before === data) return;
    const node = ref.current;
    if (!node?.animate || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
    node.animate([{ opacity: 0.55 }, { opacity: 1 }], { duration: 420, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' });
  }, [ref, data]);
}
