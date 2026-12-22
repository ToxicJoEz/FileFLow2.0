import { create } from 'zustand';
import { login, register, logout, googleLogin } from '../services/auth.service';
import { getMe, updateMe as updateMeApi, updateEmail as updateEmailApi, updatePassword as updatePasswordApi, uploadAvatar as uploadAvatarApi, deleteAvatar as deleteAvatarApi, deleteAccount as deleteAccountApi } from '../services/user.service';
import { getPy } from '../utils/pywebview';
import { setAuthToken } from '../services/api';

// Bumped on every Google attempt and on Cancel, so a late answer from an old attempt is ignored.
let googleAttempt = 0;
const GOOGLE_UI_TIMEOUT_MS = 210 * 1000;
const GOOGLE_TIMEOUT_MESSAGE = 'Google sign-in took too long, so we stopped waiting. Please try again.';

// A short profile of the last signed-in user, kept so a launch without internet (or while
// the server is waking up) can still open the app. The session itself is still checked
// with the server as soon as it answers, and an ended session signs the user out.
const PROFILE_CACHE_KEY = 'fileflow_last_user';
const readCachedProfile = () => {
  try { return JSON.parse(localStorage.getItem(PROFILE_CACHE_KEY) || 'null'); } catch (e) { return null; }
};
const cacheProfile = (user) => {
  try {
    if (user) localStorage.setItem(PROFILE_CACHE_KEY, JSON.stringify(user));
    else localStorage.removeItem(PROFILE_CACHE_KEY);
  } catch (e) {}
};

const RESTORE_RETRY_DELAYS_MS = [1200, 2500];
const REVALIDATE_EVERY_MS = 5 * 60 * 1000;
const OFFLINE_RETRY_MS = 30 * 1000;
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const isSessionEnded = (err) => [401, 403].includes(err?.response?.status);

let revalidateTimer = null;
let lastValidatedAt = 0;
let signingOut = false;

// Saves the session for the next launch and uses it for this one.
const keepSession = async (token) => {
  setAuthToken(token);
  try {
    const py = await getPy();
    await py.save_auth_token(token);
  } catch (e) {}
};

const forgetSession = async () => {
  setAuthToken(null);
  cacheProfile(null);
  try {
    const py = await getPy();
    await py.delete_auth_token();
  } catch (e) {}
};

export const useAuthStore = create((set, get) => ({
  user: null,
  isAuthenticated: false,
  isCheckingAuth: true,
  isLoading: false,
  isGoogleWaiting: false,
  hasSeenIntro: false,
  // The screen ('signed-in' / 'signed-out') that has been built and is fading in (set by App).
  shownScreen: null,
  // True while the app runs on the cached profile because the server could not be reached.
  isSessionUnverified: false,

  setHasSeenIntro: (val) => set({ hasSeenIntro: val }),

  // Runs at launch: restores the saved session so the user skips the login screen.
  initAuth: async () => {
    set({ isCheckingAuth: true });
    let token = null;
    try {
      const py = await getPy();
      token = await py.get_auth_token();
    } catch (e) {
      token = null;
    }
    if (!token) {
      setAuthToken(null);
      cacheProfile(null);
      set({ user: null, isAuthenticated: false, isCheckingAuth: false });
      return;
    }
    setAuthToken(token);

    // The server may be waking up, so a failed check is retried a couple of times.
    for (let attempt = 0; attempt <= RESTORE_RETRY_DELAYS_MS.length; attempt += 1) {
      try {
        const { data } = await getMe({ timeout: 8000 });
        if (!data) throw Object.assign(new Error('No profile'), { response: { status: 401 } });
        cacheProfile(data);
        lastValidatedAt = Date.now();
        set({ user: data, isAuthenticated: true, isCheckingAuth: false, isSessionUnverified: false });
        get().startSessionWatch();
        return;
      } catch (err) {
        if (isSessionEnded(err)) {
          // Signed out elsewhere, password changed, expired or account disabled.
          await forgetSession();
          set({ user: null, isAuthenticated: false, isCheckingAuth: false });
          return;
        }
        if (attempt < RESTORE_RETRY_DELAYS_MS.length) await wait(RESTORE_RETRY_DELAYS_MS[attempt]);
      }
    }

    // Still no answer: open with the last known profile and keep checking in the background.
    const cached = readCachedProfile();
    if (cached) {
      set({ user: cached, isAuthenticated: true, isCheckingAuth: false, isSessionUnverified: true });
      get().startSessionWatch();
    } else {
      set({ user: null, isAuthenticated: false, isCheckingAuth: false });
    }
  },

  // Re-checks the session now and then (and when the window comes back into focus), so a
  // session ended on the server signs the app out instead of lingering until a request fails.
  startSessionWatch: () => {
    clearTimeout(revalidateTimer);
    const delay = get().isSessionUnverified ? OFFLINE_RETRY_MS : REVALIDATE_EVERY_MS;
    revalidateTimer = setTimeout(() => get().revalidateSession(), delay);
  },

  revalidateSession: async () => {
    if (!get().isAuthenticated) return;
    try {
      const { data } = await getMe({ timeout: 10000 });
      if (!get().isAuthenticated) return;
      if (data) {
        cacheProfile(data);
        lastValidatedAt = Date.now();
        set((state) => ({ user: { ...state.user, ...data }, isSessionUnverified: false }));
      }
    } catch (err) {
      if (isSessionEnded(err) && get().isAuthenticated) {
        await get().logoutUser();
        return;
      }
    }
    if (get().isAuthenticated) get().startSessionWatch();
  },

  loginUser: async (credentials) => {
    set({ isLoading: true });
    try {
      const { user, token } = await login(credentials);
      await keepSession(token);
      cacheProfile(user);
      lastValidatedAt = Date.now();
      set({ user, isAuthenticated: true, isLoading: false, hasSeenIntro: false, isSessionUnverified: false });
      get().startSessionWatch();
      return { success: true };
    } catch (error) {
      set({ isLoading: false });
      return { success: false, message: error.response?.data?.message || 'Login failed' };
    }
  },

  registerUser: async (details) => {
    set({ isLoading: true });
    try {
      const { user, token } = await register(details);
      await keepSession(token);
      cacheProfile(user);
      lastValidatedAt = Date.now();
      set({ user, isAuthenticated: true, isLoading: false, hasSeenIntro: false, isSessionUnverified: false });
      get().startSessionWatch();
      return { success: true };
    } catch (error) {
      set({ isLoading: false });
      return { success: false, message: error.response?.data?.message || 'Could not create the account' };
    }
  },

  loginWithGoogle: async (clientId) => {
    const attempt = ++googleAttempt;
    set({ isLoading: true, isGoogleWaiting: true });
    // Only the latest attempt that hasn't been cancelled may change the screen.
    const isCurrent = () => attempt === googleAttempt;
    let safetyTimer;
    try {
      const py = await getPy();
      // Python gives up on its own after 3 minutes; this is a backstop in case its answer never arrives.
      const safety = new Promise((resolve) => {
        safetyTimer = setTimeout(() => resolve({ success: false, timedOut: true }), GOOGLE_UI_TIMEOUT_MS);
      });
      const result = await Promise.race([py.login_with_google(clientId), safety]);

      if (!isCurrent()) return { success: false, cancelled: true };
      if (result?.timedOut) {
        try { await py.cancel_google_login(); } catch (e) {}
      }

      if (result?.success) {
        // Python has already saved the session to Credential Manager.
        setAuthToken(result.token);
        cacheProfile(result.user);
        lastValidatedAt = Date.now();
        set({ user: result.user, isAuthenticated: true, isLoading: false, isGoogleWaiting: false, hasSeenIntro: false, isSessionUnverified: false });
        get().startSessionWatch();
        return { success: true };
      }
      set({ isLoading: false, isGoogleWaiting: false });
      if (result?.cancelled) return { success: false, cancelled: true };
      return {
        success: false,
        message: result?.message || (result?.timedOut ? GOOGLE_TIMEOUT_MESSAGE : 'Google login failed'),
      };
    } catch (error) {
      if (!isCurrent()) return { success: false, cancelled: true };
      set({ isLoading: false, isGoogleWaiting: false });
      return { success: false, message: 'Google login failed due to an unexpected error' };
    } finally {
      clearTimeout(safetyTimer);
    }
  },

  // Stops a Google sign-in that is waiting on the browser, so the user can try again right away.
  cancelGoogleLogin: async () => {
    googleAttempt += 1;
    set({ isLoading: false, isGoogleWaiting: false });
    try {
      const py = await getPy();
      await py.cancel_google_login();
    } catch (e) {}
  },

  updateProfile: async (userData) => {
    set({ isLoading: true });
    try {
      const { data } = await updateMeApi(userData);
      set({ user: data, isLoading: false });
      return { success: true };
    } catch (error) {
      set({ isLoading: false });
      return { success: false, message: error.response?.data?.message || 'Failed to update profile' };
    }
  },

  updateEmail: async (data) => {
    set({ isLoading: true });
    try {
      const { data: user } = await updateEmailApi(data);
      set({ user, isLoading: false });
      return { success: true };
    } catch (error) {
      set({ isLoading: false });
      return { success: false, message: error.response?.data?.message || 'Failed to update email' };
    }
  },

  updatePassword: async (data) => {
    set({ isLoading: true });
    try {
      const result = await updatePasswordApi(data);
      // The server ends every older session on a password change and sends a fresh token for this one.
      if (result?.token) await keepSession(result.token);
      set({ isLoading: false });
      return { success: true };
    } catch (error) {
      set({ isLoading: false });
      return { success: false, message: error.response?.data?.message || 'Failed to update password' };
    }
  },

  uploadAvatar: async (avatarData) => {
    set({ isLoading: true });
    try {
      const { data } = await uploadAvatarApi(avatarData);
      set((state) => ({ user: { ...state.user, ...data }, isLoading: false }));
      return { success: true };
    } catch (error) {
      set({ isLoading: false });
      return { success: false, message: error.response?.data?.message || 'Failed to upload avatar' };
    }
  },

  deleteAvatar: async () => {
    set({ isLoading: true });
    try {
      const { data } = await deleteAvatarApi();
      set((state) => ({ user: { ...state.user, ...data }, isLoading: false }));
      return { success: true };
    } catch (error) {
      set({ isLoading: false });
      return { success: false, message: error.response?.data?.message || 'Failed to delete avatar' };
    }
  },

  deleteAccount: async () => {
    set({ isLoading: true });
    try {
      await deleteAccountApi();
      await forgetSession();
      clearTimeout(revalidateTimer);
      set({ user: null, isAuthenticated: false, isLoading: false, hasSeenIntro: false });
      return { success: true };
    } catch (error) {
      set({ isLoading: false });
      return { success: false, message: error.response?.data?.message || 'Failed to delete account' };
    }
  },

  // Ends this session on the server and forgets it on this PC, so the next launch shows
  // the login screen. Safe to call twice (a 401 while signing out does not loop).
  logoutUser: async () => {
    if (signingOut) return;
    signingOut = true;
    clearTimeout(revalidateTimer);
    try {
      try { await logout(); } catch (e) {}
      await forgetSession();
      set({ user: null, isAuthenticated: false, hasSeenIntro: false, isSessionUnverified: false });
    } finally {
      signingOut = false;
    }
  }
}));

if (typeof window !== 'undefined') {
  window.addEventListener('auth:unauthorized', () => {
    const store = useAuthStore.getState();
    if (store.isAuthenticated) {
      store.logoutUser();
    }
  });
  // Coming back to the window re-checks a session that has not been checked for a while.
  window.addEventListener('focus', () => {
    const store = useAuthStore.getState();
    if (store.isAuthenticated && (store.isSessionUnverified || Date.now() - lastValidatedAt > REVALIDATE_EVERY_MS)) {
      store.revalidateSession();
    }
  });
}
