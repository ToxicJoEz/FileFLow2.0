import React from 'react';
import { useLocation, useOutlet } from 'react-router-dom';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import Sidebar from '../components/Sidebar';
import ErrorBoundary from '../components/ErrorBoundary';

// Same page change as the rest of the site (and the app): rise 8px and fade in, quick fade out.
const ease = [0.16, 1, 0.3, 1];
const pageVariants = {
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0, transition: { duration: 0.38, ease } },
  exit: { opacity: 0, transition: { duration: 0.14, ease: 'easeOut' } },
};
const still = { initial: { opacity: 1 }, animate: { opacity: 1 }, exit: { opacity: 1 } };

export default function DashboardLayout() {
  const location = useLocation();
  const outlet = useOutlet();
  const reduced = useReducedMotion();

  const frozenOutlet = outlet ? React.cloneElement(outlet, { key: location.pathname }) : null;

  return (
    <div className="app-shell">
      <Sidebar />
      {/* The site layout already provides <main>; this is the dashboard's content area. */}
      <AnimatePresence mode="wait">
        <motion.div
          key={location.pathname}
          variants={reduced ? still : pageVariants}
          initial="initial"
          animate="animate"
          exit="exit"
          className="app-main"
          style={{ width: '100%', overflow: 'hidden' }}
        >
          <ErrorBoundary key={location.pathname}>{frozenOutlet}</ErrorBoundary>
        </motion.div>
      </AnimatePresence>
    </div>
  );
}
