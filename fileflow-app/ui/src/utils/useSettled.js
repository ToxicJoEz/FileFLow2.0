import { useEffect, useState } from 'react';

// True once a freshly mounted screen has been painted and the browser has a quiet moment.
// Entrances wait for this, so they never start in the same frame as building the screen
// (that is what made things jump in instead of fading in).
export function waitForSettle(callback, maxWaitMs = 450) {
  let frame1 = 0;
  let frame2 = 0;
  let idle = 0;
  let cancelled = false;
  const ric = window.requestIdleCallback || ((fn) => setTimeout(fn, 60));
  const cic = window.cancelIdleCallback || clearTimeout;
  frame1 = requestAnimationFrame(() => {
    frame2 = requestAnimationFrame(() => {
      idle = ric(() => { if (!cancelled) callback(); }, { timeout: maxWaitMs });
    });
  });
  return () => {
    cancelled = true;
    cancelAnimationFrame(frame1);
    cancelAnimationFrame(frame2);
    cic(idle);
  };
}

export function useSettled(maxWaitMs) {
  const [settled, setSettled] = useState(false);
  useEffect(() => waitForSettle(() => setSettled(true), maxWaitMs), [maxWaitMs]);
  return settled;
}
