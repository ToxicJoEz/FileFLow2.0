import api from './api';

export async function getAdminLogs(params, signal) {
  const [logs, summary] = await Promise.all([
    api.get('/admin-logs', {params, signal}),
    api.get('/admin-logs/summary', {params: {...params, page: 1}, signal}),
  ]);
  return {logs: logs.data, summary: summary.data.data};
}

// Version and OS values present in retained records, offered as filter choices.
export async function getLogFacets(signal) {
  const response = await api.get('/admin-logs/facets', {signal});
  return response.data.data;
}

export async function findLogAccounts(q, signal) {
  const response = await api.get('/admin-logs/accounts', {params: {q}, signal});
  return response.data.data;
}

export async function getAccountStatistics(actor, signal) {
  const response = await api.get(`/admin-logs/accounts/${actor}/statistics`, {signal});
  return response.data.data;
}
