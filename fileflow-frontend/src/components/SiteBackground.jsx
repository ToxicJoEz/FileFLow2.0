import React, { useEffect } from 'react';

// The desktop app's background (fileflow-app/ui/src/components/AppBackground.jsx): black, a faint
// violet grid and slow glows. On top, the grid lights up softly around the pointer, and any
// card marked .spot gets a glow that follows the pointer (both through CSS variables, one rAF).
// Cards that get the pointer glow.
const SPOT = '.spot, .card, .plan-card, .faq-item, .post-card, .featured-post, .team-card, .val-card, .channel-card, .road-item, .cat-card, .sidebar-box, .contact-form-box, .feat-card, .text-card, .compact-card';

export default function SiteBackground() {
  useEffect(() => {
    const fine = window.matchMedia('(pointer: fine)').matches;
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!fine || still) return undefined;
    const root = document.documentElement;
    let frame = 0; let last = null; let lastCard = null;
    const apply = () => {
      frame = 0;
      if (!last) return;
      root.style.setProperty('--mx', `${last.clientX}px`);
      root.style.setProperty('--my', `${last.clientY}px`);
      const card = last.target instanceof Element ? last.target.closest(SPOT) : null;
      if (lastCard && lastCard !== card) lastCard.classList.remove('is-lit');
      if (card) {
        const r = card.getBoundingClientRect();
        card.style.setProperty('--sx', `${last.clientX - r.left}px`);
        card.style.setProperty('--sy', `${last.clientY - r.top}px`);
        card.classList.add('is-lit');
      }
      lastCard = card;
    };
    const onMove = (e) => { last = e; root.classList.add('has-pointer'); if (!frame) frame = requestAnimationFrame(apply); };
    const onLeave = () => { root.classList.remove('has-pointer'); if (lastCard) lastCard.classList.remove('is-lit'); };
    window.addEventListener('pointermove', onMove, { passive: true });
    document.addEventListener('pointerleave', onLeave);
    return () => { window.removeEventListener('pointermove', onMove); document.removeEventListener('pointerleave', onLeave); cancelAnimationFrame(frame); };
  }, []);

  return (
    <div className="site-bg" aria-hidden="true">
      <div className="site-bg__grid" />
      <div className="site-bg__lit" />
      <div className="site-bg__glow site-bg__glow--1" />
      <div className="site-bg__glow site-bg__glow--2" />
      <div className="site-bg__glow site-bg__glow--3" />
    </div>
  );
}
