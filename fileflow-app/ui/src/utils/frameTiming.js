import { getPy } from './pywebview';

// Records how long each frame takes around startup and screen changes, and saves a small
// report through Python to fileflow-app/logs/ui-timing.json. It holds only timings and
// screen names. This is how we can see real stutters on the user's own PC.
const started = performance.now();
const marks = [];
const slow = [];
let frames = 0;
let last = started;
let saveTimer = null;
const intervals = [];

function tick(now) {
  const gap = now - last;
  last = now;
  frames += 1;
  if (intervals.length < 240) intervals.push(gap);
  if (gap > 20 && slow.length < 800) slow.push([Math.round(now - started), Math.round(gap)]);
  requestAnimationFrame(tick);
}
if (typeof window !== 'undefined') requestAnimationFrame(tick);

function scheduleSave(delay) {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(save, delay);
}

async function save() {
  const sorted = [...intervals].sort((a, b) => a - b);
  const typical = sorted.length ? sorted[Math.floor(sorted.length / 2)] : null;
  const report = {
    savedAt: new Date().toISOString(),
    userAgent: navigator.userAgent,
    devicePixelRatio: window.devicePixelRatio,
    window: [window.innerWidth, window.innerHeight],
    typicalFrameMs: typical && Math.round(typical * 10) / 10,
    framesSeen: frames,
    marks,
    slowFrames: slow,
  };
  try {
    const py = await getPy();
    await py.save_ui_timing?.(report);
  } catch (e) { /* diagnostics only */ }
}

export function markTiming(name) {
  if (marks.length < 300) marks.push([Math.round(performance.now() - started), name]);
  scheduleSave(6000);
}

markTiming('page-loaded');
