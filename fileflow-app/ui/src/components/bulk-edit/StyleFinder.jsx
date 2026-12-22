// "Pick a style from the files": every text style used in the chosen PDFs (font, size, bold,
// colour), most used first, with a guess of what it is (heading, footer...). Picking one makes
// a rule that finds exactly that style — the bulk version of "select similar".
import React, { useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { Heading, Loader2, RefreshCw, Search, Trash2 } from 'lucide-react';
import Modal from '../common/Modal';
import { plural } from './bulkUtils';

const ROLE_COLOURS = { heading: '#f7c51e', 'page header': '#60a5fa', 'page footer': '#2dd4bf', text: '#b3a8c2' };

export function findFromStyle(style) {
  return {
    font: style.font === 'Unknown font' ? '' : style.font,
    size: { op: 'eq', value: style.size, value2: '' },
    bold: style.bold,
    italic: style.italic ? true : null,
    color: style.color && style.color !== '#000000' ? style.color : '',
  };
}

export default function StyleFinder({ open, onClose, inventory, loading, onReload, onPick }) {
  const [filter, setFilter] = useState('');
  const styles = useMemo(() => {
    const list = inventory?.styles || [];
    const needle = filter.trim().toLowerCase();
    if (!needle) return list;
    return list.filter((s) => `${s.font} ${s.size} ${s.role} ${s.samples.join(' ')}`.toLowerCase().includes(needle));
  }, [inventory, filter]);
  const max = Math.max(1, ...(inventory?.styles || []).map((s) => s.chars));

  return (
    <Modal isOpen={open} onClose={onClose} title="Text styles in your files" className="be-styles-modal">
      <p className="be-styles__lead">
        Pick the style you want to change. The new rule finds every piece of text with that font, size and weight
        {inventory ? <> in the first {plural(inventory.files, 'file')} (up to 40 pages each).</> : '.'}
      </p>
      <div className="be-styles__tools">
        <div className="be-files__filter">
          <Search size={14} />
          <input className="be-input" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter by font, size or words" aria-label="Filter styles" />
        </div>
        <button type="button" className="ui-button ui-button--sm ui-button--ghost" onClick={onReload} disabled={loading}><RefreshCw size={14} className={loading ? 'animate-spin' : ''} /> Read again</button>
      </div>
      <div className="be-styles__list">
        {loading && !inventory && <div className="be-styles__loading"><Loader2 size={20} className="animate-spin" /> Reading the text styles…</div>}
        {inventory && !styles.length && <p className="be-muted">{inventory.styles.length ? 'No style matches that filter.' : 'No text found. These may be scanned pages without a text layer.'}</p>}
        {styles.map((style, index) => (
          <motion.div key={`${style.font}-${style.size}-${style.bold}-${style.italic}-${style.color}`} className="be-style"
            initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(index, 14) * 0.02, duration: 0.2 }}>
            <div className="be-style__sample" style={{
              fontSize: Math.max(11, Math.min(26, style.size * 1.15)), fontWeight: style.bold ? 700 : 400,
              fontStyle: style.italic ? 'italic' : 'normal', color: style.color === '#000000' ? '#f4f0fa' : style.color,
            }} title={style.samples.join('\n')}>
              {style.samples[0] || 'Aa'}
            </div>
            <div className="be-style__meta">
              <span className="be-chip" style={{ '--chip': ROLE_COLOURS[style.role] || '#b3a8c2' }}>{style.role}</span>
              <span><strong>{style.font}</strong> · {style.size} pt{style.bold ? ' · bold' : ''}{style.italic ? ' · italic' : ''}</span>
              <span className="be-style__dot" style={{ background: style.color }} title={style.color} />
              <span className="be-muted">{plural(style.items, 'piece')} in {plural(style.files, 'file')}</span>
              <span className="be-style__bar"><i style={{ width: `${Math.max(4, (style.chars / max) * 100)}%` }} /></span>
            </div>
            <div className="be-style__actions">
              <button type="button" className="ui-button ui-button--sm" onClick={() => onPick(style, 'format')} title="Change this style's size, colour, font, bold or italic"><Heading size={14} /> Format</button>
              <button type="button" className="ui-button ui-button--sm ui-button--ghost be-danger" onClick={() => onPick(style, 'delete')} title="Delete all text in this style"><Trash2 size={14} /></button>
            </div>
          </motion.div>
        ))}
        {inventory?.problems?.length > 0 && (
          <p className="be-muted be-styles__problems">Skipped: {inventory.problems.map((p) => `${p.name} (${p.error})`).join(', ')}</p>
        )}
      </div>
    </Modal>
  );
}
