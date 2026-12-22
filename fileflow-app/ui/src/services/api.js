import axios from 'axios';

const api = axios.create({
  baseURL: import.meta.env.PROD ? 'https://fileflow20-production.up.railway.app/api' : '/api',
  headers: {
    'Content-Type': 'application/json',
  },
});

// The session token lives in Windows Credential Manager (through Python) and in memory here.
// It is not written to the web view's storage, which is kept on disk between launches.
let authToken = null;
export const setAuthToken = (token) => { authToken = token || null; };
export const getAuthToken = () => authToken;
try { localStorage.removeItem('token'); } catch (e) {}

api.interceptors.request.use((config) => {
  const token = authToken;
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response && (error.response.status === 401 || error.response.data?.code === 'ACCOUNT_DISABLED')) {
      const url = error.config?.url || '';
      // /users/me is checked by the sign-in restore itself, and /auth/* calls must not
      // trigger another sign-out (signing out with an ended session answers 401 too).
      if (!url.includes('/users/me') && !url.startsWith('/auth/')) {
        window.dispatchEvent(new CustomEvent('auth:unauthorized'));
      }
    }
    return Promise.reject(error);
  }
);

export default api;
