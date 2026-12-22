import React, { useState, useRef, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { ChevronDown, Check } from 'lucide-react';

export default function Dropdown({ options, value, onChange, className = "", placeholder = "Select option", isMulti = false, disabled = false, ariaLabel }) {
  const [isOpen, setIsOpen] = useState(false);
  const dropdownRef = useRef(null);
  const [opensAbove,setOpensAbove] = useState(false);
  useEffect(()=>{
    if(!isOpen)return;
    const place=()=>setOpensAbove(dropdownRef.current?.getBoundingClientRect().bottom > window.innerHeight-320);
    place();window.addEventListener('resize',place);
    return ()=>window.removeEventListener('resize',place);
  },[isOpen]);

  // For multi-select, value is an array of selected values.
  const isSelected = (optValue) => isMulti ? Array.isArray(value) && value.includes(optValue) : optValue === value;

  const getDisplayLabel = () => {
    if (isMulti) {
      if (!Array.isArray(value) || value.length === 0) return placeholder;
      if (value.length === 1) {
        const opt = options.find(opt => opt.value === value[0]);
        return opt ? opt.label : placeholder;
      }
      // If "All" is selected (assuming its value is 0 and label is "All Supported Files")
      const allOpt = options.find(opt => opt.value === 0);
      if (value.includes(0) && allOpt) return allOpt.label;
      return value.length + ' selected';
    } else {
      const selectedOption = options.find(opt => opt.value === value);
      return selectedOption ? selectedOption.label : placeholder;
    }
  };

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target)) {
        setIsOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleOptionClick = (optValue) => {
    if (isMulti) {
      onChange(optValue); // The parent handles the array logic (toggle, exclusive All, etc)
    } else {
      onChange(optValue);
      setIsOpen(false);
      dropdownRef.current?.querySelector('button')?.focus();
    }
  };

  return (
    <div className={`relative ui-dropdown ${isOpen ? 'is-open' : ''} ${className}`} ref={dropdownRef} onKeyDown={event=>{
      if(event.key==='Escape'){event.preventDefault();setIsOpen(false);dropdownRef.current?.querySelector('button')?.focus();}
      if(event.key==='ArrowDown'||event.key==='ArrowUp'){
        event.preventDefault();
        if(!isOpen){setIsOpen(true);return;}
        const buttons=[...dropdownRef.current.querySelectorAll('[role="option"]')];
        const index=buttons.indexOf(document.activeElement);
        buttons[(index+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length]?.focus();
      }
    }}>
      <button
        disabled={disabled}
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className={`ui-dropdown__trigger w-full h-full flex items-center justify-between gap-2 bg-[var(--bg-input)] border ${isOpen ? 'border-[#8735a8] text-white' : 'border-[var(--border-default)] text-[var(--text-muted)] hover:text-white hover:bg-[var(--border-default)]'} text-sm font-normal rounded-lg px-4 transition-all outline-none`}
      >
        <span className="truncate">{getDisplayLabel()}</span>
        <ChevronDown size={14} className={`shrink-0 transition-transform duration-200 ${isOpen ? 'rotate-180 text-white' : 'text-[var(--text-muted)]'}`} />
      </button>

      <AnimatePresence>
        {isOpen && (
          <motion.div
            style={opensAbove ? {top:'auto',bottom:'calc(100% + 6px)'} : undefined}
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -5 }}
            transition={{ duration: 0.15 }}
            className="ui-dropdown__menu absolute z-50 top-[calc(100%+6px)] left-0 w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-lg overflow-hidden"
          >
            <div role="listbox" aria-multiselectable={isMulti||undefined} className="max-h-[300px] overflow-y-auto custom-scrollbar p-1.5 flex flex-col gap-1">
              {options.map((option, idx) => {
                const selected = isSelected(option.value);
                return (
                  <button
                    key={idx}
                    role="option"
                    aria-selected={selected}
                    type="button"
                    onClick={() => handleOptionClick(option.value)}
                    className={`flex items-center justify-between w-full text-left px-3 py-2 text-sm font-normal rounded-md transition-colors ${selected ? 'palette-option-selected' : 'text-[var(--text-secondary)] hover:bg-[var(--border-default)] hover:text-white'}`}
                  >
                    <span className="truncate pr-2">{option.label}</span>
                    {selected && <Check size={14} className="shrink-0" />}
                  </button>
                );
              })}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
