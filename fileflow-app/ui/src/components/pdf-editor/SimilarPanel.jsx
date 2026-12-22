// "Select similar" for a piece of text in the PDF: finds every other text that looks the same
// (font, size, colour, bold, italic) on every page, outlines them, and changes them all at once.
// The change is one undo step and can still be tweaked item by item afterwards.
import React, { useEffect, useRef, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Bold, Check, Italic, Layers, Loader2, Sparkles, Trash2, X } from 'lucide-react';
import { getPy } from '../../utils/pywebview';
import { usePdfEditorStore } from '../../store/usePdfEditorStore';
import { SWATCHES } from './pdfEditorUtils';

const KEYS = [
  { key: 'font', label: 'Font' },
  { key: 'size', label: 'Size' },
  { key: 'color', label: 'Colour' },
  { key: 'bold', label: 'Bold / italic' },
];

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

async function call(method, ...args) {
  const api = await getPy();
  if (!api?.[method]) throw new Error('This needs the latest FileFlow engine. Restart the app.');
  const result = await api[method](...args);
  if (result?.error) throw new Error(result.error);
  return result;
}

export default function SimilarPanel({ selectedKey, pageKey, elementId, pageIndex, size }) {
  const session = usePdfEditorStore((s) => s.doc?.session);
  const similar = usePdfEditorStore((s) => s.similar);
  const active = similar?.source === selectedKey ? similar : null;
  const [keys, setKeys] = useState(['font', 'size', 'color', 'bold']);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState(null);   // { text, warn } after a change
  const [newSize, setNewSize] = useState('');
  const [colour, setColour] = useState('');
  const [bold, setBold] = useState(null);
  const [italic, setItalic] = useState(null);
  const sequence = useRef(0);

  useEffect(() => { setDone(null); setError(''); setNewSize(''); setColour(''); setBold(null); setItalic(null); }, [selectedKey]);

  const find = async (useKeys = keys) => {
    const token = ++sequence.current;
    setBusy(true); setError(''); setDone(null);
    try {
      const engineKeys = useKeys.flatMap((key) => (key === 'bold' ? ['bold', 'italic'] : [key]));
      const { existing } = usePdfEditorStore.getState();
      const result = await call('pdf_editor_similar', session, pageIndex, elementId, engineKeys, existing);
      if (token !== sequence.current) return;
      usePdfEditorStore.getState().setSimilar({ source: selectedKey, ...result });
    } catch (err) {
      if (token === sequence.current) setError(err.message || String(err));
    } finally {
      if (token === sequence.current) setBusy(false);
    }
  };

  const toggleKey = (key) => {
    const next = keys.includes(key) ? keys.filter((k) => k !== key) : [...keys, key];
    if (!next.length) return;
    setKeys(next);
    if (active) find(next);
  };

  const apply = async (act) => {
    if (!active) return;
    setBusy(true); setError('');
    try {
      const { existing } = usePdfEditorStore.getState();
      const result = await call('pdf_editor_similar_apply', session, active.find, act, existing);
      const store = usePdfEditorStore.getState();
      store.applyExistingBatch(result.edits);
      const count = result.count || 0;
      if (act.delete) store.select(null);
      else store.setSimilar(null);
      if (!act.delete) {
        const parts = [`Changed ${plural(count, 'text')}.`];
        if (result.fitted) parts.push(`${plural(result.fitted, 'text')} grew upward to fit.`);
        if (result.overlaps) parts.push(`${result.overlaps} now ${result.overlaps === 1 ? 'runs' : 'run'} into other text. Press Ctrl Z to undo, or try a smaller size.`);
        setDone({ text: parts.join(' '), warn: result.overlaps > 0 });
      }
      setNewSize(''); setColour(''); setBold(null); setItalic(null);
    } catch (err) {
      setError(err.message || String(err));
    } finally {
      setBusy(false);
    }
  };

  const sizeValue = Number(newSize);
  const act = {
    ...(newSize !== '' && Number.isFinite(sizeValue) && sizeValue > 0 ? { size: { mode: 'set', value: sizeValue } } : {}),
    ...(colour ? { color: colour } : {}),
    ...(bold !== null ? { bold } : {}),
    ...(italic !== null ? { italic } : {}),
  };
  const ready = Object.keys(act).length > 0;

  return (
    <section className={`pe-similar${active ? ' is-active' : ''}`}>
      <div className="pe-similar__head">
        <span className="pe-similar__icon"><Layers size={16} /></span>
        <div>
          <strong>Select similar</strong>
          <span>Change every text that looks like this one, on every page.</span>
        </div>
      </div>
      <div className="pe-similar__keys" role="group" aria-label="Look for the same">
        {KEYS.map(({ key, label }) => (
          <button key={key} type="button" className={keys.includes(key) ? 'is-active' : ''} aria-pressed={keys.includes(key)} onClick={() => toggleKey(key)}>
            {keys.includes(key) && <Check size={12} />} {label}
          </button>
        ))}
      </div>
      {!active && (
        <button type="button" className="ui-button ui-button--sm pe-similar__find" onClick={() => find()} disabled={busy || !session}>
          {busy ? <Loader2 size={14} className="animate-spin" /> : <Sparkles size={14} />} Find similar text
        </button>
      )}
      <AnimatePresence initial={false}>
        {active && (
          <motion.div key="body" className="pe-similar__body" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }}>
            <div className="pe-similar__count">
              {busy ? <Loader2 size={15} className="animate-spin" /> : <span className="pe-similar__badge">{active.count}</span>}
              <span>{active.count > 1 ? <>{plural(active.count, 'matching text')} on {plural(active.pages, 'page')} (this one included), outlined in green.</> : 'Nothing else looks like this.'}</span>
              <button type="button" className="ui-icon-button" title="Stop selecting similar" aria-label="Stop selecting similar"
                onClick={() => usePdfEditorStore.getState().setSimilar(null)}><X size={14} /></button>
            </div>
            {active.count > 1 && (
              <>
                <div className="pe-similar__row">
                  <label className="pe-similar__size">
                    <span>New size</span>
                    <input type="number" min="1" max="400" step="0.5" placeholder={String(size)} value={newSize}
                      onChange={(event) => setNewSize(event.target.value)} onKeyDown={(event) => event.stopPropagation()} />
                    <em>pt</em>
                  </label>
                  <div className="pe-segment pe-segment--icons">
                    <button type="button" className={bold === true ? 'is-active' : ''} title={bold === null ? 'Make bold' : bold ? 'Bold (click for not bold)' : 'Not bold'}
                      aria-label="Bold" onClick={() => setBold(bold === null ? true : bold ? false : null)}>
                      <Bold size={15} style={bold === false ? { opacity: 0.4 } : undefined} />
                    </button>
                    <button type="button" className={italic === true ? 'is-active' : ''} title={italic === null ? 'Make italic' : italic ? 'Italic (click for not italic)' : 'Not italic'}
                      aria-label="Italic" onClick={() => setItalic(italic === null ? true : italic ? false : null)}>
                      <Italic size={15} style={italic === false ? { opacity: 0.4 } : undefined} />
                    </button>
                  </div>
                </div>
                <div className="pe-swatches pe-similar__colours">
                  {SWATCHES.map((value) => (
                    <button key={value} type="button" className={`pe-swatch${colour === value ? ' is-active' : ''}`} style={{ '--swatch': value }}
                      onClick={() => setColour(colour === value ? '' : value)} aria-label={`Colour ${value}`} title={value} />
                  ))}
                </div>
                <div className="pe-similar__actions">
                  <button type="button" className="ui-button ui-button--sm ui-button--gold" disabled={!ready || busy} onClick={() => apply(act)}>
                    <Check size={14} /> Change all {active.count}
                  </button>
                  <button type="button" className="ui-button ui-button--sm ui-button--danger" disabled={busy} onClick={() => apply({ delete: true })}>
                    <Trash2 size={14} /> Delete all
                  </button>
                </div>
              </>
            )}
            {error && <p className="pe-similar__error">{error}</p>}
          </motion.div>
        )}
      </AnimatePresence>
      {!active && error && <p className="pe-similar__error">{error}</p>}
      {!active && done && <p className={`pe-similar__done${done.warn ? ' is-warn' : ''}`}>{done.text}</p>}
    </section>
  );
}
