// Right-hand panel: the look of the selected item, or of the next one the tool will add.
import React, { useEffect, useMemo, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  AlignCenter, AlignJustify, AlignLeft, AlignRight, Bold, Copy, Italic, Trash2, Info, Keyboard, Lock, MousePointerClick, PencilLine, RotateCcw,
} from 'lucide-react';
import { parseExistingKey, usePdfEditorStore } from '../../store/usePdfEditorStore';
import { FONTS, MARK_COLORS, SWATCHES, loadedElements, systemFonts } from './pdfEditorUtils';
import { TOOL_INFO } from './tools';
import SimilarPanel from './SimilarPanel';
import { KIND_LABEL, currentSpans, getActiveEditor } from './ExistingLayer';

function Swatches({ value, onChange, colors = SWATCHES, allowNone = false, label }) {
  return (
    <div className="pe-field">
      <span className="pe-field__label">{label}</span>
      <div className="pe-swatches">
        {allowNone && (
          <button type="button" className={`pe-swatch pe-swatch--none${!value ? ' is-active' : ''}`} onClick={() => onChange('')} title="None" aria-label="No colour" />
        )}
        {colors.map((color) => (
          <button key={color} type="button" className={`pe-swatch${value?.toLowerCase() === color ? ' is-active' : ''}`}
            style={{ '--swatch': color }} onClick={() => onChange(color)} title={color} aria-label={`Colour ${color}`} />
        ))}
        <label className="pe-swatch pe-swatch--custom" title="Pick any colour">
          <input type="color" value={value || '#000000'} onChange={(event) => onChange(event.target.value)} aria-label="Pick any colour" />
        </label>
      </div>
    </div>
  );
}

function NumberField({ label, value, min, max, step = 1, suffix, onChange }) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft(String(value)), [value]);
  const commit = (next) => {
    const number = Math.min(max, Math.max(min, Number(next)));
    if (Number.isFinite(number) && number !== value) onChange(number);
    else setDraft(String(value));
  };
  return (
    <div className="pe-field">
      <span className="pe-field__label">{label}</span>
      <div className="pe-number">
        <button type="button" onClick={() => commit(value - step)} aria-label={`Less ${label}`}>−</button>
        <input value={draft} inputMode="decimal" onChange={(event) => setDraft(event.target.value)}
          onBlur={() => commit(draft)} onKeyDown={(event) => { event.stopPropagation(); if (event.key === 'Enter') commit(draft); }} />
        {suffix && <span className="pe-number__suffix">{suffix}</span>}
        <button type="button" onClick={() => commit(value + step)} aria-label={`More ${label}`}>+</button>
      </div>
    </div>
  );
}

function Controls({ kind, values, change }) {
  if (kind === 'text') {
    return (
      <>
        <div className="pe-field">
          <span className="pe-field__label">Font</span>
          <div className="pe-segment">
            {FONTS.map((font) => (
              <button key={font.key} type="button" className={values.font === font.key ? 'is-active' : ''} style={{ fontFamily: font.css }}
                onClick={() => change({ font: font.key })} title={font.label}>Aa</button>
            ))}
          </div>
        </div>
        <div className="pe-row">
          <NumberField label="Size" value={values.size} min={4} max={200} suffix="pt" onChange={(size) => change({ size })} />
          <div className="pe-field">
            <span className="pe-field__label">Style</span>
            <div className="pe-segment pe-segment--icons">
              <button type="button" className={values.bold ? 'is-active' : ''} onClick={() => change({ bold: !values.bold })} aria-label="Bold" title="Bold"><Bold size={15} /></button>
              <button type="button" className={values.italic ? 'is-active' : ''} onClick={() => change({ italic: !values.italic })} aria-label="Italic" title="Italic"><Italic size={15} /></button>
            </div>
          </div>
        </div>
        <Swatches label="Colour" value={values.color} onChange={(color) => change({ color })} />
      </>
    );
  }
  if (kind === 'rect' || kind === 'ellipse') {
    return (
      <>
        <Swatches label="Fill" allowNone value={values.fill} onChange={(fill) => change({ fill })} />
        <Swatches label="Border" allowNone value={values.stroke} onChange={(stroke) => change({ stroke })} />
        <NumberField label="Border width" value={values.strokeWidth} min={0} max={20} suffix="pt" onChange={(strokeWidth) => change({ strokeWidth })} />
      </>
    );
  }
  if (MARK_COLORS[kind]) {
    return <Swatches label="Colour" colors={MARK_COLORS[kind]} value={values.color} onChange={(color) => change({ color })} />;
  }
  return null;
}

// --- things already in the PDF -------------------------------------------------------------
const ALIGNS = [
  { key: 'left', icon: AlignLeft, label: 'Align left' },
  { key: 'center', icon: AlignCenter, label: 'Centre' },
  { key: 'right', icon: AlignRight, label: 'Align right' },
  { key: 'justify', icon: AlignJustify, label: 'Justify' },
];

function useSystemFonts() {
  const [fonts, setFonts] = useState([]);
  useEffect(() => { let alive = true; systemFonts().then((list) => { if (alive) setFonts(list); }); return () => { alive = false; }; }, []);
  return fonts;
}

// One choice per family in this PDF (the engine picks the bold/italic sibling itself).
function pdfFamilies(fonts) {
  const families = new Map();
  for (const [key, info] of Object.entries(fonts || {})) {
    const name = info.family || info.name || key;
    const current = families.get(name);
    const plain = !info.bold && !info.italic;
    if (!current || (plain && !current.plain)) families.set(name, { key, name, plain, info });
  }
  return [...families.values()].sort((a, b) => a.name.localeCompare(b.name));
}

function FontSelect({ value, fonts, onChange }) {
  const installed = useSystemFonts();
  const families = useMemo(() => pdfFamilies(fonts), [fonts]);
  const current = fonts?.[value];
  // A span keeps its exact font id; show it as its family.
  const selected = current ? (families.find((f) => f.name === (current.family || current.name))?.key || value) : value;
  return (
    <label className="pe-field">
      <span className="pe-field__label">Font</span>
      <select className="pe-select" value={selected || ''} onChange={(event) => {
        const key = event.target.value;
        onChange(key, fonts?.[key] || key);
      }}>
        {!families.some((f) => f.key === selected) && !installed.some((f) => f.name === selected) && <option value={selected || ''}>{current?.family || selected || 'Mixed'}</option>}
        {families.length > 0 && (
          <optgroup label="In this PDF">
            {families.map((family) => <option key={family.key} value={family.key}>{family.name}</option>)}
          </optgroup>
        )}
        {installed.length > 0 && (
          <optgroup label="On this PC">
            {installed.filter((font) => !families.some((f) => f.name === font.name)).map((font) => <option key={font.name} value={font.name}>{font.name}</option>)}
          </optgroup>
        )}
      </select>
    </label>
  );
}

function ExistingControls({ view, fonts, editing, update }) {
  const spans = currentSpans(view, view.change);
  const first = spans[0] || { size: 12, color: '#000000' };
  // While typing, styling goes to the selected letters; otherwise to the whole text.
  const editor = editing ? getActiveEditor() : null;
  const live = editor?.state?.();
  const allBold = live ? live.bold : spans.length > 0 && spans.every((span) => span.bold);
  const allItalic = live ? live.italic : spans.length > 0 && spans.every((span) => span.italic);
  const sameColor = spans.every((span) => (span.color || '').toLowerCase() === (first.color || '').toLowerCase()) ? first.color : '';
  const size = Math.round(first.size * 10) / 10;
  const align = view.change?.align || view.align || 'left';
  const lineHeight = Math.round((view.change?.lineHeight || view.lineHeight || 1.2) * 100) / 100;
  const setSpans = (fn) => update((change) => ({ ...change, spans: currentSpans(view, change).map(fn) }));

  if (view.type === 'text') {
    return (
      <>
        <FontSelect value={first.font} fonts={fonts} onChange={(key, info) => {
          if (editor) editor.font(key, info);
          else setSpans((span) => ({ ...span, font: key }));
        }} />
        <div className="pe-row">
          <NumberField label="Size" value={size} min={3} max={300} step={0.5} suffix="pt" onChange={(next) => {
            const factor = next / (first.size || next);
            if (editor) editor.size(factor);
            else setSpans((span) => ({ ...span, size: Math.round(span.size * factor * 100) / 100 }));
          }} />
          <div className="pe-field">
            <span className="pe-field__label">Style</span>
            <div className="pe-segment pe-segment--icons">
              <button type="button" className={allBold ? 'is-active' : ''} aria-label="Bold" title="Bold (Ctrl B while typing)"
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => (editor ? editor.bold() : setSpans((span) => ({ ...span, bold: !allBold })))}><Bold size={15} /></button>
              <button type="button" className={allItalic ? 'is-active' : ''} aria-label="Italic" title="Italic (Ctrl I while typing)"
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => (editor ? editor.italic() : setSpans((span) => ({ ...span, italic: !allItalic })))}><Italic size={15} /></button>
            </div>
          </div>
        </div>
        <Swatches label="Colour" value={sameColor} onChange={(color) => (editor ? editor.color(color) : setSpans((span) => ({ ...span, color })))} />
        <div className="pe-row">
          <div className="pe-field">
            <span className="pe-field__label">Align</span>
            <div className="pe-segment pe-segment--icons">
              {ALIGNS.map((option) => (
                <button key={option.key} type="button" className={align === option.key ? 'is-active' : ''} aria-label={option.label} title={option.label}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => update((change) => ({ ...change, align: option.key }))}><option.icon size={15} /></button>
              ))}
            </div>
          </div>
        </div>
        {view.lines > 1 && (
          <NumberField label="Line spacing" value={lineHeight} min={0.6} max={4} step={0.1} suffix="×"
            onChange={(next) => update((change) => ({ ...change, lineHeight: next }))} />
        )}
      </>
    );
  }
  if (view.type === 'shape') {
    const fill = view.change && 'fill' in view.change ? view.change.fill : view.fill;
    const stroke = view.change && 'stroke' in view.change ? view.change.stroke : view.stroke;
    const strokeWidth = view.change?.strokeWidth ?? view.strokeWidth ?? 0;
    return (
      <>
        {!view.fillPattern && <Swatches label="Fill" allowNone value={fill || ''} onChange={(next) => update((change) => ({ ...change, fill: next || null }))} />}
        <Swatches label={view.thin ? 'Line colour' : 'Border'} allowNone={!view.thin} value={stroke || ''}
          onChange={(next) => update((change) => ({ ...change, stroke: next || null }))} />
        {(stroke || view.thin) && (
          <NumberField label={view.thin ? 'Line width' : 'Border width'} value={Math.round(strokeWidth * 100) / 100} min={0} max={40} step={0.5} suffix="pt"
            onChange={(next) => update((change) => ({ ...change, strokeWidth: next }))} />
        )}
      </>
    );
  }
  return null;
}

const EXISTING_HINT = {
  text: 'Double-click (or click again) to type. Drag to move, pull the right edge to rewrap.',
  image: 'Drag to move. Pull a corner to resize; hold Shift to stretch freely.',
  shape: 'Drag to move. Pull a corner to resize.',
  group: 'This part of the page moves and resizes as one piece.',
  shading: 'A colour background. You can move or delete it.',
};

function ExistingPanel({ selectedKey, editingKey, onEditText }) {
  const parsed = parseExistingKey(selectedKey);
  const page = usePdfEditorStore((s) => s.pages.find((p) => p.key === parsed?.page));
  const session = usePdfEditorStore((s) => s.doc?.session);
  const change = usePdfEditorStore((s) => s.existing[parsed?.page]?.[parsed?.id]);
  const [, refresh] = useState(0);
  const data = page ? loadedElements(session, page.src) : null;
  const element = data?.elements?.find((e) => e.id === parsed.id);
  // While typing, the toolbar mirrors the letters under the cursor.
  useEffect(() => {
    if (editingKey !== selectedKey) return undefined;
    const tick = () => refresh((n) => n + 1);
    document.addEventListener('selectionchange', tick);
    return () => document.removeEventListener('selectionchange', tick);
  }, [editingKey, selectedKey]);
  if (!element) return null;
  const view = { ...element, change };
  const editing = editingKey === selectedKey;
  const { editExisting } = usePdfEditorStore.getState();
  const update = (fn) => editExisting(parsed.page, parsed.id, fn);
  const label = KIND_LABEL[element.type] || 'Item';
  return (
    <>
      <div className="pe-props__head">
        <span className="pe-props__icon">{element.locked ? <Lock size={18} /> : <MousePointerClick size={18} />}</span>
        <div>
          <h3>{editing ? 'Typing in text' : `${label} in this PDF`}</h3>
          <p>{element.locked ? `Cannot be changed: ${element.locked}.` : editing ? 'Select letters to style just those. Esc or click outside to finish.' : EXISTING_HINT[element.type]}</p>
        </div>
      </div>
      {!element.locked && !change?.delete && <ExistingControls view={view} fonts={data.fonts} editing={editing} update={update} />}
      {element.type === 'image' && element.pixels?.[0] > 0 && (
        <p className="pe-props__note"><Info size={14} /> {element.pixels[0]} × {element.pixels[1]} pixels.</p>
      )}
      {!element.locked && (
        <div className="pe-props__actions">
          {element.type === 'text' && !editing && (
            <button type="button" className="ui-button ui-button--sm" onClick={() => onEditText(selectedKey)}><PencilLine size={14} /> Edit text</button>
          )}
          {change && !editing && (
            <button type="button" className="ui-button ui-button--sm ui-button--ghost" onClick={() => update(() => null)} title="Put this back the way it was in the PDF">
              <RotateCcw size={14} /> Undo changes
            </button>
          )}
          {!editing && (
            <button type="button" className="ui-button ui-button--sm ui-button--danger"
              onClick={() => { update((current) => ({ ...current, delete: true })); usePdfEditorStore.getState().select(null); }}>
              <Trash2 size={14} /> Delete
            </button>
          )}
        </div>
      )}
      {element.type === 'text' && !element.locked && !editing && !change?.delete && page?.src != null && (
        <SimilarPanel selectedKey={selectedKey} pageKey={parsed.page} elementId={parsed.id} pageIndex={page.src}
          size={Math.round((currentSpans(view, change)[0]?.size || 12) * 10) / 10} />
      )}
      {element.type === 'text' && !element.locked && (
        <p className="pe-props__note"><Info size={14} /> Deleting removes the text from the file for real, not just from view.</p>
      )}
    </>
  );
}

export default function PropsPanel({ editingKey = null, onEditText = () => {} }) {
  const selectedId = usePdfEditorStore((s) => s.selectedId);
  if (parseExistingKey(selectedId)) {
    return (
      <aside className="pe-props" aria-label="Properties" style={{ '--tool': '#b79cff' }}>
        <AnimatePresence mode="wait" initial={false}>
          <motion.div key={`existing-${selectedId}`} className="pe-props__inner"
            initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}>
            <ExistingPanel selectedKey={selectedId} editingKey={editingKey} onEditText={onEditText} />
          </motion.div>
        </AnimatePresence>
      </aside>
    );
  }
  return <AddedPanel />;
}

function AddedPanel() {
  const tool = usePdfEditorStore((s) => s.tool);
  const style = usePdfEditorStore((s) => s.style);
  const selected = usePdfEditorStore((s) => s.items.find((item) => item.id === s.selectedId));
  const { updateItem, setStyle, removeItem, duplicateItem } = usePdfEditorStore.getState();

  const kind = selected ? selected.type : tool;
  const info = TOOL_INFO[kind] || TOOL_INFO.select;
  const values = selected || style[kind] || {};
  const change = (patch) => {
    if (selected) updateItem(selected.id, patch);
    if (style[kind]) setStyle(kind, patch);   // The next new item matches the last one changed.
  };

  return (
    <aside className="pe-props" aria-label="Properties" style={{ '--tool': info.color }}>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div key={selected ? `item-${selected.id}` : `tool-${tool}`} className="pe-props__inner"
          initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}>
          <div className="pe-props__head">
            <span className="pe-props__icon"><info.icon size={18} /></span>
            <div>
              <h3>{selected ? `Selected ${info.noun}` : info.label}</h3>
              <p>{selected ? 'Changes apply to this item.' : info.hint}</p>
            </div>
          </div>
          <Controls kind={kind} values={values} change={change} />
          {kind === 'whiteout' && (
            <p className="pe-props__note"><Info size={14} /> White-out paints over what is underneath; the covered text is still inside the file. To remove text for real, click it with Select and press Delete.</p>
          )}
          {kind === 'image' && selected && <p className="pe-props__note"><Info size={14} /> Drag the corner to resize. Hold Shift to stretch freely.</p>}
          {selected && (
            <div className="pe-props__actions">
              <button type="button" className="ui-button ui-button--sm" onClick={() => duplicateItem(selected.id)}><Copy size={14} /> Duplicate</button>
              <button type="button" className="ui-button ui-button--sm ui-button--danger" onClick={() => removeItem(selected.id)}><Trash2 size={14} /> Delete</button>
            </div>
          )}
          {!selected && tool === 'select' && (
            <div className="pe-keys">
              <span className="pe-field__label"><Keyboard size={13} /> Shortcuts</span>
              <dl>
                <dt>Ctrl Z / Ctrl Y</dt><dd>Undo / redo</dd>
                <dt>Double-click</dt><dd>Type into the PDF's own text</dd>
                <dt>Enter</dt><dd>Edit the selected text</dd>
                <dt>Delete</dt><dd>Remove the selected item</dd>
                <dt>Arrows</dt><dd>Nudge (Shift for more)</dd>
                <dt>Ctrl D</dt><dd>Duplicate</dd>
                <dt>Ctrl S</dt><dd>Save</dd>
                <dt>V T I R E W H</dt><dd>Pick a tool</dd>
              </dl>
            </div>
          )}
        </motion.div>
      </AnimatePresence>
    </aside>
  );
}
