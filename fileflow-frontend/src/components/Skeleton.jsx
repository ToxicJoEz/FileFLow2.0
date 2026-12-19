import React from 'react';

// Placeholder blocks shaped like the content that is loading (same shimmer as the desktop app's skeletons).
export function Skel({ w = '100%', h = 14, r, className = '', style }) {
  return <span className={`skel ${className}`} style={{ width: w, height: h, borderRadius: r, ...style }} aria-hidden="true" />;
}

// A stack or grid of card-shaped placeholders. columns > 1 lays them out side by side.
export default function SkeletonCards({ count = 3, height = 120, columns = 1, gap = 14, label = 'Loading', className = '' }) {
  return (
    <div className={`skel-grid ${className}`} role="status" aria-label={label}
      style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`, gap }}>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="skel-card" style={{ minHeight: height }}>
          <Skel w="38%" h={16} />
          <Skel w="86%" />
          <Skel w="64%" />
        </div>
      ))}
    </div>
  );
}
