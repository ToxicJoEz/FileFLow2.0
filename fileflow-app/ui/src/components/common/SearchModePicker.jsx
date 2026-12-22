import React from 'react';
import { motion, useReducedMotion } from 'framer-motion';
import { Brain, SpellCheck, TextSearch } from 'lucide-react';

// The three search types, each with its own colour (same as the history cards):
// Standard purple, Fuzzy amber, Semantic blue. The colour is set by the `sm-mode--*` class
// and eases from one to the next (see .sm-tone in _ui.scss).
export const SEARCH_MODES = [
  { key: 'standard', label: 'Standard', hint: 'Exact words', icon: TextSearch,
    about: 'Finds the exact words you type.', placeholder: 'Type the words to find inside your files…' },
  { key: 'fuzzy', label: 'Fuzzy', hint: 'Forgives typos', icon: SpellCheck,
    about: 'Also finds words that are misspelled, in your search or in the file.', placeholder: 'Type words, spelling mistakes are fine…' },
  { key: 'semantic', label: 'Semantic', hint: 'By meaning', icon: Brain,
    about: 'Finds passages by meaning, even when none of your words are in them. Arabic and English.', placeholder: 'Describe what you are looking for…' },
];
export const modeInfo = key => SEARCH_MODES.find(mode => mode.key === key) || SEARCH_MODES[0];

export default function SearchModePicker({ value, onChange, id = 'search-mode', disabled = false, hints = true, className = '' }) {
  const reduced = useReducedMotion();
  const glide = reduced ? { duration: 0 } : { type: 'tween', duration: 0.55, ease: [0.45, 0, 0.15, 1] };
  return <div className={`sm-picker ${className}`} role="radiogroup" aria-label="Search type">
    {SEARCH_MODES.map(mode => {
      const Icon = mode.icon;
      const on = mode.key === value;
      return <button key={mode.key} type="button" role="radio" aria-checked={on} disabled={disabled}
        className={`sm-picker__item sm-picker__item--${mode.key}${on ? ' is-on' : ''}`} onClick={() => onChange(mode.key)} title={mode.hint}>
        {on && <motion.span layoutId={`${id}-pill`} className="sm-picker__pill" transition={glide}/>}
        <span className="sm-picker__label"><Icon size={15} aria-hidden="true"/>{mode.label}{hints && <small>{mode.hint}</small>}</span>
      </button>;
    })}
  </div>;
}
