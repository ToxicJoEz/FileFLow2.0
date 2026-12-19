import React from 'react';

// Empty state shared by every page (same look as the desktop app's .ui-empty): gold icon tile, title, one line, optional action.
export default function EmptyState({ icon, title, children, action, className = '' }) {
  return (
    <div className={`empty ${className}`}>
      {icon && <span className="empty__icon" aria-hidden="true">{icon}</span>}
      <h3 className="empty__title">{title}</h3>
      {children && <p className="empty__text">{children}</p>}
      {action && <div className="empty__action">{action}</div>}
    </div>
  );
}
