import { useEffect, useState } from 'react';

/*
 * Remembers the last data a view loaded on this PC, so its skeleton can be drawn with the same shape
 * (same number of rows, same text lengths) the next time. Only used to lay out the skeleton: the text
 * itself is hidden. Stored in this PC's localStorage only.
 */
const PREFIX = 'fileflow_skeleton_';
const MAX_CHARS = 250000;

export function readShape(key) {
  if (!key) return undefined;
  try {
    const raw = localStorage.getItem(PREFIX + key);
    return raw ? JSON.parse(raw).value : undefined;
  } catch { return undefined; }
}

export function saveShape(key, value) {
  if (!key) return;
  try {
    const raw = JSON.stringify({ value });
    if (raw.length <= MAX_CHARS) localStorage.setItem(PREFIX + key, raw);
  } catch { /* storage full or unavailable */ }
}

/* Returns the last shape seen for `key` and saves `value` whenever `ready` is true. */
export function useRememberedShape(key, value, ready) {
  const [shape, setShape] = useState(() => readShape(key));
  useEffect(() => { setShape(readShape(key)); }, [key]);
  useEffect(() => {
    if (!ready) return;
    saveShape(key, value);
    setShape(value);
  }, [key, value, ready]);
  return shape;
}
