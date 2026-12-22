// Small form controls shared by the Bulk Edit rule and step cards.
import React, { useEffect, useState } from 'react';
import { SWATCHES } from '../pdf-editor/pdfEditorUtils';
import { POSITIONS, positionLabel } from './bulkUtils';

export function Field({ label, hint, children, wide = false, className = '' }) {
  return (
    <label className={`be-field${wide ? ' be-field--wide' : ''} ${className}`}>
      <span className="be-field__label">{label}{hint && <em>{hint}</em>}</span>
      {children}
    </label>
  );
}

export function Group({ label, hint, children, wide = false, className = '' }) {
  return (
    <div className={`be-field${wide ? ' be-field--wide' : ''} ${className}`} role="group" aria-label={label}>
      <span className="be-field__label">{label}{hint && <em>{hint}</em>}</span>
      {children}
    </div>
  );
}

// Segmented buttons. options: [{value, label, title}]
export function Segment({ value, options, onChange, small = false, label }) {
  return (
    <div className={`be-seg${small ? ' be-seg--sm' : ''}`} role="radiogroup" aria-label={label}>
      {options.map((option) => (
        <button key={String(option.value)} type="button" role="radio" aria-checked={value === option.value}
          className={value === option.value ? 'is-active' : ''} title={option.title || undefined}
          onClick={() => onChange(option.value)}>
          {option.icon && <option.icon size={14} />}{option.label}
        </button>
      ))}
    </div>
  );
}

export const TRI = [
  { value: null, label: 'Any' },
  { value: true, label: 'Yes' },
  { value: false, label: 'No' },
];
export const KEEP_TRI = [
  { value: null, label: 'Keep' },
  { value: true, label: 'On' },
  { value: false, label: 'Off' },
];

// A number box that only reports finished numbers (empty stays allowed).
export function NumberBox({ value, onChange, min, max, step = 1, suffix, placeholder, width, label }) {
  const [draft, setDraft] = useState(value === '' || value === null || value === undefined ? '' : String(value));
  useEffect(() => { setDraft(value === '' || value === null || value === undefined ? '' : String(value)); }, [value]);
  const commit = (text) => {
    if (text.trim() === '') { onChange(''); return; }
    let number = Number(text.replace(',', '.'));
    if (!Number.isFinite(number)) { setDraft(value === '' ? '' : String(value)); return; }
    if (min !== undefined) number = Math.max(min, number);
    if (max !== undefined) number = Math.min(max, number);
    onChange(number);
    setDraft(String(number));
  };
  return (
    <span className="be-num" style={width ? { width } : undefined}>
      <input className="be-input" value={draft} inputMode="decimal" placeholder={placeholder} aria-label={label}
        onChange={(e) => setDraft(e.target.value)} onBlur={() => commit(draft)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') commit(draft);
          if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
            e.preventDefault();
            const base = Number(draft || 0) || 0;
            commit(String(Math.round((base + (e.key === 'ArrowUp' ? step : -step)) * 100) / 100));
          }
        }} />
      {suffix && <span className="be-num__suffix">{suffix}</span>}
    </span>
  );
}

export function TextBox({ value, onChange, placeholder, label, list, mono = false, autoFocus = false }) {
  return (
    <input className={`be-input${mono ? ' be-input--mono' : ''}`} value={value ?? ''} placeholder={placeholder} aria-label={label}
      list={list} autoFocus={autoFocus} spellCheck={false} onChange={(e) => onChange(e.target.value)} />
  );
}

export function Colour({ value, onChange, allowNone = true, noneLabel = 'Any' }) {
  return (
    <div className="be-swatches">
      {allowNone && (
        <button type="button" className={`be-swatch be-swatch--none${!value ? ' is-active' : ''}`} onClick={() => onChange('')} title={noneLabel}>
          <span>{noneLabel}</span>
        </button>
      )}
      {SWATCHES.slice(0, 8).map((colour) => (
        <button key={colour} type="button" className={`be-swatch${value?.toLowerCase() === colour ? ' is-active' : ''}`}
          style={{ '--swatch': colour }} onClick={() => onChange(colour)} aria-label={`Colour ${colour}`} title={colour} />
      ))}
      <label className={`be-swatch be-swatch--custom${value && !SWATCHES.includes(value.toLowerCase()) ? ' is-active' : ''}`}
        style={value && !SWATCHES.includes(value.toLowerCase()) ? { '--swatch': value } : undefined} title="Any colour">
        <input type="color" value={value || '#000000'} onChange={(e) => onChange(e.target.value)} aria-label="Pick any colour" />
      </label>
    </div>
  );
}

export function PositionGrid({ value, onChange }) {
  return (
    <div className="be-pos" role="radiogroup" aria-label="Position">
      {POSITIONS.map((position) => (
        <button key={position} type="button" role="radio" aria-checked={value === position} title={positionLabel(position).replace('at ', '')}
          className={value === position ? 'is-active' : ''} onClick={() => onChange(position)}>
          <span />
        </button>
      ))}
    </div>
  );
}

export function PagesBox({ value, onChange, placeholder = 'All pages' }) {
  return (
    <TextBox value={value} onChange={onChange} placeholder={placeholder} label="Pages" />
  );
}

export const PAGES_HINT = 'e.g. 1-3, 5, 8-, odd, even, first, last';

export function Slider({ value, onChange, min = 0, max = 1, step = 0.01, format = (v) => `${Math.round(v * 100)}%`, label }) {
  return (
    <span className="be-slider">
      <input type="range" min={min} max={max} step={step} value={value} aria-label={label}
        onChange={(e) => onChange(Number(e.target.value))} style={{ '--fill': `${((value - min) / (max - min)) * 100}%` }} />
      <output>{format(value)}</output>
    </span>
  );
}

// Progress of the engine: "Finding… 34 of 176 pages" with a bar (indeterminate until the first count).
export function Progress({ label, done = 0, total = 0, compact = false }) {
  const share = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : null;
  return (
    <div className={`be-progressline${compact ? ' is-compact' : ''}`} role="status" aria-live="polite">
      <div className="be-progressline__text">
        <span>{label}</span>
        {total > 0 && <em>{done} of {total} pages</em>}
      </div>
      <div className={`be-progressline__bar${share === null ? ' is-busy' : ''}`}><i style={share === null ? undefined : { width: `${share}%` }} /></div>
    </div>
  );
}
