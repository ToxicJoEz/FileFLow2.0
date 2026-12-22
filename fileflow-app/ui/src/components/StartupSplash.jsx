import React from 'react';
import { motion } from 'framer-motion';

const EASE_OUT = [0.16, 1, 0.3, 1];
const EASE_IN_OUT = [0.65, 0, 0.35, 1];

// Shown while the app restores the session, over the shared backdrop (see App.jsx).
// When loading ends the ring gently swells and fades while the next screen rises in
// underneath. Only opacity and transform animate, so the compositor runs it on its own.
export default function StartupSplash() {
  return (
    <motion.div
      className="splash"
      role="status"
      aria-label="Starting FileFlow"
      initial={{ opacity: 1 }}
      // The splash itself is see-through; this only keeps it mounted while the ring leaves.
      exit={{ opacity: 0, transition: { duration: 0.55, ease: 'linear' } }}
    >
      <motion.div
        className="splash__mark"
        initial={{ opacity: 0, transform: 'scale(0.86)' }}
        animate={{ opacity: 1, transform: 'scale(1)', transition: { duration: 0.6, ease: EASE_OUT } }}
        exit={{ opacity: 0, transform: 'scale(1.45)', transition: { duration: 0.55, ease: EASE_IN_OUT } }}
      >
        <svg className="splash__ring" viewBox="0 0 120 120" aria-hidden="true">
          <defs>
            <linearGradient id="splash-gradient" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#f7c51e" />
              <stop offset="100%" stopColor="#9a46b9" />
            </linearGradient>
          </defs>
          <circle className="splash__track" cx="60" cy="60" r="54" />
          <circle className="splash__arc" cx="60" cy="60" r="54" />
        </svg>
        <span className="splash__core" />
      </motion.div>
    </motion.div>
  );
}
