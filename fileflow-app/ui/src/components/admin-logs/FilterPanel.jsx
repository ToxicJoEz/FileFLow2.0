import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, motion } from 'framer-motion';
import { SlidersHorizontal, X, RotateCcw } from 'lucide-react';
import CustomSelect from '../common/Select';
import { activeChips, filterGroupsFor, formatLabel, label, quickFiltersFor } from './logFormat';

function Segmented({filter, value, onChange}) {
  return <div className="al-segmented" role="group" aria-label={filter.label}>
    <span className="al-segmented__label">{filter.label}</span>
    <div className="al-segmented__options">
      {['', ...filter.options].map(option => <button key={option || 'all'} type="button" aria-pressed={value === option}
        className={`al-segmented__option${option ? ` al-mode--${option}` : ''}`} onClick={() => onChange(filter.key, option)}>
        {option ? label(option) : 'All'}
      </button>)}
    </div>
  </div>;
}

function ChoiceField({filter, value, onChange, facets}) {
  const options = filter.facet ? (facets?.[filter.facet] || []) : filter.options;
  const display = option => filter.format ? formatLabel(option) : filter.raw || filter.facet ? option : label(option);
  return <div className="al-field">
    <span className="al-field__label" id={`al-filter-${filter.key}`}>{filter.label}</span>
    <CustomSelect value={value} aria-label={filter.label} onChange={event => onChange(filter.key, event.target.value)}>
      <option value="">Any</option>
      {value && !options.includes(value) && <option value={value}>{display(value)}</option>}
      {options.map(option => <option key={option} value={option}>{display(option)}</option>)}
    </CustomSelect>
  </div>;
}

function TextField({filter, value, onChange}) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  const valid = !draft || filter.pattern.test(draft.trim());
  const apply = () => { if (valid && draft.trim() !== value) onChange(filter.key, draft.trim()); };
  return <label className="al-field">
    <span className="al-field__label">{filter.label}</span>
    <input className={`al-input${valid ? '' : ' al-input--invalid'}`} value={draft} placeholder={filter.placeholder} spellCheck={false}
      aria-invalid={!valid} onChange={event => setDraft(event.target.value)} onBlur={apply}
      onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); apply(); } }}/>
    {!valid && <small className="al-field__error">Check the format: {filter.placeholder}.</small>}
  </label>;
}

function RangeField({filter, filters, onChange}) {
  const keys = [`min${filter.key}`, `max${filter.key}`];
  const [draft, setDraft] = useState(keys.map(key => filters[key]));
  useEffect(() => setDraft(keys.map(key => filters[key])), [filters[keys[0]], filters[keys[1]]]);
  const apply = index => {
    const text = String(draft[index] ?? '').trim();
    if (text === filters[keys[index]] || (text && !(Number(text) >= 0))) return;
    onChange(keys[index], text);
  };
  return <fieldset className="al-field al-field--range">
    <legend className="al-field__label">{filter.label}</legend>
    <div className="al-range">
      {['From', 'To'].map((word, index) => <input key={word} className="al-input" type="number" min="0" step="any" inputMode="decimal"
        aria-label={`${filter.label} ${word.toLowerCase()}`} placeholder={word === 'From' ? 'Min' : 'Max'} value={draft[index] ?? ''}
        onChange={event => setDraft(previous => previous.map((item, position) => position === index ? event.target.value : item))}
        onBlur={() => apply(index)} onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); apply(index); } }}/>)}
      {filter.unit && <span className="al-range__unit">{filter.unit}</span>}
    </div>
  </fieldset>;
}

export function QuickFilters({area = 'search', filters, onChange, onOpen, advancedCount}) {
  const [first, second, outcome] = quickFiltersFor(area);
  return <div className="al-quickbar">
    <Segmented filter={first} value={filters[first.key]} onChange={onChange}/>
    <Segmented filter={second} value={filters[second.key]} onChange={onChange}/>
    <div className="al-quickbar__outcome"><ChoiceField filter={outcome} value={filters[outcome.key]} onChange={onChange}/></div>
    <button type="button" className="ui-button al-button--filters" onClick={onOpen} aria-haspopup="dialog">
      <SlidersHorizontal size={16}/> All filters{advancedCount ? <span className="al-count">{advancedCount}</span> : null}
    </button>
  </div>;
}

export function ActiveChips({filters, onChange, onClear}) {
  const chips = activeChips(filters);
  if (!chips.length) return null;
  return <div className="al-chips" aria-label="Active filters">
    {chips.map(chip => <button type="button" key={chip.key} className="al-chip" onClick={() => onChange(chip.key, '')} aria-label={`Remove filter ${chip.text}`}>
      {chip.text}<X size={13} aria-hidden="true"/>
    </button>)}
    <button type="button" className="al-chip al-chip--clear" onClick={onClear}><RotateCcw size={13} aria-hidden="true"/> Clear all</button>
  </div>;
}

export function FilterDrawer({area = 'search', open, onClose, filters, onChange, onClear, facets, matching}) {
  useEffect(() => {
    if (!open) return undefined;
    const close = event => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [open, onClose]);
  // Rendered on <body> so the drawer sits above the app's top bar and floating controls.
  return createPortal(<AnimatePresence>{open && <motion.div className="al-overlay" initial={{opacity: 0}} animate={{opacity: 1}} exit={{opacity: 0}}
    transition={{duration: .15}} onMouseDown={event => { if (event.target === event.currentTarget) onClose(); }}>
    <motion.aside className="al-drawer" role="dialog" aria-modal="true" aria-label="All filters"
      initial={{x: 40, opacity: 0}} animate={{x: 0, opacity: 1}} exit={{x: 40, opacity: 0}} transition={{duration: .18, ease: 'easeOut'}}>
      <header className="al-drawer__header">
        <div><h2>All filters</h2><p>Changes apply right away. {matching != null && <strong>{matching.toLocaleString()} matching records</strong>}</p></div>
        <button type="button" className="ui-icon-button" onClick={onClose} aria-label="Close filters" autoFocus><X size={18}/></button>
      </header>
      <div className="al-drawer__body">
        {filterGroupsFor(area).map(group => <section key={group.title} className="al-drawer__group">
          <h3>{group.title}</h3>
          <div className="al-drawer__grid">
            {group.filters.map(filter => filter.range ? <RangeField key={filter.key} filter={filter} filters={filters} onChange={onChange}/> :
              filter.text ? <TextField key={filter.key} filter={filter} value={filters[filter.key]} onChange={onChange}/> :
                <ChoiceField key={filter.key} filter={filter} value={filters[filter.key]} onChange={onChange} facets={facets}/>)}
          </div>
        </section>)}
      </div>
      <footer className="al-drawer__footer">
        <button type="button" className="ui-button ui-button--ghost" onClick={onClear}><RotateCcw size={15}/> Clear all</button>
        <button type="button" className="ui-button ui-button--gold" onClick={onClose}>Show results</button>
      </footer>
    </motion.aside>
  </motion.div>}</AnimatePresence>, document.body);
}
