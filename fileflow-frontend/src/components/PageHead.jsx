import React from 'react';

/*
 * Header for the content pages (Roadmap, Changelog, Community, Blog, Contact).
 * Title and lead on the left, page-specific facts on the right, controls underneath.
 * Replaces the old "gold line + white line + gold line" hero that every page repeated.
 */
export default function PageHead({ kicker, title, lead, aside, children, className = '' }) {
  return (
    <header className={`page-head ${className}`}>
      <div className="page-head__main">
        {kicker && <p className="page-head__kicker">{kicker}</p>}
        <h1 className="page-head__title">{title}</h1>
        {lead && <p className="page-head__lead">{lead}</p>}
      </div>
      {aside && <div className="page-head__aside">{aside}</div>}
      {children && <div className="page-head__bar">{children}</div>}
    </header>
  );
}

export function HeadFact({ value, label, tone }) {
  return (
    <div className={`head-fact${tone ? ` head-fact--${tone}` : ''}`}>
      <span className="head-fact__value">{value}</span>
      <span className="head-fact__label">{label}</span>
    </div>
  );
}
