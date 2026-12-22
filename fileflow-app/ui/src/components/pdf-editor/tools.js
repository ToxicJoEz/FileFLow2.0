import { Circle, Eraser, Highlighter, ImagePlus, MousePointer2, Square, Strikethrough, Type, Underline } from 'lucide-react';

// Each tool has its own colour so the toolbar reads at a glance.
export const TOOL_INFO = {
  select: { label: 'Select', noun: 'item', icon: MousePointer2, key: 'v', color: '#b9a2ff', hint: "Click anything on the page (the PDF's own text, pictures and shapes, or what you added) to change, move or delete it." },
  text: { label: 'Add text', noun: 'text', icon: Type, key: 't', color: '#f7c51e', hint: 'Click anywhere on a page and start typing. Double-click text later to change it.' },
  image: { label: 'Add image', noun: 'image', icon: ImagePlus, key: 'i', color: '#34d399', hint: 'Click on a page where the image should go, then pick a picture or a signature.' },
  rect: { label: 'Box', noun: 'box', icon: Square, key: 'r', color: '#60a5fa', hint: 'Drag on a page to draw a box, or click to drop one.' },
  ellipse: { label: 'Circle', noun: 'circle', icon: Circle, key: 'e', color: '#f472b6', hint: 'Drag on a page to draw a circle or oval.' },
  whiteout: { label: 'White-out', noun: 'white-out', icon: Eraser, key: 'w', color: '#e5e7eb', hint: 'Drag over something to paint it white.' },
  highlight: { label: 'Highlight', noun: 'highlight', icon: Highlighter, key: 'h', color: '#fde047', hint: 'Drag across words to highlight them.' },
  underline: { label: 'Underline', noun: 'underline', icon: Underline, key: 'u', color: '#38bdf8', hint: 'Drag across words to underline them.' },
  strike: { label: 'Strike out', noun: 'strike-out', icon: Strikethrough, key: 's', color: '#f87171', hint: 'Drag across words to cross them out.' },
};

export const TOOL_GROUPS = [
  ['select'],
  ['text', 'image'],
  ['rect', 'ellipse', 'whiteout'],
  ['highlight', 'underline', 'strike'],
];
