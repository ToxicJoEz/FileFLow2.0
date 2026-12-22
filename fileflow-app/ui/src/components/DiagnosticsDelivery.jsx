import React from 'react';
import { SkeletonText } from './common/Skeleton';
import { useDiagnosticsDelivery } from '../hooks/queries';

export default function DiagnosticsDelivery() {
  // Cached in memory and re-read every 10 seconds while shown.
  const query = useDiagnosticsDelivery();
  const status = query.data || (query.isError ? {issue: 'DELIVERY_STATUS_UNAVAILABLE'} : null);
  return <div className="text-sm text-[#a59eb8]" role="status">
    {!status ? <><SkeletonText>Diagnostic outbox is up to date.</SkeletonText><span className="sr-only">Checking delivery status…</span></> : status.issue ?
      `Diagnostic delivery needs attention (${status.issue}). Pending records are retained for retry.` :
      status.pending ? `${status.pending} diagnostic record(s) pending delivery.` : 'Diagnostic outbox is up to date.'}
  </div>;
}
