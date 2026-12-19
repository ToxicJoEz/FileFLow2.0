import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Search, Sparkles, Brain, Folder, Home as HomeIcon, LayoutGrid, Box } from 'lucide-react';

// A working copy of the app's search box. It types real-looking searches on its own and moves
// between the three search types; clicking a type jumps to it. Pauses while the pointer is on it.
export const SCENES = [
  {
    mode: 'standard', label: 'Standard', icon: Search, query: 'quarterly revenue forecast', folder: 'Finance', time: '0.08 s',
    results: [
      { ext: 'DOCX', name: 'Q4_Financial_Report_2024.docx', parts: ['…the ', 'quarterly revenue forecast', ' for EMEA beat projections by 12%'], where: 'p. 14' },
      { ext: 'XLSX', name: 'Revenue_Tracker_v3.xlsx', parts: ['Forecasting: ', 'quarterly revenue', ' targets vs actuals by region'], where: 'row 47' },
      { ext: 'PDF', name: 'Board_Presentation_Nov.pdf', parts: ['Slide 8: ', 'revenue forecast', ' and growth through H1'], where: 'p. 8' },
    ],
  },
  {
    mode: 'fuzzy', label: 'Fuzzy', icon: Sparkles, query: 'recieve invocie', folder: 'Invoices', time: '0.11 s',
    note: 'Typos forgiven',
    results: [
      { ext: 'PDF', name: 'Supplier_Terms_2025.pdf', parts: ['Buyer will ', 'receive invoice', ' copies within 5 days'], where: 'p. 2' },
      { ext: 'DOCX', name: 'Onboarding_Checklist.docx', parts: ['Step 4: ', 'receive invoices', ' by email from finance'], where: 'p. 1' },
    ],
  },
  {
    mode: 'semantic', label: 'Semantic', icon: Brain, query: 'what happens if we pay late?', folder: 'Contracts', time: '0.42 s',
    note: 'Finds the meaning',
    results: [
      { ext: 'PDF', name: 'Master_Services_Agreement.pdf', parts: ['', 'Overdue amounts accrue a 1.5% monthly fee', ' until settled.'], where: 'p. 9' },
      { ext: 'DOCX', name: 'Vendor_Contract_Acme.docx', parts: ['', 'Payments after 30 days may suspend service', '.'], where: 'p. 4' },
      { ext: 'PDF', name: 'Lease_Office_2026.pdf', parts: ['Late rent: ', 'a penalty of 5% applies after the 10th', ''], where: 'p. 6' },
    ],
  },
];

const TYPE_MS = 55;
const HOLD_MS = 3600;

export default function HeroDemo() {
  const reduced = useReducedMotion();
  const [scene, setScene] = useState(0);
  const [typed, setTyped] = useState(reduced ? SCENES[0].query.length : 0);
  const [paused, setPaused] = useState(false);
  const timer = useRef();
  const s = SCENES[scene];
  const done = typed >= s.query.length;

  useEffect(() => {
    if (reduced) { setTyped(SCENES[scene].query.length); return undefined; }
    if (paused) return undefined;
    clearTimeout(timer.current);
    if (!done) timer.current = setTimeout(() => setTyped((n) => n + 1), TYPE_MS + Math.random() * 40);
    else timer.current = setTimeout(() => { setScene((i) => (i + 1) % SCENES.length); setTyped(0); }, HOLD_MS);
    return () => clearTimeout(timer.current);
  }, [typed, done, paused, reduced, scene]);

  const jump = (i) => { setScene(i); setTyped(reduced ? SCENES[i].query.length : 0); };

  return (
    <div
      className={`demo demo--${s.mode}`}
      onPointerEnter={() => setPaused(true)}
      onPointerLeave={() => setPaused(false)}
      role="group"
      aria-label="Example of FileFlow searching files"
    >
      <div className="demo__ribbon" aria-hidden="true">
        <span className="brand brand--sm"><span className="brand__symbol"><i /><i /><i /></span><span className="brand__name">FileFlow<span className="brand__dot">.</span></span></span>
        <span className="demo__nav"><span className="is-active"><HomeIcon size={13} />Home</span><span><LayoutGrid size={13} />Dashboard</span><span><Box size={13} />Functions</span></span>
        <span className="demo__avatar">S</span>
      </div>

      <div className="demo__body">
        <div className="demo__search">
          <div className="demo__modes" role="tablist" aria-label="Search type">
            {SCENES.map((m, i) => {
              const Icon = m.icon;
              const active = i === scene;
              return (
                <button key={m.mode} type="button" role="tab" aria-selected={active} className={`demo__mode demo__mode--${m.mode}${active ? ' is-active' : ''}`} onClick={() => jump(i)}>
                  {active && <motion.span layoutId="demo-mode" className="demo__mode-pill" transition={reduced ? { duration: 0 } : { type: 'spring', stiffness: 420, damping: 36 }} />}
                  <Icon size={14} /><span>{m.label}</span>
                </button>
              );
            })}
            <AnimatePresence mode="wait">
              {s.note && done && (
                <motion.span key={s.note} className="demo__note" initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.3 }}>{s.note}</motion.span>
              )}
            </AnimatePresence>
          </div>
          <div className="demo__field">
            <Search size={17} className="demo__glass" />
            <span className="demo__query">{s.query.slice(0, typed)}<span className="demo__caret" /></span>
            <span className="demo__where"><Folder size={13} />{s.folder}</span>
            <span className={`demo__go${done ? ' is-on' : ''}`}>Search</span>
          </div>
        </div>

        <div className="demo__status" aria-live="polite">
          {done ? <><b>{s.results.length} files</b> matched in {s.time}</> : <span className="demo__searching">Searching your files<i /><i /><i /></span>}
        </div>

        <ul className="demo__results">
          <AnimatePresence mode="popLayout">
            {done && s.results.map((r, i) => (
              <motion.li
                key={`${scene}-${r.name}`}
                className={`demo__row${i === 0 ? ' is-top' : ''}`}
                initial={reduced ? false : { opacity: 0, y: 14, filter: 'blur(4px)' }}
                animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
                exit={{ opacity: 0, y: -6, transition: { duration: 0.15 } }}
                transition={{ duration: 0.45, delay: i * 0.09, ease: [0.16, 1, 0.3, 1] }}
              >
                <span className={`demo__ext demo__ext--${r.ext.toLowerCase()}`}>{r.ext}</span>
                <span className="demo__info">
                  <span className="demo__name">{r.name}</span>
                  <span className="demo__snip">{r.parts[0]}<mark style={{ animationDelay: `${0.35 + i * 0.09}s` }}>{r.parts[1]}</mark>{r.parts[2]}</span>
                </span>
                <span className="demo__where-in">{r.where}</span>
              </motion.li>
            ))}
          </AnimatePresence>
        </ul>
      </div>
    </div>
  );
}
