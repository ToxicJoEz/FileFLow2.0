import React from 'react';
import { motion } from 'framer-motion';

// The welcome greeting glides from the centre of the screen into this heading (layoutId).
// A gentle ease-in-out tween reads calmer than a spring for such a long move.
const welcomeGlide = { type: 'tween', duration: 0.95, ease: [0.45, 0, 0.15, 1] };

// `ghost` draws an invisible copy that only holds the heading's space (used while the
// welcome greeting is still in the middle of the screen).
export default function PageHeading({ title, icon: Icon, lead, personalized = false, meta, actions, ghost = false }) {
  const glide = personalized && !ghost;
  return (
    <header className={`page-heading${personalized ? ' page-heading--personal' : ''}${ghost ? ' page-heading--ghost' : ''}`} aria-hidden={ghost || undefined}>
      <div className="page-heading__main">
        {Icon && <Icon className="page-heading__icon" size={26} strokeWidth={2} aria-hidden="true" />}
        <h1 className="page-heading__title">
          {lead && <motion.span className="page-heading__lead" layoutId={glide ? 'greeting' : undefined} transition={welcomeGlide}>{lead}</motion.span>}
          <motion.span className="page-heading__name" layoutId={glide ? 'name' : undefined} transition={welcomeGlide}>{title}</motion.span>
        </h1>
      </div>
      {(meta || actions) && <div className="page-heading__aside">
        {meta && <div className="page-heading__meta">{meta}</div>}
        {actions}
      </div>}
    </header>
  );
}
