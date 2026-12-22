import React, { useMemo, useState } from 'react';
import { motion, useReducedMotion } from 'framer-motion';
import ContentTransition from '../common/ContentTransition';
import { CalendarDays, Eye, FileDown, FileText, History, Lock, Pencil, Search } from 'lucide-react';

// Static sample data. The real history will be read from this computer only and never sent to the cloud.
const FILES = [
  {name: 'Q4_Financial_Report_2024.pdf', type: 'pdf', op: 'search', folder: 'Finance › Reports', time: '2 min ago'},
  {name: 'Contract_Acme_Corp_2026.pdf', type: 'pdf', op: 'view', folder: 'Legal › Contracts', time: '45 min ago'},
  {name: 'Revenue_Tracker_v3.xlsx', type: 'xlsx', op: 'edit', folder: 'Finance', time: '2 h ago'},
  {name: 'Project_Alpha_Roadmap.docx', type: 'docx', op: 'search', folder: 'Projects › Alpha', time: 'Yesterday'},
  {name: 'Board_Presentation_Nov.pptx', type: 'pptx', op: 'export', folder: 'Board', time: 'Yesterday'},
  {name: 'Meeting_Notes_Board_March.txt', type: 'txt', op: 'view', folder: 'Board › Notes', time: '2 days ago'},
];
const SEARCHES = [
  {terms: ['invoice', 'overdue'], mode: 'standard', where: 'Finance', results: 38, files: 412, time: '10 min ago'},
  {terms: ['termination clause'], mode: 'semantic', where: 'Legal › Contracts', results: 12, files: 96, time: '1 h ago'},
  {terms: ['recieved'], mode: 'fuzzy', where: 'Email exports', results: 54, files: 1830, time: '3 h ago'},
  {terms: ['budget 2027', '-draft'], mode: 'standard', where: 'Projects', results: 7, files: 228, time: 'Yesterday'},
  {terms: ['who approved the vendor change'], mode: 'semantic', where: 'Board', results: 5, files: 64, time: '2 days ago'},
];
const OPS = {search: ['Found in search', Search], view: ['Opened', Eye], edit: ['Edited', Pencil], export: ['Exported', FileDown]};
const TABS = [['files', 'Recent files', FileText], ['searches', 'Recent searches', Search], ['activity', 'Activity', CalendarDays]];

function Heatmap() {
  const [hover, setHover] = useState(null);
  const weeks = 26;
  const cells = useMemo(() => {
    let seed = 11;
    const rand = () => (seed = seed * 16807 % 2147483647) / 2147483647;
    const end = new Date(); end.setHours(0, 0, 0, 0);
    const start = new Date(end); start.setDate(end.getDate() - end.getDay() - (weeks - 1) * 7);
    return Array.from({length: weeks * 7}, (_, index) => {
      const date = new Date(start); date.setDate(start.getDate() + index);
      const weekend = date.getDay() === 0 || date.getDay() === 6;
      const value = date > end ? null : Math.floor(rand() * (weekend ? 3 : 14) * (rand() < .2 ? 0 : 1));
      return {date, value};
    });
  }, []);
  const level = value => value == null ? 'none' : value === 0 ? 0 : value < 3 ? 1 : value < 6 ? 2 : value < 10 ? 3 : 4;
  const months = [];
  cells.forEach((cell, index) => { if (index % 7 === 0 && (index === 0 || cell.date.getDate() <= 7)) months.push({week: index / 7, text: cell.date.toLocaleDateString(undefined, {month: 'short'})}); });
  return <div className="db-heat">
    <div className="db-heat__months" aria-hidden="true" style={{gridTemplateColumns: `repeat(${weeks}, 1fr)`}}>
      {months.map(month => <span key={month.week} style={{gridColumn: month.week + 1}}>{month.text}</span>)}
    </div>
    <div className="db-heat__body">
      <div className="db-heat__days" aria-hidden="true"><span/><span>Mon</span><span/><span>Wed</span><span/><span>Fri</span><span/></div>
      <div className="db-heat__grid" style={{gridTemplateColumns: `repeat(${weeks}, 1fr)`}} onMouseLeave={() => setHover(null)}>
        {cells.map((cell, index) => <span key={index} className={`db-heat__cell db-heat__cell--${level(cell.value)}`} style={{gridRow: index % 7 + 1, gridColumn: Math.floor(index / 7) + 1}}
          onMouseEnter={() => cell.value != null && setHover(cell)}/>)}
      </div>
    </div>
    <div className="db-heat__foot">
      <span className="db-heat__readout" aria-live="polite">{hover ? <><b>{hover.value} {hover.value === 1 ? 'search' : 'searches'}</b> on {hover.date.toLocaleDateString(undefined, {weekday: 'long', month: 'short', day: 'numeric'})}</> : 'Point at a day to see its searches'}</span>
      <span className="db-heat__legend" aria-hidden="true">Less{[0, 1, 2, 3, 4].map(step => <i key={step} className={`db-heat__cell db-heat__cell--${step}`}/>)}More</span>
    </div>
  </div>;
}

export default function HistoryPreview() {
  const [tab, setTab] = useState('files');
  const reduced = useReducedMotion();
  return <section className="db-panel db-history" aria-labelledby="db-history-title">
    <header className="db-panel__header">
      <div>
        <h2 id="db-history-title"><History size={18} aria-hidden="true"/>Your history <span className="db-badge">Preview · sample data</span></h2>
        <p>Files you opened, searches you ran and when you worked. Coming in a later update.</p>
      </div>
      <span className="db-private"><Lock size={14} aria-hidden="true"/>Will stay on this computer only</span>
    </header>
    <div className="db-subtabs" role="tablist" aria-label="History views">
      {TABS.map(([key, text, Icon]) => <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>
        {tab === key && <motion.span layoutId="db-history-pill" className="db-pill" transition={reduced ? {duration: 0} : {type: 'spring', stiffness: 420, damping: 36}}/>}
        <span className="db-pill__label"><Icon size={15} aria-hidden="true"/>{text}</span></button>)}
    </div>
    <div className="db-history__body" role="tabpanel"><ContentTransition viewKey={tab}>
      {tab === 'files' && <ul className="db-list">
        {FILES.map(file => {
          const [text, Icon] = OPS[file.op];
          return <li key={file.name} className="db-list__item">
            <span className={`db-filetag db-filetag--${file.type}`}>{file.type}</span>
            <span className="db-list__main"><strong>{file.name}</strong><small>{file.folder}</small></span>
            <span className={`db-op db-op--${file.op}`}><Icon size={14} aria-hidden="true"/>{text}</span>
            <span className="db-list__time">{file.time}</span>
          </li>;
        })}
      </ul>}
      {tab === 'searches' && <ul className="db-list">
        {SEARCHES.map(item => <li key={item.terms.join()} className="db-list__item">
          <span className={`db-mode-tag db-mode--${item.mode}`}><i className="db-dot" aria-hidden="true"/>{item.mode[0].toUpperCase() + item.mode.slice(1)}</span>
          <span className="db-list__main"><strong className="db-terms">{item.terms.map(term => <q key={term}>{term}</q>)}</strong><small>in {item.where}</small></span>
          <span className="db-list__stat"><b>{item.results}</b> results in {item.files.toLocaleString()} files</span>
          <span className="db-list__time">{item.time}</span>
        </li>)}
      </ul>}
      {tab === 'activity' && <Heatmap/>}
    </ContentTransition></div>
  </section>;
}
