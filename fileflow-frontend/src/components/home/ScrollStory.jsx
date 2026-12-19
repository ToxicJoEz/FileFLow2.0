import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Search, Sparkles, Brain, FilePen, Check, ArrowRight, FileText } from 'lucide-react';

// Four things FileFlow does, told while you scroll: the text moves, the app picture on the left
// changes to match the chapter in the middle of the screen. On phones each chapter has its own picture.
const CHAPTERS = [
  { id: 'every-file', tone: 'standard', icon: Search, kicker: 'Standard search', title: 'Reads inside every file, not just the names.', body: 'PDFs, Word, Excel, PowerPoint, text and 30+ more. Every hit comes with the sentence around it, so you know which file it is before you open it.' },
  { id: 'typos', tone: 'fuzzy', icon: Sparkles, kicker: 'Fuzzy search', title: 'Misspell it. It still finds it.', body: 'Typed “recieve”, the document says “receive”? Fuzzy search forgives typos, swapped letters and odd spellings in scanned text.' },
  { id: 'meaning', tone: 'semantic', icon: Brain, kicker: 'Semantic search', title: 'Ask a question. Get the sentence that answers it.', body: 'Search by meaning, even when the words don’t match. FileFlow points at the exact sentence that answered you, inside the page.' },
  { id: 'bulk', tone: 'pdf', icon: FilePen, kicker: 'Bulk Edit', title: 'Fix a hundred PDFs in one go.', body: 'Change the same text across many PDFs, preview every page before and after, then apply. FileFlow writes copies, so your originals stay safe.' },
];

function ScanVisual() {
  return (
    <div className="sv sv--scan">
      <div className="sv-doc">
        <div className="sv-doc__head"><FileText size={14} />Q4_Financial_Report_2024.docx</div>
        {[78, 92, 64, 88, 70, 95, 58, 84, 76].map((w, i) => (
          <span key={i} className={`sv-line${i === 4 ? ' is-hit' : ''}`} style={{ width: `${w}%` }}>{i === 4 && <em>quarterly revenue forecast</em>}</span>
        ))}
        <span className="sv-scan" />
      </div>
      <div className="sv-chips"><span>.pdf</span><span>.docx</span><span>.xlsx</span><span>.pptx</span><span>.txt</span><span>+25</span></div>
    </div>
  );
}

function FuzzyVisual() {
  return (
    <div className="sv sv--fuzzy">
      <div className="sv-q"><Sparkles size={15} /><span>re<b className="swap">ci</b>eve</span></div>
      <div className="sv-arrow"><ArrowRight size={18} /></div>
      <div className="sv-match">re<b className="swap swap--fixed">ce</b>ive <small>92% match</small></div>
      <ul className="sv-list">
        <li><span>Supplier_Terms_2025.pdf</span><mark>receive invoice</mark></li>
        <li><span>Onboarding_Checklist.docx</span><mark>received</mark></li>
        <li><span>Scan_0412.pdf</span><mark>recei ve</mark><small>scanned text</small></li>
      </ul>
    </div>
  );
}

function MeaningVisual() {
  return (
    <div className="sv sv--meaning">
      <div className="sv-q"><Brain size={15} /><span>what happens if we pay late?</span></div>
      <div className="sv-page">
        <p>12.1 Invoices are payable within thirty days of receipt.</p>
        <p className="is-answer">12.2 Overdue amounts accrue a fee of 1.5% per month until settled.</p>
        <p>12.3 Disputed items must be raised in writing.</p>
        <span className="sv-page__tag">Closest sentence · p. 9</span>
      </div>
    </div>
  );
}

function BulkVisual() {
  const files = ['Drawing_A101.pdf', 'Drawing_A102.pdf', 'Drawing_A103.pdf', 'Drawing_A104.pdf', 'Drawing_A105.pdf'];
  return (
    <div className="sv sv--bulk">
      <div className="sv-rule"><span className="old">Rev. B</span><ArrowRight size={16} /><span className="new">Rev. C</span><small>in 128 PDFs</small></div>
      <ul className="sv-files">
        {files.map((f, i) => (
          <li key={f} style={{ '--i': i }}><FileText size={14} /><span>{f}</span><i className="sv-bar"><b /></i><Check size={15} className="sv-ok" /></li>
        ))}
      </ul>
      <div className="sv-foot">Copies saved next to the originals</div>
    </div>
  );
}

const VISUALS = { 'every-file': ScanVisual, typos: FuzzyVisual, meaning: MeaningVisual, bulk: BulkVisual };

export default function ScrollStory() {
  const [active, setActive] = useState(0);
  const refs = useRef([]);
  const reduced = useReducedMotion();

  useEffect(() => {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => { if (e.isIntersecting) setActive(Number(e.target.dataset.index)); });
    }, { rootMargin: '-45% 0px -45% 0px' });
    refs.current.forEach((el) => el && io.observe(el));
    return () => io.disconnect();
  }, []);

  const Visual = VISUALS[CHAPTERS[active].id];

  return (
    <section className="story section" aria-label="What FileFlow does">
      <div className="story__inner">
        <div className={`story__stage tone--${CHAPTERS[active].tone}`} aria-hidden="true">
          <div className="story__window">
            <div className="story__bar">
              {CHAPTERS.map((c, i) => <span key={c.id} className={i === active ? 'is-active' : ''} />)}
              <em>{String(active + 1).padStart(2, '0')} / 04</em>
            </div>
            <AnimatePresence mode="wait">
              <motion.div
                key={active}
                className="story__visual"
                initial={reduced ? false : { opacity: 0, y: 16, scale: 0.98 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: -12, scale: 0.98 }}
                transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
              >
                <Visual />
              </motion.div>
            </AnimatePresence>
          </div>
        </div>

        <ol className="story__chapters">
          {CHAPTERS.map((c, i) => {
            const Icon = c.icon;
            const V = VISUALS[c.id];
            return (
              <li key={c.id} ref={(el) => { refs.current[i] = el; }} data-index={i} className={`story__chapter tone--${c.tone}${i === active ? ' is-active' : ''}`}>
                <span className="story__kicker"><span className="story__num">{String(i + 1).padStart(2, '0')}</span><Icon size={15} />{c.kicker}</span>
                <h2>{c.title}</h2>
                <p>{c.body}</p>
                <div className="story__inline" aria-hidden="true"><V /></div>
              </li>
            );
          })}
        </ol>
      </div>
    </section>
  );
}
