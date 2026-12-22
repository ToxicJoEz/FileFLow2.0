import React from 'react';
import { Loader2 } from 'lucide-react';

// The one standalone loader: the same spinning icon used inside busy buttons, with an optional line of text.
// Use it for work that has no layout yet (an export, a file being read). Content that is loading gets a skeleton instead.
const SIZES = { sm: 18, md: 24, lg: 30 };

export default function Loader({ text = 'Loading…', subtext, size = 'md', className = '' }) {
  return (
    <div className={`ui-loader ${className}`} role="status" aria-live="polite">
      <Loader2 size={SIZES[size] || SIZES.md} className="ui-loader__icon animate-spin" aria-hidden="true" />
      {text && <p className="ui-loader__text">{text}</p>}
      {subtext && <p className="ui-loader__sub">{subtext}</p>}
    </div>
  );
}
