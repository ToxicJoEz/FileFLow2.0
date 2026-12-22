import React from 'react';
export default function AdminLogSkeleton({kind='rows'}) {
  return <div className={`log-skeleton log-skeleton--${kind}`} role="status" aria-label="Loading diagnostics">
    <span className="log-skeleton__sr">Loading diagnostics…</span>
    <div aria-hidden="true">{Array.from({length:kind==='cards'?4:kind==='search'?3:kind==='analytics'?3:kind==='account'?4:6},(_,index)=><div className="log-skeleton__item" key={index}><i/><i/><i/></div>)}</div>
  </div>;
}
