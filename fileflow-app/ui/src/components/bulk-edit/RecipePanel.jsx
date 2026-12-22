// Middle column: the recipe. "Change text inside" rules (find, then change) run first, on the
// original pages; "Page steps" run after them, top to bottom.
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ArrowDown, ArrowRight, ArrowUp, ChevronDown, Copy, Eye, EyeOff, ImagePlus, Info, ListFilter, Loader2, Plus, ShieldCheck,
  Sparkles, Trash2, Wand2, CaseSensitive, WholeWord, Regex, TriangleAlert, Check, Undo2, Search,
} from 'lucide-react';
import { useBulkEditStore } from '../../store/useBulkEditStore';
import { readImage, systemFonts } from '../pdf-editor/pdfEditorUtils';
import { getPy } from '../../utils/pywebview';
import {
  ACTION_KINDS, CM, NUMBER_FORMATS, RULE_TEMPLATES, describeAct, describeAction, describeFind, hasChange, plural, ruleKind, ruleTemplate,
} from './bulkUtils';
import { Colour, Field, Group, KEEP_TRI, NumberBox, PAGES_HINT, PagesBox, PositionGrid, Progress, Segment, Slider, TextBox, TRI } from './fields';

const ease = [0.16, 1, 0.3, 1];

function useFonts() {
  const [fonts, setFonts] = useState([]);
  useEffect(() => { let alive = true; systemFonts().then((list) => { if (alive) setFonts(list.map((f) => f.name || f)); }); return () => { alive = false; }; }, []);
  return fonts;
}

// Smooth open/close: height eases first, the content fades in just after it starts and out before it closes.
const revealIn = { height: { duration: 0.42, ease: [0.22, 1, 0.36, 1] }, opacity: { duration: 0.28, delay: 0.08, ease: 'easeOut' } };
const revealOut = { height: { duration: 0.34, ease: [0.4, 0, 0.2, 1] }, opacity: { duration: 0.18, ease: 'easeIn' } };
const reveal = {
  // overflow is only hidden while moving, so shadows and open lists are never cut off once it has settled.
  initial: { height: 0, opacity: 0, overflow: 'hidden' },
  animate: { height: 'auto', opacity: 1, overflow: 'hidden', transition: revealIn, transitionEnd: { overflow: 'visible' } },
  exit: { height: 0, opacity: 0, overflow: 'hidden', transition: revealOut },
};

function Collapse({ open, children }) {
  return (
    <AnimatePresence initial={false}>
      {open && (
        <motion.div className="be-collapse" {...reveal}>
          {children}
        </motion.div>
      )}
    </AnimatePresence>
  );
}

// A small menu that opens under a button.
function Menu({ label, icon: Icon, children, className = '', align = 'left', disabled = false }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (event) => { if (!ref.current?.contains(event.target)) setOpen(false); };
    const key = (event) => { if (event.key === 'Escape') setOpen(false); };
    document.addEventListener('pointerdown', close);
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('pointerdown', close); document.removeEventListener('keydown', key); };
  }, [open]);
  return (
    <div className={`be-menu ${className}`} ref={ref}>
      <button type="button" className="ui-button ui-button--sm" aria-expanded={open} onClick={() => setOpen(!open)} disabled={disabled}>
        {Icon && <Icon size={15} />} {label} <ChevronDown size={14} className={`be-menu__chev${open ? ' is-open' : ''}`} />
      </button>
      <AnimatePresence>
        {open && (
          <motion.div className={`be-menu__list be-menu__list--${align}`} role="menu"
            initial={{ opacity: 0, y: -6, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -4, scale: 0.98 }}
            transition={{ duration: 0.16, ease }} onClick={() => setOpen(false)}>
            {children}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function MenuItem({ icon: Icon, color, label, hint, onClick }) {
  return (
    <button type="button" role="menuitem" className="be-menu__item" style={{ '--c': color }} onClick={onClick}>
      <span className="be-menu__icon"><Icon size={16} /></span>
      <span><strong>{label}</strong>{hint && <em>{hint}</em>}</span>
    </button>
  );
}

function CardTools({ index, count, off, onToggle, onUp, onDown, onCopy, onDelete }) {
  return (
    <div className="be-card__tools" onClick={(e) => e.stopPropagation()}>
      <button type="button" className="ui-icon-button" title={off ? 'Turn on' : 'Turn off (keep it, but skip it)'} onClick={onToggle}>
        {off ? <EyeOff size={15} /> : <Eye size={15} />}
      </button>
      <button type="button" className="ui-icon-button" title="Move up" disabled={index === 0} onClick={onUp}><ArrowUp size={15} /></button>
      <button type="button" className="ui-icon-button" title="Move down" disabled={index === count - 1} onClick={onDown}><ArrowDown size={15} /></button>
      {onCopy && <button type="button" className="ui-icon-button" title="Duplicate" onClick={onCopy}><Copy size={15} /></button>}
      <button type="button" className="ui-icon-button be-danger" title="Remove" onClick={onDelete}><Trash2 size={15} /></button>
    </div>
  );
}

// --- rules -----------------------------------------------------------------------
const SIZE_OPS = [
  { value: 'any', label: 'Any size' }, { value: 'eq', label: 'Exactly' }, { value: 'between', label: 'Between' },
  { value: 'gte', label: 'At least' }, { value: 'lte', label: 'At most' },
];
const AREAS = [
  { value: 'any', label: 'Anywhere' }, { value: 'top', label: 'Top' }, { value: 'bottom', label: 'Bottom' },
  { value: 'left', label: 'Left' }, { value: 'right', label: 'Right' }, { value: 'custom', label: 'Area' },
];

const applied0 = (rule) => !!rule.applied && hasChange(rule);

function RuleCard({ rule, index, count, matchCount, fonts, pdfFonts, progress }) {
  const { updateRule, setFind, setAct, removeRule, duplicateRule, moveRule, applyRule } = useBulkEditStore.getState();
  const { find, act } = rule;
  const template = ruleTemplate(rule);
  const kind = ruleKind(rule);
  const [more, setMore] = useState(find.area !== 'any' || !!find.pages || find.lines !== 'any' || !!find.color || find.italic !== null);
  const sizeOp = find.size?.op || 'any';
  const actSize = act.size?.mode || 'none';
  const changeAsked = hasChange(rule);
  const finding = !!progress && (progress.phase === 'find' || progress.phase === 'read');
  const applying = !!progress && applied0(rule) && (progress.phase === 'apply' || progress.phase === 'steps');
  const applied = !!rule.applied && changeAsked;
  return (
    <motion.div className="be-cardwrap" layout="position" transition={{ layout: { duration: 0.4, ease: [0.22, 1, 0.36, 1] } }} {...reveal}>
    <article className={`be-card be-rule be-kind--${kind}${rule.off ? ' is-off' : ''}${rule.open ? ' is-open' : ''}${applied ? ' is-applied' : ' is-finding'}`}
      style={{ '--c': template.color }}>
      <header className="be-card__head" onClick={() => updateRule(rule.id, { open: !rule.open })} role="button" tabIndex={0}
        aria-expanded={rule.open} onKeyDown={(e) => { if (e.key === 'Enter' && e.target === e.currentTarget) updateRule(rule.id, { open: !rule.open }); }}>
        <span className="be-card__num">{index + 1}</span>
        <div className="be-card__summary">
          <strong>{rule.title || template.label}</strong>
          <span>Find {describeFind(find)} <ArrowRight size={12} /> {applied ? describeAct(rule) : changeAsked ? `${describeAct(rule)} (not applied yet)` : 'only find, change nothing'}</span>
        </div>
        {!rule.off && (
          <span className={`be-state${applied ? ' is-applied' : ''}`} title={applied ? 'This change is shown in the preview and made by Run' : 'Only finds and marks. Nothing changes until you press Apply change.'}>
            {applied ? <><Check size={12} /> Applied</> : <><Search size={12} /> Finding only</>}
          </span>
        )}
        {!rule.off && !applied && changeAsked && (
          <button type="button" className="ui-button ui-button--sm ui-button--gold be-apply__btn be-apply__btn--head"
            onClick={(e) => { e.stopPropagation(); applyRule(rule.id, true); }} title="Make this change in the preview and when you run">
            <Check size={13} /> Apply
          </button>
        )}
        {finding && <span className="be-count is-busy"><Loader2 size={12} className="animate-spin" /> Finding…</span>}
        {!finding && matchCount !== undefined && !rule.off && (
          <motion.span key={matchCount} className={`be-count${matchCount ? '' : ' is-zero'}`} initial={{ scale: 0.85, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
            title={matchCount ? 'Matches in the file on the right' : 'Nothing matches in the file on the right'}>
            {matchCount ? plural(matchCount, 'match', 'matches') : 'No matches'}
          </motion.span>
        )}
        <CardTools index={index} count={count} off={rule.off} onToggle={() => updateRule(rule.id, { off: !rule.off })}
          onUp={() => moveRule(rule.id, -1)} onDown={() => moveRule(rule.id, 1)} onCopy={() => duplicateRule(rule.id)} onDelete={() => removeRule(rule.id)} />
        <ChevronDown size={17} className={`be-card__chev${rule.open ? ' is-open' : ''}`} />
      </header>
      <Collapse open={rule.open}>
        <div className="be-rule__body">
          <div className="be-rule__side be-rule__find">
            <h4><ListFilter size={14} /> Find</h4>
            <AnimatePresence initial={false}>
              {finding && (
                <motion.div key="finding" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.2 }}>
                  <Progress label="Finding matches…" done={progress.done} total={progress.total} />
                </motion.div>
              )}
            </AnimatePresence>
            <Field label="Words" hint={kind === 'replace' ? 'needed' : 'optional'} wide>
              <div className="be-words">
                <TextBox value={find.text} onChange={(text) => setFind(rule.id, { text })} placeholder={find.textMode === 'regex' ? 'A pattern, e.g. \\d{4}-\\d{2}' : 'Any text'} label="Words to find" mono={find.textMode === 'regex'} />
                <div className="be-words__opts">
                  <button type="button" className={`be-toggle${find.matchCase ? ' is-active' : ''}`} title="Match capital letters" aria-pressed={find.matchCase}
                    onClick={() => setFind(rule.id, { matchCase: !find.matchCase })}><CaseSensitive size={15} /></button>
                  <button type="button" className={`be-toggle${find.wholeWord ? ' is-active' : ''}`} title="Whole words only" aria-pressed={find.wholeWord}
                    onClick={() => setFind(rule.id, { wholeWord: !find.wholeWord })}><WholeWord size={15} /></button>
                  <button type="button" className={`be-toggle${find.textMode === 'regex' ? ' is-active' : ''}`} title="Use a pattern (regular expression)" aria-pressed={find.textMode === 'regex'}
                    onClick={() => setFind(rule.id, { textMode: find.textMode === 'regex' ? 'contains' : 'regex' })}><Regex size={15} /></button>
                </div>
              </div>
              {find.text && find.textMode !== 'regex' && (
                <Segment small label="How the words match" value={find.textMode} onChange={(textMode) => setFind(rule.id, { textMode })}
                  options={[{ value: 'contains', label: 'Anywhere' }, { value: 'starts', label: 'At the start' }, { value: 'exact', label: 'Whole text' }]} />
              )}
            </Field>
            <div className="be-row">
              <Field label="Font">
                <TextBox value={find.font} onChange={(font) => setFind(rule.id, { font })} placeholder="Any font" label="Font" list="be-pdf-fonts" />
              </Field>
              <Group label="Bold">
                <Segment small label="Bold" value={find.bold} onChange={(bold) => setFind(rule.id, { bold })} options={TRI} />
              </Group>
            </div>
            <Group label="Size" wide>
              <div className="be-size">
                <select className="be-select" value={sizeOp} aria-label="Size test"
                  onChange={(e) => setFind(rule.id, { size: { ...find.size, op: e.target.value } })}>
                  {SIZE_OPS.map((op) => <option key={op.value} value={op.value}>{op.label}</option>)}
                </select>
                {sizeOp !== 'any' && <NumberBox value={find.size.value} min={1} max={400} step={0.5} suffix="pt" placeholder="12" label="Size" onChange={(value) => setFind(rule.id, { size: { ...find.size, value } })} />}
                {sizeOp === 'between' && <><span className="be-muted">and</span><NumberBox value={find.size.value2} min={1} max={400} step={0.5} suffix="pt" placeholder="14" label="Largest size" onChange={(value2) => setFind(rule.id, { size: { ...find.size, value2 } })} /></>}
              </div>
            </Group>
            <button type="button" className="be-more" onClick={() => setMore(!more)} aria-expanded={more}>
              <ChevronDown size={14} className={more ? 'is-open' : ''} /> {more ? 'Fewer filters' : 'More filters: colour, place on the page, pages'}
            </button>
            <Collapse open={more}>
              <div className="be-more__body">
                <Group label="Colour" wide><Colour value={find.color} onChange={(color) => setFind(rule.id, { color })} /></Group>
                <div className="be-row">
                  <Group label="Italic"><Segment small label="Italic" value={find.italic} onChange={(italic) => setFind(rule.id, { italic })} options={TRI} /></Group>
                  <Group label="Kind of text" wide>
                    <Segment small label="Kind of text" value={find.lines} onChange={(lines) => setFind(rule.id, { lines })}
                      options={[{ value: 'any', label: 'Any' }, { value: 'single', label: 'One line', title: 'Headings, labels, titles' }, { value: 'multi', label: 'Paragraphs' }]} />
                  </Group>
                </div>
                <Group label="Where on the page" wide>
                  <Segment small label="Where on the page" value={find.area} onChange={(area) => setFind(rule.id, { area })} options={AREAS} />
                  {['top', 'bottom', 'left', 'right'].includes(find.area) && (
                    <div className="be-inline">
                      <span className="be-muted">Within</span>
                      <NumberBox value={find.areaSize} min={0.2} max={60} step={0.5} suffix="cm" label="Strip size" onChange={(areaSize) => setFind(rule.id, { areaSize: areaSize || 2.5 })} width={96} />
                      <span className="be-muted">of the {find.area} edge</span>
                    </div>
                  )}
                  {find.area === 'custom' && (
                    <div className="be-inline be-inline--wrap">
                      {['Left', 'Top', 'Right', 'Bottom'].map((name, i) => (
                        <NumberBox key={name} value={find.areaBox[i]} min={0} max={100} suffix="%" label={`${name} edge`} placeholder={name}
                          onChange={(v) => setFind(rule.id, { areaBox: find.areaBox.map((old, j) => (j === i ? (v === '' ? 0 : v) : old)) })} width={84} />
                      ))}
                      <span className="be-muted">of the page, from its top left</span>
                    </div>
                  )}
                </Group>
                <Field label="Pages" hint={PAGES_HINT} wide><PagesBox value={find.pages} onChange={(pages) => setFind(rule.id, { pages })} /></Field>
              </div>
            </Collapse>
          </div>

          <div className="be-rule__arrow" aria-hidden="true"><ArrowRight size={18} /></div>

          <div className="be-rule__side be-rule__act">
            <h4><Wand2 size={14} /> {template.label}</h4>
            {kind === 'replace' && (
              <Field label="New words" wide>
                <TextBox value={act.replace} onChange={(replace) => setAct(rule.id, { replace })} placeholder={find.text ? `Instead of “${find.text}”` : 'Type the words to find first'} label="Replacement" />
                {find.textMode === 'regex' && <span className="be-help">Use \1, \2 for parts of the pattern in brackets.</span>}
                {!find.text && <span className="be-help">Type the words to find on the left first.</span>}
              </Field>
            )}
            {kind === 'format' && (
              <>
                <span className="be-help">Leave a setting on Keep to leave it as it is. Only what you choose changes.</span>
                <Group label="Size" wide>
                  <div className="be-size">
                    <select className="be-select" value={actSize} aria-label="Size change"
                      onChange={(e) => setAct(rule.id, { size: { mode: e.target.value, value: e.target.value === 'none' ? '' : e.target.value === 'scale' ? 120 : e.target.value === 'add' ? 2 : 16 } })}>
                      <option value="none">Keep size</option>
                      <option value="set">Set to</option>
                      <option value="add">Grow or shrink by</option>
                      <option value="scale">Scale to</option>
                    </select>
                    {actSize !== 'none' && (
                      <NumberBox value={act.size?.value ?? ''} step={actSize === 'scale' ? 5 : 0.5} suffix={actSize === 'scale' ? '%' : 'pt'} label="New size"
                        onChange={(value) => setAct(rule.id, { size: { mode: actSize, value } })} />
                    )}
                  </div>
                </Group>
                <Group label="Colour" wide><Colour value={act.color} noneLabel="Keep" onChange={(color) => setAct(rule.id, { color })} /></Group>
                <Field label="Font" wide>
                  <select className="be-select" value={act.font} onChange={(e) => setAct(rule.id, { font: e.target.value })} aria-label="New font">
                    <option value="">Keep font</option>
                    {pdfFonts.length > 0 && <optgroup label="In these PDFs">{pdfFonts.map((f) => <option key={`p-${f}`} value={f}>{f}</option>)}</optgroup>}
                    {fonts.length > 0 && <optgroup label="On this PC">{fonts.filter((f) => !pdfFonts.includes(f)).map((f) => <option key={f} value={f}>{f}</option>)}</optgroup>}
                    {act.font && !fonts.includes(act.font) && !pdfFonts.includes(act.font) && <option value={act.font}>{act.font}</option>}
                  </select>
                </Field>
                <div className="be-row">
                  <Group label="Bold"><Segment small label="Bold" value={act.bold} onChange={(bold) => setAct(rule.id, { bold })} options={KEEP_TRI} /></Group>
                  <Group label="Italic"><Segment small label="Italic" value={act.italic} onChange={(italic) => setAct(rule.id, { italic })} options={KEEP_TRI} /></Group>
                </div>
              </>
            )}
            {kind === 'move' && (
              <Group label="Move by" hint="mm, up/left is minus" wide>
                <div className="be-inline">
                  <span className="be-muted">Right</span>
                  <NumberBox value={act.move?.dx ?? 0} step={1} suffix="mm" label="Move right" width={92} onChange={(dx) => setAct(rule.id, { move: { ...act.move, dx: dx || 0 } })} />
                  <span className="be-muted">Down</span>
                  <NumberBox value={act.move?.dy ?? 0} step={1} suffix="mm" label="Move down" width={92} onChange={(dy) => setAct(rule.id, { move: { ...act.move, dy: dy || 0 } })} />
                </div>
              </Group>
            )}
            {kind === 'delete' && (
              <p className="be-help be-delete-note"><Trash2 size={14} /> Everything this rule finds is removed from the copies, for real (not just hidden).</p>
            )}
            <Field label="Name this rule" hint="optional" wide>
              <TextBox value={rule.title} onChange={(title) => updateRule(rule.id, { title })} placeholder={template.label} label="Rule name" />
            </Field>
            <div className={`be-apply${applied ? ' is-applied' : ''}`}>
              {applying ? (
                <Progress label={progress.phase === 'steps' ? 'Adding page steps…' : 'Applying the change…'} done={progress.phase === 'apply' ? progress.done : 0} total={progress.phase === 'apply' ? progress.total : 0} />
              ) : applied ? (
                <>
                  <span className="be-apply__text"><Check size={15} /> Applied. The preview shows it, and Run will make this change.</span>
                  <button type="button" className="ui-button ui-button--sm ui-button--ghost" onClick={() => applyRule(rule.id, false)}><Undo2 size={14} /> Stop applying</button>
                </>
              ) : (
                <>
                  <span className="be-apply__text">{changeAsked ? 'Nothing is changed yet. The preview only marks what was found.' : 'Only finding. Choose a change above, then apply it.'}</span>
                  <button type="button" className="ui-button ui-button--sm ui-button--gold be-apply__btn" disabled={!changeAsked} onClick={() => applyRule(rule.id, true)}>
                    <Check size={14} /> Apply change{matchCount ? ` to ${plural(matchCount, 'match', 'matches')}` : ''}
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      </Collapse>
    </article>
    </motion.div>
  );
}

// --- page steps --------------------------------------------------------------------
function FontPicker({ value, onChange }) {
  return (
    <Segment small label="Font" value={value} onChange={onChange} options={[
      { value: 'helvetica', label: 'Sans' }, { value: 'times', label: 'Serif' }, { value: 'courier', label: 'Mono' },
    ]} />
  );
}

function TokenButtons({ onInsert, pageTokens = true }) {
  // Page numbers have their own step, so the header/footer step offers only file name and date.
  const tokens = [...(pageTokens ? [['{page}', 'page number'], ['{pages}', 'page count']] : []), ['{file}', 'file name'], ['{date}', "today's date"]];
  return (
    <div className="be-tokens">
      {tokens.map(([token, title]) => (
        <button key={token} type="button" title={`Insert ${title}`} onMouseDown={(e) => e.preventDefault()} onClick={() => onInsert(token)}>{token}</button>
      ))}
    </div>
  );
}

// Where the stamp sits, as the centre of the picture in % of the page. Presets (corners, centre)
// use the distance from the edge; dragging switches to a free spot.
function stampCentre(action, pageW, pageH, ratio) {
  const w = Number(action.width || 3.5) * CM;
  const h = w * (ratio || 1);
  if (action.position === 'custom') return { x: action.x ?? 50, y: action.y ?? 50, w, h };
  const m = Number(action.margin ?? 1) * CM;
  const [v, hz] = action.position === 'center' ? ['middle', 'center'] : (action.position || 'top-right').split('-');
  const left = hz === 'left' ? m : hz === 'right' ? pageW - m - w : (pageW - w) / 2;
  const top = v === 'top' ? m : v === 'bottom' ? pageH - m - h : (pageH - h) / 2;
  return { x: ((left + w / 2) / pageW) * 100, y: ((top + h / 2) / pageH) * 100, w, h };
}

function StampPlacer({ action, update, pagePicture }) {
  const box = useRef(null);
  const pageW = pagePicture?.pageWidth || 595.28;
  const pageH = pagePicture?.pageHeight || 841.89;
  const ratio = action.ratio || 1;
  const { x, y, w, h } = stampCentre(action, pageW, pageH, ratio);
  const [dragging, setDragging] = useState(false);
  const clamp = (value, half) => Math.min(100 - half, Math.max(half, value));
  const halfX = (w / pageW) * 50;
  const halfY = (h / pageH) * 50;
  const place = (event) => {
    const rect = box.current.getBoundingClientRect();
    const px = ((event.clientX - rect.left) / rect.width) * 100;
    const py = ((event.clientY - rect.top) / rect.height) * 100;
    update({ position: 'custom', x: Math.round(clamp(px, halfX) * 10) / 10, y: Math.round(clamp(py, halfY) * 10) / 10 });
  };
  const start = (event) => {
    event.preventDefault();
    event.currentTarget.setPointerCapture?.(event.pointerId);
    setDragging(true);
    place(event);
  };
  const nudge = (event) => {
    const step = event.shiftKey ? 5 : 1;
    const moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[event.key];
    if (!moves) return;
    event.preventDefault();
    update({ position: 'custom', x: Math.round(clamp(x + moves[0], halfX) * 10) / 10, y: Math.round(clamp(y + moves[1], halfY) * 10) / 10 });
  };
  return (
    <div className="be-placer">
      <div ref={box} className={`be-placer__page${dragging ? ' is-dragging' : ''}`} style={{ aspectRatio: `${pageW} / ${pageH}` }}
        onPointerDown={start} onPointerMove={(e) => { if (dragging) place(e); }} onPointerUp={() => setDragging(false)} onPointerCancel={() => setDragging(false)}
        role="slider" tabIndex={0} aria-label="Stamp position: drag, click or use the arrow keys" aria-valuetext={`${Math.round(x)}% across, ${Math.round(y)}% down`} onKeyDown={nudge}>
        {pagePicture?.url ? <img className="be-placer__bg" src={pagePicture.url} alt="" draggable={false} /> : <span className="be-placer__blank">Page 1</span>}
        <span className="be-placer__stamp" style={{ left: `${x}%`, top: `${y}%`, width: `${(w / pageW) * 100}%`, height: `${(h / pageH) * 100}%`, opacity: action.opacity ?? 1 }}>
          {action.preview ? <img src={action.preview} alt="" draggable={false} /> : <ImagePlus size={14} />}
        </span>
      </div>
      <span className="be-help">Drag the picture to any spot on the page, or click where it should go. Arrow keys nudge it (Shift for bigger steps).</span>
    </div>
  );
}

function StampPicker({ action, update, onError }) {
  const input = useRef(null);
  const [busy, setBusy] = useState(false);
  const choose = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    setBusy(true);
    try {
      const image = await readImage(file);
      const api = await getPy();
      const result = await api.pdf_bulk_put_image(image.rgba, image.pw, image.ph, image.name);
      if (!result || result.error) throw new Error(result?.error || 'The picture could not be used.');
      update({ image: result.image, preview: image.preview, imageName: image.name, ratio: image.ph / image.pw });
    } catch (error) {
      onError(error.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="be-stamp">
      <button type="button" className={`be-stamp__pick${action.preview ? ' has-image' : ''}`} onClick={() => input.current?.click()}>
        {busy ? <Loader2 size={20} className="animate-spin" /> : action.preview ? <img src={action.preview} alt="" /> : <ImagePlus size={20} />}
      </button>
      <div className="be-stamp__text">
        <strong>{action.imageName || 'No picture yet'}</strong>
        <span>{action.preview ? 'Click the picture to change it.' : action.imageName ? 'Choose the picture again (pictures are not kept after the app closes).' : 'PNG with a see-through background works best.'}</span>
      </div>
      <input ref={input} type="file" hidden accept="image/png,image/jpeg,image/gif,image/webp,image/bmp" onChange={choose} />
    </div>
  );
}

function ActionBody({ action, update, onError, pagePicture }) {
  const textRef = useRef(null);
  const insert = (token) => {
    const el = textRef.current?.querySelector('input');
    const text = action.text || '';
    const at = el ? el.selectionStart ?? text.length : text.length;
    update({ text: text.slice(0, at) + token + text.slice(el?.selectionEnd ?? at) });
    requestAnimationFrame(() => { el?.focus(); el?.setSelectionRange(at + token.length, at + token.length); });
  };
  const pages = (placeholder = 'All pages') => (
    <Field label="Pages" hint={PAGES_HINT} wide><PagesBox value={action.pages} onChange={(p) => update({ pages: p })} placeholder={placeholder} /></Field>
  );
  switch (action.kind) {
    case 'text':
    case 'pageNumbers':
      return (
        <div className="be-step__grid">
          <div className="be-step__col">
            {action.kind === 'pageNumbers' ? (
              <Group label="Style" wide>
                <div className="be-chips">
                  {NUMBER_FORMATS.map((format) => (
                    <button key={format.text} type="button" className={`be-chipbtn${action.text === format.text ? ' is-active' : ''}`} onClick={() => update({ text: format.text })}>{format.label}</button>
                  ))}
                </div>
              </Group>
            ) : null}
            <Field label={action.kind === 'pageNumbers' ? 'Or type your own' : 'Text'} wide>
              <div ref={textRef}><TextBox value={action.text} onChange={(text) => update({ text })} placeholder="Text, e.g. Confidential · {file}" label="Text" /></div>
              <TokenButtons onInsert={insert} pageTokens={action.kind === 'pageNumbers'} />
            </Field>
            <div className="be-row">
              <Field label="Size"><NumberBox value={action.size} min={4} max={120} step={0.5} suffix="pt" label="Size" onChange={(size) => update({ size: size || 9 })} /></Field>
              <Group label="Font"><FontPicker value={action.font} onChange={(font) => update({ font })} /></Group>
            </div>
            <div className="be-row">
              <Group label="Style"><Segment small label="Bold" value={action.bold} onChange={(bold) => update({ bold })} options={[{ value: false, label: 'Regular' }, { value: true, label: 'Bold' }]} /></Group>
              {action.kind === 'pageNumbers' && <Field label="First number"><NumberBox value={action.start} step={1} label="First number" onChange={(start) => update({ start: start === '' ? 1 : Math.round(start) })} /></Field>}
            </div>
            <Group label="Colour" wide><Colour value={action.color} onChange={(color) => update({ color: color || '#333333' })} allowNone={false} /></Group>
          </div>
          <div className="be-step__col">
            <Group label="Position"><PositionGrid value={action.position} onChange={(position) => update({ position })} /></Group>
            <Field label="Distance from the edge"><NumberBox value={action.margin} min={0} max={10} step={0.1} suffix="cm" label="Margin" onChange={(margin) => update({ margin: margin === '' ? 1 : margin })} /></Field>
            {pages(action.kind === 'pageNumbers' ? 'All pages (2- skips the cover)' : 'All pages')}
          </div>
        </div>
      );
    case 'watermark':
      return (
        <div className="be-step__grid">
          <div className="be-step__col">
            <Field label="Text" wide><TextBox value={action.text} onChange={(text) => update({ text })} placeholder="DRAFT" label="Watermark text" /></Field>
            <div className="be-row">
              <Group label="Size"><Segment small label="Size" value={action.size ? 'set' : 'fit'} onChange={(v) => update({ size: v === 'fit' ? 0 : 72 })} options={[{ value: 'fit', label: 'Fit page' }, { value: 'set', label: 'Fixed' }]} /></Group>
              {action.size ? <Field label="Points"><NumberBox value={action.size} min={6} max={400} step={2} suffix="pt" label="Watermark size" onChange={(size) => update({ size: size || 72 })} /></Field> : null}
            </div>
            <Group label="Colour" wide><Colour value={action.color} onChange={(color) => update({ color: color || '#e11d48' })} allowNone={false} /></Group>
            <Group label="See-through" wide><Slider value={action.opacity} min={0.05} max={1} step={0.01} onChange={(opacity) => update({ opacity })} label="Opacity" /></Group>
          </div>
          <div className="be-step__col">
            <Group label="Angle">
              <Segment small label="Angle" value={[0, 45, -45, 90].includes(action.angle) ? action.angle : 'x'} onChange={(angle) => update({ angle: angle === 'x' ? 30 : angle })}
                options={[{ value: 45, label: '45°' }, { value: 0, label: 'Flat' }, { value: -45, label: '-45°' }, { value: 90, label: 'Up' }]} />
            </Group>
            <Group label="Layer">
              <Segment small label="Layer" value={action.layer} onChange={(layer) => update({ layer })} options={[{ value: 'over', label: 'Over text' }, { value: 'under', label: 'Behind text' }]} />
            </Group>
            <div className="be-row">
              <Group label="Font"><FontPicker value={action.font} onChange={(font) => update({ font })} /></Group>
              <Group label="Weight"><Segment small label="Bold" value={action.bold} onChange={(bold) => update({ bold })} options={[{ value: true, label: 'Bold' }, { value: false, label: 'Regular' }]} /></Group>
            </div>
            {pages()}
          </div>
        </div>
      );
    case 'stamp':
      return (
        <div className="be-step__grid">
          <div className="be-step__col">
            <StampPicker action={action} update={update} onError={onError} />
            <div className="be-row">
              <Field label="Width"><NumberBox value={action.width} min={0.3} max={50} step={0.5} suffix="cm" label="Width" onChange={(width) => update({ width: width || 3.5 })} /></Field>
            </div>
            <Group label="See-through" wide><Slider value={action.opacity} min={0.05} max={1} step={0.01} onChange={(opacity) => update({ opacity })} label="Opacity" /></Group>
            <Group label="Quick spots" hint="or drag it on the page">
              <PositionGrid value={action.position} onChange={(position) => update({ position })} />
            </Group>
            {action.position !== 'custom' && (
              <Field label="Distance from the edge"><NumberBox value={action.margin} min={0} max={10} step={0.1} suffix="cm" label="Margin" onChange={(margin) => update({ margin: margin === '' ? 1 : margin })} /></Field>
            )}
            {pages()}
          </div>
          <div className="be-step__col">
            <Group label="Place it" wide><StampPlacer action={action} update={update} pagePicture={pagePicture} /></Group>
          </div>
        </div>
      );
    case 'rotate':
      return (
        <div className="be-step__grid">
          <div className="be-step__col">
            <Group label="Turn clockwise by">
              <Segment label="Angle" value={action.angle} onChange={(angle) => update({ angle })} options={[{ value: 90, label: '90°' }, { value: 180, label: '180°' }, { value: 270, label: '270° (left)' }]} />
            </Group>
          </div>
          <div className="be-step__col">{pages()}</div>
        </div>
      );
    case 'deletePages':
      return (
        <div className="be-step__grid">
          <div className="be-step__col">
            <Field label="Pages to delete" hint={PAGES_HINT} wide><PagesBox value={action.pages} onChange={(p) => update({ pages: p })} placeholder="e.g. 1 or last" /></Field>
            <p className="be-help"><Info size={13} /> Page numbers count from the start of each file. A file always keeps at least one page.</p>
          </div>
        </div>
      );
    case 'metadata':
      return (
        <div className="be-step__grid">
          <div className="be-step__col">
            <Group label="What to do">
              <Segment label="Properties" value={action.mode} onChange={(mode) => update({ mode })} options={[{ value: 'clean', label: 'Remove all' }, { value: 'set', label: 'Set new values' }]} />
            </Group>
            {action.mode === 'clean'
              ? <p className="be-help"><ShieldCheck size={13} /> Removes the title, author, subject, keywords, the program that made it and the hidden XMP copy. Good before sharing files.</p>
              : (
                <div className="be-row be-row--wrap">
                  {['title', 'author', 'subject', 'keywords'].map((key) => (
                    <Field key={key} label={key[0].toUpperCase() + key.slice(1)}><TextBox value={action[key]} onChange={(v) => update({ [key]: v })} placeholder="Leave as is" label={key} /></Field>
                  ))}
                </div>
              )}
          </div>
        </div>
      );
    default:
      return null;
  }
}

function ActionCard({ action, index, count, onError, pagePicture }) {
  const { updateAction, removeAction, moveAction } = useBulkEditStore.getState();
  const meta = ACTION_KINDS[action.kind];
  const update = (patch) => updateAction(action.id, patch);
  return (
    <motion.div className="be-cardwrap" layout="position" transition={{ layout: { duration: 0.4, ease: [0.22, 1, 0.36, 1] } }} {...reveal}>
    <article className={`be-card be-step${action.off ? ' is-off' : ''}${action.open ? ' is-open' : ''}`} style={{ '--c': meta.color }}>
      <header className="be-card__head" onClick={() => update({ open: !action.open })} role="button" tabIndex={0} aria-expanded={action.open}
        onKeyDown={(e) => { if (e.key === 'Enter' && e.target === e.currentTarget) update({ open: !action.open }); }}>
        <span className="be-card__num be-card__num--icon"><meta.icon size={15} /></span>
        <div className="be-card__summary">
          <strong>{meta.label}</strong>
          <span>{describeAction(action)}</span>
        </div>
        {action.kind === 'stamp' && !action.image && <span className="be-count is-zero"><TriangleAlert size={12} /> Needs a picture</span>}
        <CardTools index={index} count={count} off={action.off} onToggle={() => update({ off: !action.off })}
          onUp={() => moveAction(action.id, -1)} onDown={() => moveAction(action.id, 1)} onDelete={() => removeAction(action.id)} />
        <ChevronDown size={17} className={`be-card__chev${action.open ? ' is-open' : ''}`} />
      </header>
      <Collapse open={action.open}>
        <div className="be-step__body"><ActionBody action={action} update={update} onError={onError} pagePicture={pagePicture} /></div>
      </Collapse>
    </article>
    </motion.div>
  );
}

// --- the column ----------------------------------------------------------------------
export default function RecipePanel({ report, scanTotals, onOpenStyles, onError, filesCount, progress, pagePicture }) {
  const rules = useBulkEditStore((s) => s.rules);
  const actions = useBulkEditStore((s) => s.actions);
  const overlap = useBulkEditStore((s) => s.overlap);
  const inventory = useBulkEditStore((s) => s.inventory);
  const { addRule, addAction, setOverlap } = useBulkEditStore.getState();
  const fonts = useFonts();
  const pdfFonts = inventory?.fonts || [];

  // Match counts line up with the rules that are switched on.
  const counts = useMemo(() => {
    const out = {};
    let position = 0;
    for (const rule of rules) {
      if (rule.off) continue;
      const fromScan = scanTotals?.perRule?.[position];
      const fromFile = report?.perRule?.[position];
      out[rule.id] = fromScan ?? fromFile;
      position += 1;
    }
    return out;
  }, [rules, report, scanTotals]);

  return (
    <section className="be-panel be-recipe" aria-label="Recipe">
      <datalist id="be-pdf-fonts">{pdfFonts.map((f) => <option key={f} value={f} />)}</datalist>
      <div className="be-recipe__scroll">
        <div className="be-section">
          <div className="be-section__head">
            <div>
              <h3><Sparkles size={16} /> Change text inside the PDFs</h3>
              <p>Find text by words, font, size, colour or place, then change it. Runs first, on every page.</p>
            </div>
            <div className="be-section__actions">
              <button type="button" className="ui-button ui-button--sm be-styles-btn" onClick={onOpenStyles} disabled={!filesCount} title={filesCount ? 'See every text style in your files and pick one' : 'Add files first'}>
                <ListFilter size={15} /> Pick a style from the files
              </button>
              <Menu label="Add rule" icon={Plus} align="right">
                {RULE_TEMPLATES.map((t) => <MenuItem key={t.key} icon={t.icon} color={t.color} label={t.label} hint={t.hint} onClick={() => addRule(t.key)} />)}
              </Menu>
            </div>
          </div>
          <div className="be-cards">
          <AnimatePresence initial={false}>
            {rules.map((rule, index) => (
              <RuleCard key={rule.id} rule={rule} index={index} count={rules.length} matchCount={counts[rule.id]} fonts={fonts} pdfFonts={pdfFonts} progress={rule.off ? null : progress} />
            ))}
          </AnimatePresence>
          </div>
          <AnimatePresence initial={false}>
          {!rules.length && (
            <motion.div key="rule-starters" className="be-reveal" {...reveal}><div className="be-starters">
              {RULE_TEMPLATES.map((t) => (
                <button key={t.key} type="button" className="be-starter" style={{ '--c': t.color }} onClick={() => addRule(t.key)}>
                  <span className="be-starter__icon"><t.icon size={17} /></span>
                  <strong>{t.label}</strong>
                  <em>{t.hint}</em>
                </button>
              ))}
            </div></motion.div>
          )}
          </AnimatePresence>
          {rules.some((r) => !r.off) && (
            <div className="be-overlap">
              <span className="be-overlap__label"><TriangleAlert size={14} /> If bigger text would run into something</span>
              <Segment small label="If text would overlap" value={overlap} onChange={setOverlap} options={[
                { value: 'skip', label: 'Leave it unchanged', title: 'Safe: the app first tries to grow it into free space; if that fails, that piece stays as it was' },
                { value: 'fit', label: 'Change it anyway', title: 'Change it even if it overlaps (marked in red in the preview)' },
              ]} />
            </div>
          )}
        </div>

        <div className="be-section">
          <div className="be-section__head">
            <div>
              <h3><ImagePlus size={16} /> Page steps</h3>
              <p>Headers, page numbers, watermarks, stamps and page changes. Run after the rules, top to bottom.</p>
            </div>
            <div className="be-section__actions">
              <Menu label="Add step" icon={Plus} align="right">
                {Object.entries(ACTION_KINDS).map(([kind, meta]) => <MenuItem key={kind} icon={meta.icon} color={meta.color} label={meta.label} hint={meta.hint} onClick={() => addAction(kind)} />)}
              </Menu>
            </div>
          </div>
          <div className="be-cards">
          <AnimatePresence initial={false}>
            {actions.map((action, index) => <ActionCard key={action.id} action={action} index={index} count={actions.length} onError={onError} pagePicture={pagePicture} />)}
          </AnimatePresence>
          </div>
          <AnimatePresence initial={false}>
          {!actions.length && (
            <motion.div key="step-starters" className="be-reveal" {...reveal}><div className="be-starters be-starters--steps">
              {Object.entries(ACTION_KINDS).map(([kind, meta]) => (
                <button key={kind} type="button" className="be-starter be-starter--small" style={{ '--c': meta.color }} onClick={() => addAction(kind)}>
                  <span className="be-starter__icon"><meta.icon size={15} /></span>
                  <strong>{meta.label}</strong>
                </button>
              ))}
            </div></motion.div>
          )}
          </AnimatePresence>
        </div>
      </div>
    </section>
  );
}
