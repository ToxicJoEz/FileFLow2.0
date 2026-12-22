import React from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { useSettled } from '../../utils/useSettled';

const EASE = [0.33, 0, 0.2, 1];

// One page at a time: the old page fades out, the new one is built unseen and then fades up
// once it has painted (so it never pops in half-drawn). Opacity and transform strings only,
// which the browser's compositor runs smoothly.
function View({ children, className, reduced }) {
  const settled = useSettled(300);
  const hidden = { opacity: 0, transform: reduced ? 'none' : 'translateY(8px)' };
  return (
    <motion.div
      className={`content-transition ${className}`}
      initial={hidden}
      animate={settled ? { opacity: 1, transform: 'none', transitionEnd: { transform: 'none' } } : hidden}
      exit={{ opacity: 0, transform: reduced ? 'none' : 'translateY(-4px)', transition: { duration: reduced ? 0 : 0.18, ease: EASE } }}
      transition={{ duration: reduced ? 0 : 0.38, ease: EASE }}
    >
      {children}
    </motion.div>
  );
}

export default function ContentTransition({ viewKey, children, className = '' }) {
  const reduced = useReducedMotion();
  return (
    <AnimatePresence mode="wait" initial={false}>
      <View key={viewKey} className={className} reduced={reduced}>{children}</View>
    </AnimatePresence>
  );
}
