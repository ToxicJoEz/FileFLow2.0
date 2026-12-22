import React, { useLayoutEffect, useRef, useState } from 'react';
import { MotionConfig } from 'framer-motion';

/*
 * Skeleton loading that matches the real content to the pixel.
 *
 * Instead of hand-drawn grey boxes, a Skeleton renders the real component with stand-in data (usually the
 * last data this PC loaded, see utils/skeletonShape.js). Text is made invisible and a shimmer bar is drawn
 * over every line of text, every icon and every image, at the exact place the browser laid them out.
 * Cards, borders, gaps and heights are the real ones, so nothing moves when the real data arrives.
 *
 *   <Skeleton as="section" className="ui-panel home-activity" label="Loading your activity">…real markup…</Skeleton>
 *
 * Inside a Skeleton:
 *   data-skel-keep   keeps an element as it is (a card title that is already known)
 *   data-skel-block  draws one shimmer block over the whole element (a picture area)
 */
const ICON_MAX = 44;

function radiusOf(element, fallback) {
  const value = parseFloat(getComputedStyle(element).borderTopLeftRadius);
  return Number.isFinite(value) && value > 0 ? value : fallback;
}

function measure(root, content) {
  const origin = root.getBoundingClientRect();
  const shapes = [];
  const add = (rect, radius, clip) => {
    let { left, top, right, bottom } = rect;
    if (clip) { left = Math.max(left, clip.left); right = Math.min(right, clip.right); top = Math.max(top, clip.top); bottom = Math.min(bottom, clip.bottom); }
    if (right - left < 2 || bottom - top < 2) return;
    shapes.push({ x: left - origin.left, y: top - origin.top, w: right - left, h: bottom - top, r: radius });
  };
  const walker = document.createTreeWalker(content, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      if (node.nodeType === Node.TEXT_NODE) return node.nodeValue.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
      if (node.hasAttribute('data-skel-keep') || node.classList.contains('sr-only')) return NodeFilter.FILTER_REJECT;
      if (node.hasAttribute('data-skel-block') || node.tagName === 'IMG') return NodeFilter.FILTER_ACCEPT;
      if (node.tagName.toLowerCase() === 'svg') {
        const box = node.getBoundingClientRect();
        // Small pictures are icons: one block each. Charts keep their own (muted) look.
        return box.width <= ICON_MAX && box.height <= ICON_MAX ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
      }
      return NodeFilter.FILTER_SKIP;
    },
  });
  const range = document.createRange();
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node.nodeType === Node.TEXT_NODE) {
      const parent = node.parentElement;
      // Text cut off by its box (ellipsis) only gets a bar as wide as the visible part.
      const style = getComputedStyle(parent);
      const clip = style.overflow !== 'visible' || style.textOverflow === 'ellipsis' ? parent.getBoundingClientRect() : null;
      range.selectNodeContents(node);
      for (const line of range.getClientRects()) {
        // A bar a little shorter than the line, centred on it, reads as text.
        const height = Math.max(6, Math.round(line.height * 0.66));
        const top = line.top + (line.height - height) / 2;
        add({ left: line.left, right: line.right, top, bottom: top + height }, Math.min(6, height / 2), clip);
      }
    } else {
      const rect = node.getBoundingClientRect();
      const round = node.tagName.toLowerCase() === 'svg' ? Math.min(6, rect.width / 3) : radiusOf(node, 10);
      add(rect, round, null);
    }
  }
  return mergeLines(shapes);
}

// Text split over several nodes ("3", " of ", "5") becomes one bar, as it reads as one run of text.
function mergeLines(shapes) {
  const merged = [];
  for (const shape of shapes) {
    const last = merged[merged.length - 1];
    if (last && Math.abs(last.y - shape.y) < 2 && Math.abs(last.h - shape.h) < 2 && shape.x >= last.x - 1 && shape.x - (last.x + last.w) < 7 && last.h < 30) {
      last.w = Math.max(last.x + last.w, shape.x + shape.w) - last.x;
    } else merged.push({ ...shape });
  }
  return merged;
}

// When the real content replaces a skeleton, the shimmer bars fade out over it instead of
// vanishing in one frame, so loaded content never pops in. The skeleton matches the real
// layout, so a short-lived copy of its bars sits exactly over the arriving text.
function fadeAway(node) {
  try {
    if (!node?.isConnected || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
    const layer = node.querySelector('.ui-skeleton__layer');
    if (!layer || !layer.childElementCount) return;
    const rect = node.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    // Skip when the skeleton is not really on screen (e.g. Home still hidden behind the greeting).
    for (let el = node; el && el !== document.body; el = el.parentElement) {
      if (parseFloat(getComputedStyle(el).opacity) < 0.98 || el.closest('[inert]') === el) return;
    }
    const ghost = document.createElement('div');
    ghost.className = 'ui-skeleton-ghost';
    Object.assign(ghost.style, { left: `${rect.left}px`, top: `${rect.top}px`, width: `${rect.width}px`, height: `${rect.height}px` });
    // Stay inside the scrolling page so the bars never draw over the top bar.
    const scroller = node.closest('.workspace-scroll');
    if (scroller) {
      const box = scroller.getBoundingClientRect();
      const top = Math.max(0, box.top - rect.top), bottom = Math.max(0, rect.bottom - box.bottom);
      ghost.style.clipPath = `inset(${top}px 0 ${bottom}px 0)`;
    }
    ghost.appendChild(layer.cloneNode(true));
    document.body.appendChild(ghost);
    const done = () => ghost.remove();
    const animation = ghost.animate?.([{ opacity: 1 }, { opacity: 0 }], { duration: 380, easing: 'cubic-bezier(0.33, 0, 0.2, 1)', fill: 'forwards' });
    if (animation) animation.onfinish = done; else setTimeout(done, 0);
    setTimeout(done, 1000);
  } catch (e) { /* purely visual */ }
}

export default function Skeleton({ as: Tag = 'div', className = '', label = 'Loading…', style, children }) {
  const root = useRef(null);
  const content = useRef(null);
  const [shapes, setShapes] = useState([]);

  useLayoutEffect(() => {
    if (!root.current || !content.current) return undefined;
    let frame = 0;
    const update = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => { if (root.current) setShapes(measure(root.current, content.current)); });
    };
    setShapes(measure(root.current, content.current));
    update();
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(update);
    observer?.observe(root.current);
    // Web fonts and short entrance animations can still move text a little after the first paint.
    document.fonts?.ready?.then(update).catch(() => {});
    const late = [120, 400].map(delay => setTimeout(update, delay));
    const node = root.current;
    return () => {
      cancelAnimationFrame(frame); observer?.disconnect(); late.forEach(clearTimeout);
      fadeAway(node);
    };
  }, []);

  return (
    <Tag ref={root} className={`${className} ui-skeleton`.trim()} style={style} aria-busy="true">
      <span className="sr-only" role="status">{label}</span>
      {/* display: contents, so the real markup is laid out exactly as it would be without the skeleton. */}
      <div ref={content} className="ui-skeleton__content" aria-hidden="true" inert>
        <MotionConfig reducedMotion="always">{children}</MotionConfig>
      </div>
      <div className="ui-skeleton__layer" aria-hidden="true">
        {shapes.map((shape, index) => (
          <i key={index} style={{ left: shape.x, top: shape.y, width: shape.w, height: shape.h, borderRadius: shape.r }} />
        ))}
      </div>
    </Tag>
  );
}

/* A short run of text as a shimmer bar, for skeletons inside a sentence or a row. */
export function SkeletonText({ children, as: Tag = 'span', className = '' }) {
  return <Tag className={`${className} ui-skeleton-text`.trim()} aria-hidden="true">{children}</Tag>;
}
