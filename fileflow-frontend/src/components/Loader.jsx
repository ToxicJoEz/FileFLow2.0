import React from 'react';
import { Loader2 } from 'lucide-react';
import '../styles/components/_loader.scss';

// Same loader as the desktop app: the spinning Loader2 icon.
// inline: inside a busy button (keep the label next to it). fullPage: only for route guards while the session is checked.
// Content that is loading should use a skeleton (components/Skeleton.jsx) instead.
const SIZES = { sm: 15, md: 24, lg: 30 };

export default function Loader({ size = 'md', fullPage = false, inline = false, label, className = '' }) {
  const icon = <Loader2 size={SIZES[size] || SIZES.md} className="ff-loader__icon animate-spin" aria-hidden="true" />;
  if (inline) return <span className={`ff-loader ff-loader--inline ${className}`} role="status" aria-label={label || 'Working'}>{icon}</span>;
  return (
    <div className={`ff-loader ${fullPage ? 'ff-loader--page' : ''} ${className}`} role="status" aria-live="polite">
      {icon}
      <span className={label ? 'ff-loader__text' : 'sr-only'}>{label || 'Loading'}</span>
    </div>
  );
}
