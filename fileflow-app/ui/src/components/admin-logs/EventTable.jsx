import React from 'react';
import { AlertOctagon, AlertTriangle, Ban, CheckCircle2, ChevronLeft, ChevronRight, Download, DraftingCompass, Eye, FilePen, Layers, Search, ZapOff } from 'lucide-react';
import { dateTime, initials, label, ms, number, relative } from './logFormat';

const STATUS_ICONS = {success: CheckCircle2, partial_failure: AlertTriangle, failed: AlertOctagon, cancelled: Ban, interrupted: ZapOff};
const KIND_ICONS = {search: Search, preview: Eye, export: Download, pdf_edit: FilePen, pdf_bulk: Layers, pdf_cad: DraftingCompass};
// What a PDF editing record changed, in a few words (names only, never content).
const editSummary = event => event.kind === 'pdf_cad'
  ? [label(event.config.colours || 'smart'), label(event.config.cadScale || 'paper'), ...(event.config.cadOptions || []).map(label)]
  : event.kind === 'pdf_bulk'
    ? [label(event.config.bulkRun || 'run'), ...(event.config.ruleTypes || []).map(label), ...(event.config.stepTypes || []).map(label)]
    : (event.config.editTypes || []).map(label);
const RESULT_HEADINGS = {search: 'Results', pdf: 'Changes', cad: 'DXF files'};
function ResultCell({area, event}) {
  const m = event.metrics;
  if (area === 'cad') return <td className="al-num">{number(m.pagesOut)}
    <small>of {number(m.pagesIn)} pages{m.pagesScanned ? ` · ${number(m.pagesScanned)} scanned` : ''}</small></td>;
  if (area === 'pdf') return <td className="al-num">{number((m.itemsChanged || 0) + (m.itemsAdded || 0))}
    <small>{event.kind === 'pdf_bulk' ? `${number(m.matches)} found · ${number(m.filesChanged)} files` : `${number(m.pagesOut ?? m.pagesIn)} pages`}</small></td>;
  return <td className="al-num">{event.kind === 'search' ? number(m.passages) : '—'}{event.kind === 'search' && <small>{number(m.filesMatched)} files</small>}</td>;
}

export function StatusPill({status}) {
  const Icon = STATUS_ICONS[status] || AlertTriangle;
  return <span className={`al-status al-status--${status}`}><Icon size={13} aria-hidden="true"/>{label(status)}</span>;
}

export function ModeBadge({mode}) {
  return mode ? <span className={`al-badge al-mode--${mode}`}><i className="al-dot" aria-hidden="true"/>{label(mode)}</span> : null;
}

export default function EventTable({area = 'search', logs, page, limit, busy, onPage, onSelect, onFilter, maxDuration}) {
  const rows = logs?.data || [];
  const pages = Math.max(1, Math.ceil((logs?.total || 0) / limit));
  return <>
    <div className="al-table-wrap" role="region" aria-label="Event log" tabIndex={0}>
      <table className="al-table">
        <thead><tr>
          <th scope="col">When</th><th scope="col">Account</th><th scope="col">Operation</th><th scope="col">Outcome</th>
          <th scope="col" className="al-num">Duration</th><th scope="col" className="al-num">Files</th><th scope="col" className="al-num">{RESULT_HEADINGS[area] || 'Results'}</th><th scope="col"><span className="al-sr">Details</span></th>
        </tr></thead>
        <tbody>{rows.map(event => {
          const KindIcon = KIND_ICONS[event.kind] || Search;
          const failed = event.metrics.filesFailed || 0;
          return <tr key={event.eventId} className="al-row" onClick={() => onSelect(event)}>
            <td><span className="al-when">{relative(event.startedAt)}</span><small>{dateTime(event.startedAt)}</small></td>
            <td>{event.actor?._id ? <button type="button" className="al-account" onClick={click => { click.stopPropagation(); onFilter('actor', event.actor._id); }}
              title="Show only this account">
              <span className="al-avatar" aria-hidden="true">{initials(event.actor.name)}</span>
              <span><span className="al-account__name">{event.actor.name}</span><small>{event.actor.handle ? `@${event.actor.handle}` : label(event.actorRole)}</small></span>
            </button> : <span className="al-muted">Deleted account</span>}</td>
            <td><span className="al-op"><KindIcon size={15} aria-hidden="true"/>{label(event.kind)}</span>
              {event.kind === 'search' && <span className="al-op__meta"><ModeBadge mode={event.config.mode}/><small>{label(event.config.scope)}</small></span>}
              {area !== 'search' && editSummary(event).length > 0 && <span className="al-op__meta"><small title={editSummary(event).join(', ')}>
                {editSummary(event).slice(0, 3).join(' · ')}{editSummary(event).length > 3 ? ` +${editSummary(event).length - 3}` : ''}</small></span>}</td>
            <td><StatusPill status={event.status}/>{event.errors?.length > 0 && <small className="al-error-code">{event.errors[0].code.replaceAll('_', ' ').toLowerCase()}{event.errors.length > 1 ? ` +${event.errors.length - 1}` : ''}</small>}</td>
            <td className="al-num">{event.status === 'interrupted' ? '—' : <span className="al-duration">
              <span>{ms(event.metrics.durationMs)}</span>
              <span className="al-duration__bar" aria-hidden="true"><span style={{width: `${Math.min(100, (event.metrics.durationMs || 0) / Math.max(1, maxDuration) * 100)}%`}}/></span>
            </span>}</td>
            <td className="al-num">{number(event.metrics.filesProcessed)}{failed > 0 && <small className="al-bad-text">{number(failed)} failed</small>}</td>
            <ResultCell area={area} event={event}/>
            <td className="al-chevron"><button type="button" className="ui-icon-button" aria-label="View details" onClick={click => { click.stopPropagation(); onSelect(event); }}><ChevronRight size={16}/></button></td>
          </tr>;
        })}</tbody>
      </table>
    </div>
    <footer className="al-pager">
      <span>{busy ? 'Loading…' : `${number(logs?.total)} records · page ${page} of ${pages}`}</span>
      <div>
        <button type="button" className="ui-button" disabled={busy || page === 1} onClick={() => onPage(page - 1)}><ChevronLeft size={16}/> Previous</button>
        <button type="button" className="ui-button" disabled={busy || page >= pages} onClick={() => onPage(page + 1)}>Next <ChevronRight size={16}/></button>
      </div>
    </footer>
  </>;
}
