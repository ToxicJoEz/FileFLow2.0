import React, { useEffect, useId, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import '../styles/components/_custom-select.scss';

/*
 * Dropdown that looks like the app's, but behaves like a native select for keyboards and screen readers:
 * the trigger is a real button, the list is a listbox, arrows / Home / End move, Enter or Space picks,
 * Escape closes and gives focus back. Pass `id` (and a <label htmlFor={id}>) or `ariaLabel`.
 */
export default function CustomSelect({ options, name, value, onChange, onBlur, placeholder, className, style, id, ariaLabel, ariaLabelledBy }) {
  const [isOpen, setIsOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const containerRef = useRef(null);
  const triggerRef = useRef(null);
  const autoId = useId();
  const triggerId = id || `${autoId}-select`;
  const listId = `${triggerId}-list`;

  const norm = options.map((o) => (typeof o === 'string' ? { value: o, label: o } : o));
  const selectedIndex = norm.findIndex((o) => o.value === value);
  const displayValue = selectedIndex >= 0 ? norm[selectedIndex].label : (value || placeholder || 'Select option...');

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (containerRef.current && !containerRef.current.contains(event.target) && isOpen) {
        setIsOpen(false);
        if (onBlur) onBlur({ target: { name } });
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [name, onBlur, isOpen]);

  const open = () => { setActive(selectedIndex >= 0 ? selectedIndex : 0); setIsOpen(true); };
  const close = (refocus = true) => {
    setIsOpen(false);
    if (refocus) triggerRef.current?.focus();
  };

  const handleSelect = (index) => {
    const option = norm[index];
    if (!option) return;
    onChange({ target: { name, value: option.value } });
    close();
  };

  const onKeyDown = (e) => {
    if (!isOpen) {
      if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(e.key)) { e.preventDefault(); open(); }
      return;
    }
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive((i) => Math.min(norm.length - 1, i + 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((i) => Math.max(0, i - 1)); }
    else if (e.key === 'Home') { e.preventDefault(); setActive(0); }
    else if (e.key === 'End') { e.preventDefault(); setActive(norm.length - 1); }
    else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); handleSelect(active); }
    else if (e.key === 'Escape') { e.preventDefault(); close(); }
    else if (e.key === 'Tab') { setIsOpen(false); }
  };

  return (
    <div className={`custom-select-container ${className || ''}`} ref={containerRef} style={style}>
      <button
        ref={triggerRef}
        id={triggerId}
        type="button"
        className={`input custom-select-trigger ${isOpen ? 'open' : ''}`}
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        aria-controls={isOpen ? listId : undefined}
        aria-label={ariaLabel}
        aria-labelledby={ariaLabelledBy}
        aria-activedescendant={isOpen && active >= 0 ? `${listId}-${active}` : undefined}
        onClick={() => (isOpen ? close(false) : open())}
        onKeyDown={onKeyDown}
      >
        <span className="custom-select-value">{displayValue}</span>
        <ChevronDown size={16} className={`custom-select-icon ${isOpen ? 'open' : ''}`} aria-hidden="true" />
      </button>

      <AnimatePresence>
        {isOpen && (
          <motion.ul
            id={listId}
            role="listbox"
            aria-labelledby={ariaLabelledBy || triggerId}
            className="custom-select-dropdown"
            initial={{ opacity: 0, y: -10, scaleY: 0.95 }}
            animate={{ opacity: 1, y: 0, scaleY: 1 }}
            exit={{ opacity: 0, y: -10, scaleY: 0.95 }}
            transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }}
            style={{ transformOrigin: 'top center' }}
          >
            {norm.map((option, idx) => (
              <li
                key={option.value}
                id={`${listId}-${idx}`}
                role="option"
                aria-selected={idx === selectedIndex}
                className={`custom-select-option ${idx === selectedIndex ? 'selected' : ''} ${idx === active ? 'is-active' : ''}`}
                onMouseEnter={() => setActive(idx)}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => handleSelect(idx)}
              >
                {option.label}
              </li>
            ))}
          </motion.ul>
        )}
      </AnimatePresence>
    </div>
  );
}
