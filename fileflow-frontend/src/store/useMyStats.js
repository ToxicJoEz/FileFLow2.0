import { create } from 'zustand';
import { getMyActivity, getMyStatistics } from '../services/stats.service';

// One shared copy of the signed-in user's live numbers for Dashboard, Profile and Achievements.
// Pages show the last copy at once and refresh it quietly; it is wiped when the account changes.
const FRESH_MS = 60 * 1000;

export const useMyStats = create((set, get) => ({
  owner: null,
  stats: null,
  activity: null,
  loading: false,
  statsError: '',
  activityError: '',
  loadedAt: null,

  load: async (owner, { force = false } = {}) => {
    if (!owner) return;
    const state = get();
    if (state.owner !== owner) set({ owner, stats: null, activity: null, loadedAt: null, statsError: '', activityError: '' });
    else if (!force && (state.loading || (state.loadedAt && Date.now() - state.loadedAt < FRESH_MS))) return;
    set({ loading: true });
    const [stats, activity] = await Promise.allSettled([getMyStatistics(), getMyActivity()]);
    if (get().owner !== owner) return; // account switched while loading
    const message = result => result.status === 'rejected'
      ? (result.reason?.response?.status === 404 ? 'not-available' : 'We couldn\'t load this. Check your connection and try again.') : '';
    set(prev => ({
      loading: false,
      loadedAt: Date.now(),
      stats: stats.status === 'fulfilled' ? (stats.value?.data ?? null) : prev.stats,
      activity: activity.status === 'fulfilled' ? (activity.value?.data ?? null) : prev.activity,
      statsError: message(stats),
      activityError: message(activity),
    }));
  },

  clear: () => set({ owner: null, stats: null, activity: null, loadedAt: null, statsError: '', activityError: '' }),
}));
