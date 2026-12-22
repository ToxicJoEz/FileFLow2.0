import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, motion } from 'framer-motion';
import { Check, Copy, X } from 'lucide-react';
import { ModeBadge, StatusPill } from './EventTable';
import { CAD_KINDS, PDF_KINDS, dateTime, formatLabel, label, ms, number } from './logFormat';

const METRIC_ROWS = [
  ['Timing', [['durationMs', 'Total time', ms], ['engineMs', 'Engine time', ms], ['discoveryMs', 'Finding files', ms], ['firstResultMs', 'First result', ms],
    ['processingMs', 'Reading files (summed)', ms], ['prefilterMs', 'Quick checks (summed)', ms], ['cancelResponseMs', 'Cancel took', ms]]],
  ['Semantic model', [['modelLoadMs', 'Model start / query', ms], ['prepareMs', 'Preparing new files', ms], ['scoringMs', 'Ranking passages', ms],
    ['passagesPrepared', 'Passages embedded', number], ['passagesScored', 'Passages compared', number], ['warmStart', 'Model already loaded', value => label(String(value))]]],
  ['PDF editing', [['pagesIn', 'Pages in', number], ['pagesOut', 'Pages out', number], ['pagesChanged', 'Pages changed', number],
    ['matches', 'Found by rules', number], ['itemsAdded', 'Items added', number], ['itemsChanged', 'Items changed', number],
    ['overlaps', 'Would overlap', number], ['itemsFitted', 'Fitted', number], ['itemsSkipped', 'Left unchanged (overlap)', number],
    ['filesChanged', 'Files changed', number], ['filesWritten', 'Copies saved', number]], ['pdf_edit', 'pdf_bulk']],
  ['PDF to CAD', [['pagesIn', 'Pages', number], ['pagesOut', 'DXF files written', number], ['pagesFailed', 'Pages failed', number],
    ['pagesScanned', 'Scanned pages read', number], ['filesWritten', 'Files with DXF files', number], ['filesPartial', 'Files partly converted', number],
    ['imageFiles', 'Pictures', number], ['textsOut', 'Texts', number], ['shapesOut', 'Lines, arcs and fills', number],
    ['unsureWords', 'Unsure words', number]], ['pdf_cad']],
  ['Files', [['filesDiscovered', 'Found', number], ['filesEligible', 'Eligible', number], ['filesProcessed', 'Processed', number], ['filesSkipped', 'Skipped', number],
    ['foldersSkipped', 'Tool folders skipped', number], ['filesFailed', 'Failed', number], ['filesPending', 'Not reached', number], ['filesMatched', 'With results', number],
    ['passages', 'Result passages', number], ['cacheHits', 'Reused from index', number], ['cacheMisses', 'Read fresh', number], ['workerCount', 'Workers', number]]],
];
const CONFIG_ROWS = [['mode', 'Search type'], ['scope', 'Searched in'], ['keywordCount', 'Keywords'], ['excludedKeywordCount', 'Excluded terms'],
  ['caseSensitive', 'Match case'], ['wholeWord', 'Whole words'], ['matchAll', 'Match all'], ['fuzzyTolerance', 'Fuzzy tolerance'],
  ['dateFilter', 'File date filter'], ['sizeFilter', 'File size filter'], ['resultLimit', 'Result limit'],
  ['semanticBackend', 'Model runtime'], ['semanticDevice', 'Ran on'], ['semanticFallback', 'Fell back to CPU']];

const EDIT_ROWS = [['bulkRun', 'Bulk edit'], ['ruleCount', 'Rules'], ['stepCount', 'Page steps'], ['overlap', 'When text would overlap'],
  ['usedPattern', 'Used a pattern'], ['keepFolders', 'Kept folder structure'], ['skipUnchanged', 'Skipped unchanged files']];
const CAD_ROWS = [['outputMode', 'DXF files went'], ['keepFolders', 'Kept folder structure'], ['colours', 'Colours'], ['cadScale', 'Size of the drawing']];
const list = values => values?.length ? values.map(label).join(', ') : undefined;
const shown = value => value === undefined ? undefined : typeof value === 'number' ? number(value) : label(String(value));

function Pairs({rows}) {
  const shown = rows.filter(([, , value]) => value !== undefined && value !== null && value !== '');
  if (!shown.length) return null;
  return <dl className="al-pairs">{shown.map(([key, name, value]) => <div key={key}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>;
}

// Per file type totals. Passages only mean something for searches; for PDF to CAD "with results" means DXF files were written.
function FormatTable({event}) {
  const passages = !PDF_KINDS.includes(event.kind) && !CAD_KINDS.includes(event.kind);
  const results = CAD_KINDS.includes(event.kind) ? 'With DXF files' : 'With results';
  return <section className="al-drawer__group"><h3>By file type</h3>
    <table className="al-table al-table--compact"><thead><tr><th scope="col">Type</th><th scope="col" className="al-num">Processed</th><th scope="col" className="al-num">Failed</th><th scope="col" className="al-num">{results}</th>{passages && <th scope="col" className="al-num">Passages</th>}<th scope="col" className="al-num">Time</th></tr></thead>
      <tbody>{event.formats.map(format => <tr key={format.format}><td>{formatLabel(format.format)}</td><td className="al-num">{number(format.processed)}</td><td className="al-num">{number(format.failed)}</td><td className="al-num">{number(format.matched)}</td>{passages && <td className="al-num">{number(format.passages)}</td>}<td className="al-num">{ms(format.processingMs)}</td></tr>)}</tbody></table>
  </section>;
}

export default function EventDetail({event, onClose, onFilter}) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!event) return undefined;
    setCopied(false);
    const close = keyEvent => { if (keyEvent.key === 'Escape') onClose(); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [event, onClose]);
  const copy = async () => {
    try { await navigator.clipboard.writeText(JSON.stringify(event, null, 2)); setCopied(true); } catch { setCopied(false); }
  };
  // Rendered on <body> so the drawer sits above the app's top bar and floating controls.
  return createPortal(<AnimatePresence>{event && <motion.div className="al-overlay" initial={{opacity: 0}} animate={{opacity: 1}} exit={{opacity: 0}} transition={{duration: .15}}
    onMouseDown={mouse => { if (mouse.target === mouse.currentTarget) onClose(); }}>
    <motion.aside className="al-drawer al-drawer--wide" role="dialog" aria-modal="true" aria-label={`${label(event.kind)} details`}
      initial={{x: 40, opacity: 0}} animate={{x: 0, opacity: 1}} exit={{x: 40, opacity: 0}} transition={{duration: .18, ease: 'easeOut'}}>
      <header className="al-drawer__header">
        <div>
          <h2>{label(event.kind)} details</h2>
          <div className="al-detail__badges"><StatusPill status={event.status}/>{event.kind === 'search' && <ModeBadge mode={event.config.mode}/>}</div>
        </div>
        <button type="button" className="ui-icon-button" onClick={onClose} aria-label="Close details" autoFocus><X size={18}/></button>
      </header>
      <div className="al-drawer__body">
        <section className="al-drawer__group">
          <h3>Record</h3>
          <Pairs rows={[
            ['account', 'Account', event.actor?.name ? <button type="button" className="ui-link" onClick={() => { onFilter('actor', event.actor._id); onClose(); }}>{event.actor.name}{event.actor.handle ? ` (@${event.actor.handle})` : ''}</button> : 'Deleted account'],
            ['role', 'Role', label(event.actorRole)],
            ['started', 'Started', dateTime(event.startedAt)], ['finished', 'Finished', dateTime(event.finishedAt)], ['received', 'Received', dateTime(event.receivedAt)],
            ['event', 'Event ID', <code>{event.eventId}</code>],
            ['search', 'Related search', event.searchId ? <button type="button" className="ui-link" onClick={() => { onFilter('searchId', event.searchId); onClose(); }}><code>{event.searchId}</code></button> : undefined],
          ]}/>
        </section>
        {event.kind === 'search' && <section className="al-drawer__group">
          <h3>Search settings</h3>
          <Pairs rows={[...CONFIG_ROWS.map(([key, name]) => [key, name, event.config[key] === undefined ? undefined : typeof event.config[key] === 'number' ? number(event.config[key]) : label(String(event.config[key]))]),
            ['formats', 'Chosen file types', event.config.formats?.length ? event.config.formats.map(formatLabel).join(', ') : 'All supported']]}/>
        </section>}
        {(event.kind === 'pdf_edit' || event.kind === 'pdf_bulk') && <section className="al-drawer__group">
          <h3>What was changed</h3>
          <Pairs rows={[['editTypes', 'PDF Editor changes', list(event.config.editTypes)], ['ruleTypes', 'Rules', list(event.config.ruleTypes)],
            ['stepTypes', 'Page steps', list(event.config.stepTypes)],
            ...EDIT_ROWS.map(([key, name]) => [key, name, event.config[key] === undefined ? undefined : typeof event.config[key] === 'number' ? number(event.config[key]) : label(String(event.config[key]))])]}/>
        </section>}
        {event.kind === 'pdf_cad' && <section className="al-drawer__group">
          <h3>Conversion settings</h3>
          <Pairs rows={[...CAD_ROWS.map(([key, name]) => [key, name, shown(event.config[key])]),
            ['cadOptions', 'Switched on', list(event.config.cadOptions) || 'None']]}/>
        </section>}
        {METRIC_ROWS.filter(([, , kinds]) => !kinds || kinds.includes(event.kind)).map(([title, rows]) => {
          const present = rows.filter(([key]) => event.metrics[key] !== undefined && event.metrics[key] !== null);
          return present.length ? <section key={title} className="al-drawer__group"><h3>{title}</h3>
            <Pairs rows={present.map(([key, name, format]) => [key, name, format(event.metrics[key])])}/></section> : null;
        })}
        {event.formats?.length > 0 && <FormatTable event={event}/>}
        <section className="al-drawer__group"><h3>Technical errors</h3>
          {event.errors?.length ? <ul className="al-errors">{event.errors.map((error, index) => <li key={index}>
            <button type="button" className="ui-link" onClick={() => { onFilter('code', error.code); onClose(); }}>{label(error.code)}</button>
            <span>{label(error.stage)} · {formatLabel(error.format)} · {error.exception}</span><strong>×{number(error.count)}</strong>
          </li>)}</ul> : <p className="al-muted">None.</p>}
        </section>
        <section className="al-drawer__group"><h3>App and computer</h3>
          <Pairs rows={[['app', 'App', event.environment.appVersion], ['engine', 'Engine', event.environment.engineVersion], ['python', 'Python', event.environment.pythonVersion],
            ['os', 'System', `${label(event.environment.os)} ${event.environment.osRelease}`],
            ['parsers', 'Readers', Object.entries(event.environment.parsers || {}).map(([name, version]) => `${name} ${version}`).join(', ') || '—']]}/>
        </section>
        <details className="al-raw"><summary>Raw record</summary><pre>{JSON.stringify(event, null, 2)}</pre></details>
        <p className="al-note">Processing times are added up across parallel workers, so they can exceed the total time. Records never contain search words, file names, paths or any text that was found or typed.</p>
      </div>
      <footer className="al-drawer__footer">
        <button type="button" className="ui-button ui-button--ghost" onClick={copy}>{copied ? <Check size={15}/> : <Copy size={15}/>}{copied ? 'Copied' : 'Copy record'}</button>
        <button type="button" className="ui-button" onClick={onClose}>Close</button>
      </footer>
    </motion.aside>
  </motion.div>}</AnimatePresence>, document.body);
}
