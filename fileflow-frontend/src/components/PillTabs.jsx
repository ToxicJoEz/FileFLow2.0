import React from 'react';
import { motion, useReducedMotion } from 'framer-motion';

/*
 * One row of choices with a highlight that slides to the chosen item (same control as the desktop app's PillTabs).
 * Used for every filter and switch row: blog topics, roadmap filters, community sort, dashboard ranges.
 * items: [{ key, label, icon?: ReactNode, badge? }]. It reads as a radio group: one value out of a few.
 */
export default function PillTabs({ items, value, onChange, id, label, className = '' }) {
  const reduced = useReducedMotion();
  const spring = reduced ? { duration: 0 } : { type: 'spring', stiffness: 420, damping: 36 };
  return (
    <div className={`pills ${className}`} role="radiogroup" aria-label={label}>
      {items.map(item => {
        const active = item.key === value;
        return (
          <button key={item.key} type="button" role="radio" aria-checked={active}
            className={`pills__item${active ? ' is-active' : ''}`} onClick={() => !active && onChange(item.key)}>
            {active && <motion.span layoutId={`${id}-pill`} className="pills__pill" transition={spring} />}
            <span className="pills__label">{item.icon}{item.label}{item.badge != null && <span className="pills__badge">{item.badge}</span>}</span>
          </button>
        );
      })}
    </div>
  );
}
