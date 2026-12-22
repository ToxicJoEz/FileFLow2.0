import React, { useCallback, useEffect, useState } from 'react';
import { useSettled } from './utils/useSettled';
import { markTiming } from './utils/frameTiming';
import { Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { GoogleOAuthProvider } from '@react-oauth/google';
import { AnimatePresence, motion } from 'framer-motion';
import AppLayout from './components/layout/AppLayout';
import NetworkOverlay from './components/NetworkOverlay';
import StartupSplash from './components/StartupSplash';
import AppBackground from './components/AppBackground';
import { useSettingsStore } from './store/useSettingsStore';
import Home from './pages/Home';
import Login from './pages/Login';
import Settings from './pages/Settings';
import Search from './pages/Search';
import Functions from './pages/Functions';
import Profile from './pages/Profile';
import Dashboard from './pages/Dashboard';
import BulkEdit from './pages/BulkEdit';
import PdfToCad from './pages/PdfToCad';
import OCR from './pages/OCR';
import Metadata from './pages/Metadata';
import PdfEditor from './pages/PdfEditor';
import NotFound from './pages/NotFound';
import AdminLogs from './pages/AdminLogs';
import AdminRoute from './components/AdminRoute';
import { useAuthStore } from './store/useAuthStore';

const GOOGLE_CLIENT_ID = '331006180638-e6b7201b1c3nchudr7f8siv7a88ebh84.apps.googleusercontent.com';

// Keep the splash up briefly even when the session restores instantly, so it never flashes.
const MIN_SPLASH_MS = 1200;

// Every screen change animates only opacity and transform (written as a transform string),
// which framer-motion hands to the browser's compositor. A new screen is first built while
// invisible and only fades in once it has painted and the browser is idle, so the fade
// never starts in the same frame as the heavy work of building it.
const SCREEN_EASE = [0.33, 0, 0.2, 1];

function Screen({ screenKey, onShown, children }) {
  const settled = useSettled(500);
  useEffect(() => { if (settled) onShown(screenKey); }, [settled, screenKey, onShown]);
  return (
    <motion.div
      className="app-screen"
      initial={{ opacity: 0 }}
      animate={settled ? { opacity: 1, transition: { duration: 0.75, ease: SCREEN_EASE } } : { opacity: 0 }}
      exit={{ opacity: 0, transform: 'scale(0.985)', transition: { duration: 0.45, ease: SCREEN_EASE } }}
    >
      {children}
    </motion.div>
  );
}

function SignedOutRoutes() {
  const location = useLocation();
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="*" element={<Navigate to="/login" state={{ from: location }} replace />} />
    </Routes>
  );
}

function SignedInRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<Navigate to="/" replace />} />
      <Route element={<AppLayout />}>
        <Route path="/" element={<Home />} />
        <Route path="/admin/logs" element={<AdminRoute><AdminLogs /></AdminRoute>} />
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/functions" element={<Functions />}>
          <Route index element={<Navigate to="/functions/search" replace />} />
          <Route path="search" element={<Search />} />
          <Route path="pdf-editor" element={<PdfEditor />} />
          <Route path="bulk-edit" element={<BulkEdit />} />
          <Route path="pdf-to-cad" element={<PdfToCad />} />
          <Route path="ocr" element={<OCR />} />
          <Route path="metadata" element={<Metadata />} />
        </Route>
        <Route path="/settings" element={<Settings />} />
        <Route path="/profile" element={<Profile />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}

export default function App() {
  const initAuth = useAuthStore((state) => state.initAuth);
  const isCheckingAuth = useAuthStore((state) => state.isCheckingAuth);
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const [initDone, setInitDone] = useState(false);
  const [minTimePassed, setMinTimePassed] = useState(false);

  useEffect(() => {
    initAuth().finally(() => setInitDone(true));
    const timer = setTimeout(() => setMinTimePassed(true), MIN_SPLASH_MS);
    return () => clearTimeout(timer);
  }, [initAuth]);

  const ready = initDone && !isCheckingAuth && minTimePassed;
  useEffect(() => { if (ready) markTiming('session-checked'); }, [ready]);
  const screenKey = isAuthenticated ? 'signed-in' : 'signed-out';
  // Which screen has finished building and started fading in (shared with Home's greeting).
  const shownScreen = useAuthStore((state) => state.shownScreen);
  const onShown = useCallback((key) => { markTiming(`screen-shown:${key}`); useAuthStore.setState({ shownScreen: key }); }, []);
  const revealed = ready && shownScreen === screenKey;
  const appShowing = isAuthenticated && shownScreen === 'signed-in';
  const backgroundStyle = useSettingsStore((state) => state.backgroundStyle);

  return (
    <GoogleOAuthProvider clientId={GOOGLE_CLIENT_ID}>
      <NetworkOverlay />
      {/* One background for the splash, the login screen and the app: the dark grid with
          pulsing squares. It is mounted once and never fades or restarts, so screens only
          fade in and out on top of it. Only the Matrix style (chosen inside the app) covers it. */}
      {!(appShowing && backgroundStyle === 'matrix') && <AppBackground />}
      {ready && (
        // Signing in or out: the old screen fades away, then the new one is built unseen and fades in.
        <AnimatePresence mode="wait">
          <Screen key={screenKey} screenKey={screenKey} onShown={onShown}>
            {isAuthenticated ? <SignedInRoutes /> : <SignedOutRoutes />}
          </Screen>
        </AnimatePresence>
      )}
      {/* The startup ring stays until the first screen is built and starts fading in. */}
      <AnimatePresence>{!revealed && !shownScreen && <StartupSplash key="splash" />}</AnimatePresence>
    </GoogleOAuthProvider>
  );
}
