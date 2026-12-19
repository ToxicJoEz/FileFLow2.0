import React from 'react';
import { useOutlet, useLocation } from 'react-router-dom';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import Navbar from './Navbar';
import Footer from './Footer';
import SiteBackground from './SiteBackground';
import ErrorBoundary from './ErrorBoundary';

// Same page change as the desktop app: the old page fades out quickly, the new one rises 8px
// and fades in. The window jumps to the top only after the old page is gone, so nothing flickers.
const ease = [0.16, 1, 0.3, 1];
const pageVariants = {
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0, transition: { duration: 0.38, ease } },
  exit: { opacity: 0, transition: { duration: 0.14, ease: 'easeOut' } },
};
const still = { initial: { opacity: 1 }, animate: { opacity: 1 }, exit: { opacity: 1 } };

export default function Layout() {
  const location = useLocation();
  const outlet = useOutlet();
  const reduced = useReducedMotion();

  const showFooter = !(['/payment', '/login', '/beta'].includes(location.pathname) || location.pathname.startsWith('/dashboard'));

  const baseKey = location.pathname.startsWith('/dashboard') ? '/dashboard' : location.pathname;
  const frozenOutlet = outlet ? React.cloneElement(outlet, { key: baseKey }) : null;

  const scrollTop = () => {
    if (!window.location.hash) window.scrollTo({ top: 0, left: 0, behavior: 'instant' });
  };

  return (
    <>
      <a href="#main" className="skip-link">Skip to content</a>
      <SiteBackground />
      <Navbar />
      <AnimatePresence mode="wait" onExitComplete={scrollTop}>
        <motion.main
          id="main"
          tabIndex={-1}
          key={baseKey}
          variants={reduced ? still : pageVariants}
          initial="initial"
          animate="animate"
          exit="exit"
          className="page-wrap"
        >
          <ErrorBoundary key={baseKey}>{frozenOutlet}</ErrorBoundary>
        </motion.main>
      </AnimatePresence>
      {showFooter && <Footer />}
    </>
  );
}
