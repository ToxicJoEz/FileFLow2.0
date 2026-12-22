// Bulk PDF Edit: defaults, templates and plain-English summaries for rules and page steps.
import {
  Type, Replace, Trash2, CaseSensitive, Hash, Droplets, Stamp, RotateCw, FileX2, Tags, Move,
} from 'lucide-react';

export const uid = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
export const CM = 72 / 2.54;
export const MM = 72 / 25.4;

export const BLANK_FIND = {
  text: '', textMode: 'contains', matchCase: false, wholeWord: false,
  font: '', size: { op: 'any', value: '', value2: '' }, color: '', bold: null, italic: null,
  area: 'any', areaSize: 2.5, areaBox: [0, 0, 100, 15], pages: '', lines: 'any',
};
export const BLANK_ACT = {
  size: { mode: 'none', value: '' }, color: '', font: '', bold: null, italic: null,
  replaceOn: false, replace: '', delete: false, move: { dx: 0, dy: 0 },
};

// Each rule makes ONE kind of change, so every change lives in exactly one place.
export const RULE_TEMPLATES = [
  { key: 'replace', color: '#7ea6e0', label: 'Replace words', icon: Replace, hint: 'Swap a word, name, date or email everywhere',
    find: {}, act: { replace: '' } },
  { key: 'format', color: '#a993e0', label: 'Format text', icon: CaseSensitive, hint: 'Change size, colour, font, bold or italic, in one go',
    find: {}, act: {} },
  { key: 'move', color: '#79b98a', label: 'Move text', icon: Move, hint: 'Shift matching text up, down or sideways',
    find: {}, act: { move: { dx: 0, dy: -5 } } },
  { key: 'delete', color: '#e07c7c', label: 'Delete text', icon: Trash2, hint: 'Remove a word, a stamp like DRAFT, or a footer',
    find: {}, act: { delete: true } },
];

// Rules saved before rule kinds existed.
const OLD_KINDS = { headings: 'format', blank: 'format', resize: 'format', recolour: 'format', font: 'format', style: 'format' };
export const ruleKind = (rule) => {
  const key = OLD_KINDS[rule.template] || rule.template;
  return RULE_TEMPLATES.some((t) => t.key === key) ? key : 'format';
};
export const ruleTemplate = (rule) => RULE_TEMPLATES.find((t) => t.key === ruleKind(rule));

export function newRule(template = 'format') {
  const spec = RULE_TEMPLATES.find((t) => t.key === (OLD_KINDS[template] || template)) || RULE_TEMPLATES[1];
  return {
    // applied: false = the rule only finds and marks; nothing changes until Apply change is pressed.
    id: uid(), title: '', template: spec.key, off: false, open: true, applied: false,
    find: { ...structuredClone(BLANK_FIND), ...structuredClone(spec.find) },
    act: { ...structuredClone(BLANK_ACT), ...structuredClone(spec.act) },
  };
}

export const POSITIONS = [
  'top-left', 'top-center', 'top-right',
  'middle-left', 'center', 'middle-right',
  'bottom-left', 'bottom-center', 'bottom-right',
];

export const NUMBER_FORMATS = [
  { label: '1', text: '{page}' },
  { label: 'Page 1', text: 'Page {page}' },
  { label: 'Page 1 of 9', text: 'Page {page} of {pages}' },
  { label: '1 / 9', text: '{page} / {pages}' },
  { label: '- 1 -', text: '- {page} -' },
];

export const ACTION_KINDS = {
  text: { color: '#7ea6e0', label: 'Header or footer', icon: Type, hint: 'Text on every page: a title, a date, a file name' },
  pageNumbers: { color: '#a993e0', label: 'Page numbers', icon: Hash, hint: '“Page 1 of 9” in a corner of each page' },
  watermark: { color: '#5fb8ac', label: 'Watermark', icon: Droplets, hint: 'See-through text across the page, like DRAFT' },
  stamp: { color: '#d9a45f', label: 'Stamp a picture', icon: Stamp, hint: 'A logo, signature or “PAID” stamp' },
  rotate: { color: '#79b98a', label: 'Rotate pages', icon: RotateCw, hint: 'Turn some or all pages' },
  deletePages: { color: '#e07c7c', label: 'Delete pages', icon: FileX2, hint: 'Remove pages, like a cover or the last page' },
  metadata: { color: '#9aa3b5', label: 'Document properties', icon: Tags, hint: 'Clean or set the title, author and more' },
};

export function newAction(kind) {
  const base = { id: uid(), kind, off: false, open: true, pages: '' };
  switch (kind) {
    case 'text':
      return { ...base, text: '{file}', position: 'top-right', font: 'helvetica', size: 9, bold: false, italic: false, margin: 1, opacity: 1, start: 1 };
    case 'pageNumbers':
      return { ...base, text: 'Page {page} of {pages}', position: 'bottom-center', font: 'helvetica', size: 9, bold: false, italic: false, margin: 1, opacity: 1, start: 1 };
    case 'watermark':
      return { ...base, text: 'DRAFT', font: 'helvetica', size: 0, opacity: 0.18, angle: 45, bold: true, layer: 'over' };
    case 'stamp':
      return { ...base, image: '', preview: '', imageName: '', position: 'top-right', x: 85, y: 8, width: 3.5, margin: 1, opacity: 1 };
    case 'rotate':
      return { ...base, angle: 90 };
    case 'deletePages':
      return { ...base, pages: '1' };
    case 'metadata':
      return { ...base, mode: 'clean', title: '', author: '', subject: '', keywords: '' };
    default:
      return base;
  }
}

// The screen keeps friendly units (cm, mm); the engine works in points.
export function toEngineAction(action) {
  const out = { ...action };
  if ('margin' in out) out.margin = Number(out.margin || 0) * CM;
  if (out.kind === 'stamp') out.width = Number(out.width || 0) * CM;
  return out;
}

// The one change a rule makes, in engine terms (null = nothing chosen yet).
export function ruleChange(rule) {
  const act = rule.act || {};
  switch (ruleKind(rule)) {
    case 'replace': return act.replace ? { replace: act.replace, replaceOn: true } : null;
    case 'format': {
      // Every setting left on "Keep" stays as it is; only the ones chosen change.
      const out = {};
      const size = act.size || {};
      if (size.mode && size.mode !== 'none' && size.value !== '' && size.value != null) out.size = { mode: size.mode, value: Number(size.value) };
      if (act.color) out.color = act.color;
      if (act.font) out.font = act.font;
      if (act.bold === true || act.bold === false) out.bold = act.bold;
      if (act.italic === true || act.italic === false) out.italic = act.italic;
      return Object.keys(out).length ? out : null;
    }
    case 'move': {
      const dx = Number(act.move?.dx || 0) * MM;
      const dy = Number(act.move?.dy || 0) * MM;
      return dx || dy ? { move: { dx, dy } } : null;
    }
    case 'delete': return { delete: true };
    default: return null;
  }
}
export const hasChange = (rule) => ruleChange(rule) !== null;

export function toEngineRule(rule) {
  const find = { ...rule.find };
  const size = find.size || {};
  find.size = size.op && size.op !== 'any' && size.value !== '' ? { op: size.op, value: Number(size.value), value2: size.value2 === '' ? undefined : Number(size.value2) } : null;
  if (find.bold === null) delete find.bold;
  if (find.italic === null) delete find.italic;
  if (!find.color) delete find.color;
  const act = ruleChange(rule);
  return { find, act: act || {}, label: rule.title, findOnly: !rule.applied || !act };
}

// latestId (preview only): the rule applied last, so the preview can highlight what it changed.
export function engineRecipe({ rules, actions, overlap }, latestId = null) {
  return {
    overlap,
    rules: rules.filter((r) => !r.off).map((r) => {
      const out = toEngineRule(r);
      return latestId && r.id === latestId && !out.findOnly ? { ...out, latest: true } : out;
    }),
    actions: actions.filter((a) => !a.off).map(({ id: _id, open: _open, preview: _preview, imageName: _name, ...rest }) => toEngineAction(rest)),
  };
}

const fmt = (n) => (Math.round(Number(n) * 10) / 10).toString();

// "Bold one-line text at 12 pt" -> plain English for the rule's header.
export function describeFind(find) {
  const bits = [];
  if (find.text) {
    const how = { contains: 'containing', exact: 'exactly', starts: 'starting with', regex: 'matching pattern' }[find.textMode] || 'containing';
    bits.push(`text ${how} “${find.text.length > 28 ? `${find.text.slice(0, 26)}…` : find.text}”`);
  }
  const style = [];
  if (find.bold === true) style.push('bold');
  if (find.bold === false) style.push('not bold');
  if (find.italic === true) style.push('italic');
  if (find.font) style.push(find.font);
  const size = find.size || {};
  if (size.op && size.op !== 'any' && size.value !== '') {
    const sym = { eq: '', gt: 'over ', lt: 'under ', gte: 'at least ', lte: 'at most ' }[size.op];
    style.push(size.op === 'between' ? `${fmt(size.value)}–${fmt(size.value2 || size.value)} pt` : `${sym ?? ''}${fmt(size.value)} pt`);
  }
  if (find.color) style.push('in this colour');
  if (find.lines === 'single') style.unshift('one-line');
  if (find.lines === 'multi') style.unshift('paragraph');
  if (style.length) bits.push(style.join(' '));
  if (find.area && find.area !== 'any') bits.push({ top: 'at the top', bottom: 'at the bottom', left: 'on the left', right: 'on the right', custom: 'in an area' }[find.area]);
  if (find.pages) bits.push(`on pages ${find.pages}`);
  return bits.length ? bits.join(', ') : 'all text';
}

export function describeAct(rule) {
  const act = rule.act || {};
  const change = ruleChange(rule);
  switch (ruleKind(rule)) {
    case 'replace': return change ? `replace with “${act.replace.slice(0, 24)}${act.replace.length > 24 ? '…' : ''}”` : 'type the new words';
    case 'format': {
      if (!change) return 'choose what to change';
      const bits = [];
      if (change.size) {
        const { mode, value } = change.size;
        bits.push(mode === 'set' ? `${fmt(value)} pt` : mode === 'add' ? `${value >= 0 ? '+' : ''}${fmt(value)} pt` : `${fmt(value)}% size`);
      }
      if (change.color) bits.push('new colour');
      if (change.font) bits.push(change.font);
      if (change.bold !== undefined) bits.push(change.bold ? 'bold' : 'not bold');
      if (change.italic !== undefined) bits.push(change.italic ? 'italic' : 'not italic');
      return bits.join(', ');
    }
    case 'move': return change ? `move ${fmt(act.move.dx || 0)} mm right, ${fmt(act.move.dy || 0)} mm down` : 'choose how far';
    case 'delete': return 'delete it';
    default: return '';
  }
}

export function describeAction(action) {
  const where = action.pages ? ` · pages ${action.pages}` : '';
  switch (action.kind) {
    case 'text': return `“${action.text || '…'}” ${positionLabel(action.position)}${where}`;
    case 'pageNumbers': return `${(action.text || '').replace('{page}', '1').replace('{pages}', '9')} ${positionLabel(action.position)}${where}`;
    case 'watermark': return `“${action.text || '…'}” ${action.layer === 'under' ? 'behind' : 'over'} the content${where}`;
    case 'stamp': return `${action.imageName || 'Choose a picture'} ${action.position === 'custom' ? `at ${Math.round(action.x ?? 50)}% across, ${Math.round(action.y ?? 50)}% down` : positionLabel(action.position)}${where}`;
    case 'rotate': return `${action.angle}° clockwise${where || ' · every page'}`;
    case 'deletePages': return `pages ${action.pages || '…'}`;
    case 'metadata': return action.mode === 'clean' ? 'remove title, author and other details' : 'set title, author…';
    default: return '';
  }
}

export function positionLabel(position) {
  const text = {
    'top-left': 'top left', 'top-center': 'top centre', 'top-right': 'top right',
    'middle-left': 'middle left', center: 'centre', 'middle-right': 'middle right',
    'bottom-left': 'bottom left', 'bottom-center': 'bottom centre', 'bottom-right': 'bottom right',
  }[position] || '';
  return text ? `at ${text}` : '';
}

export function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10240 ? 1 : 0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export const plural = (n, word, many = `${word}s`) => `${n.toLocaleString()} ${n === 1 ? word : many}`;
