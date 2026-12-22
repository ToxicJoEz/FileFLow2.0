import React, { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { motion, AnimatePresence, useReducedMotion } from 'framer-motion';
import { X } from 'lucide-react';

export default function Modal({ isOpen, onClose, title, children, showCloseButton = true, className = "" }) {
  const reduced = useReducedMotion();
  const panel = useRef(null);
  useEffect(() => {
    if (!isOpen) return undefined;
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const lastFocus = document.activeElement;
    // Move focus into the dialog so keyboard users land in it.
    const timer = setTimeout(() => panel.current?.querySelector('button, [href], input, select, textarea')?.focus(), 30);
    return () => { document.body.style.overflow = previous; clearTimeout(timer); lastFocus?.focus?.(); };
  }, [isOpen]);
  useEffect(() => {
    const handleEscape = event => { if (event.key === 'Escape' && isOpen && onClose) onClose(); };
    document.addEventListener('keydown', handleEscape);
    return () => document.removeEventListener('keydown', handleEscape);
  }, [isOpen, onClose]);

  return createPortal(<AnimatePresence>
    {isOpen && <div className="fixed inset-0 flex items-center justify-center px-4" style={{zIndex: 1000}}>
      <motion.div className="ui-modal-backdrop" initial={{opacity: 0}} animate={{opacity: 1}} exit={{opacity: 0}} transition={{duration: .16}} onClick={onClose}/>
      <motion.div ref={panel} role="dialog" aria-modal="true" aria-label={typeof title === 'string' ? title : undefined}
        initial={{opacity: 0, scale: reduced ? 1 : .96, y: reduced ? 0 : 10}} animate={{opacity: 1, scale: 1, y: 0}} exit={{opacity: 0, scale: reduced ? 1 : .97, y: reduced ? 0 : 6}}
        transition={{duration: .2, ease: [0.16, 1, 0.3, 1]}} className={`ui-modal workspace-modal ${className}`}>
        {(title || showCloseButton) && <div className="ui-modal__header">
          {title && <h2>{title}</h2>}
          {showCloseButton && onClose && <button type="button" onClick={onClose} aria-label="Close dialog" className="ui-icon-button" style={{marginLeft: 'auto'}}><X size={18}/></button>}
        </div>}
        <div className="ui-modal__body">{children}</div>
      </motion.div>
    </div>}
  </AnimatePresence>, document.body);
}
