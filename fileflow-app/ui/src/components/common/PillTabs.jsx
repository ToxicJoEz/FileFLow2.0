import React from 'react';
import { motion, useReducedMotion } from 'framer-motion';

// Tabs with a highlight that slides to the chosen item. Items: {key, label, icon, badge, to?, swatch?}.
// Pass `as` (e.g. NavLink) with `to` on items to render links instead of buttons.
// Pass `choice` for a setting (one value out of a few): it reads as a radio group instead of tabs.
export default function PillTabs({items, value, onChange, id, label, vertical = false, as: Link, choice = false, disabled = false, className = ''}) {
  const reduced = useReducedMotion();
  const spring = reduced ? {duration: 0} : {type: 'spring', stiffness: 420, damping: 36};
  const groupRole = Link ? undefined : choice ? 'radiogroup' : 'tablist';
  return <div className={`ui-pills${vertical ? ' ui-pills--vertical' : ''} ${className}`} role={groupRole} aria-label={label} aria-orientation={vertical && !choice ? 'vertical' : undefined}>
    {items.map(item => {
      const active = item.key === value;
      const Icon = item.icon;
      const inner = <>
        {active && <motion.span layoutId={`${id}-pill`} className="ui-pills__pill" transition={spring}/>}
        <span className="ui-pills__label">
          {item.swatch && <span className="ui-pills__swatch" style={{'--swatch': item.swatch}} aria-hidden="true"/>}
          {Icon && <Icon size={15} aria-hidden="true"/>}{item.label}{item.badge != null && <span className="ui-pills__badge">{item.badge}</span>}
        </span>
      </>;
      if (Link) return <Link key={item.key} to={item.to} className={`ui-pills__item${active ? ' is-active' : ''}`} aria-current={active ? 'page' : undefined}>{inner}</Link>;
      const a11y = choice ? {role: 'radio', 'aria-checked': active} : {role: 'tab', 'aria-selected': active};
      return <button key={item.key} type="button" {...a11y} disabled={disabled || item.disabled} className={`ui-pills__item${active ? ' is-active' : ''}`} onClick={() => !active && onChange(item.key)}>{inner}</button>;
    })}
  </div>;
}
