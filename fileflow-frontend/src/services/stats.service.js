import api from './api';

// Totals only (numbers per account). Same endpoint the desktop app's Dashboard uses.
export const getMyStatistics = async () => (await api.get('/users/me/statistics')).data;

// Numbers-only daily activity (last 90 days), recent runs without words or file names, and own community stats.
export const getMyActivity = async () => {
  let tz = 'UTC';
  try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'; } catch { /* old browser */ }
  return (await api.get('/users/me/activity', { params: { tz } })).data;
};
