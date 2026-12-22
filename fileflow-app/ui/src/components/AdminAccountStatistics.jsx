import React, {useEffect, useRef, useState} from 'react';
import {useAdminAccountStatistics} from '../hooks/queries';
import Skeleton from './common/Skeleton';
import {useRememberedShape} from '../utils/skeletonShape';
import {findLogAccounts} from '../services/adminLogs.service';

const count = value => (value || 0).toLocaleString();
const SAMPLE_ACCOUNTS = [0, 1, 2].map(index => ({_id: `0000000000000000000000${index}${index}`, name: 'Account name', handle: 'handle'}));
const SAMPLE_STATS = {trackingSince: '2026-01-01T00:00:00Z',
  totals: {searches: 120, filesProcessed: 24000, filesMatched: 900, passages: 8200, durationMs: 360000, timedSearches: 118, keywordCount: 240, keywordCountKnownSearches: 120,
    excludedKeywordCount: 6, excludedKeywordCountKnownSearches: 120, filesDiscovered: 26000, filesEligible: 24000, filesSkipped: 2000, filesFailed: 40, filesPending: 0, cacheHits: 12000},
  modes: {standard: {content: 100, name: 4}, fuzzy: {content: 10}, semantic: {content: 6}},
  modeTotals: {standard: {searches: 104, filesProcessed: 20000, passages: 7000, failures: 1, durationMs: 300000, timedSearches: 104}},
  formats: {pdf: {processed: 9000, matched: 400, failed: 20, passages: 3000}, docx: {processed: 7000, matched: 300, failed: 10, passages: 2600}, xlsx: {processed: 5000, matched: 150, failed: 10, passages: 1800}},
  statuses: {success: 116, failed: 2, cancelled: 2}, semantic: {}};
export default function AdminAccountStatistics({area = 'search', actor, onSelect, refresh}) {
  const [query, setQuery] = useState('');
  const [accounts, setAccounts] = useState([]);
  const [searchError, setSearchError] = useState('');
  // Cached in memory per selected account: switching back shows its totals at once.
  const statsQuery = useAdminAccountStatistics(actor);
  const stats = statsQuery.data ?? null;
  const loading = Boolean(actor) && statsQuery.isPending;
  const statsError = statsQuery.isError && !stats ? 'Unable to load persistent statistics. Check that the updated backend is deployed.' : '';
  const firstRefresh = useRef(refresh);
  useEffect(() => { if (refresh !== firstRefresh.current && actor) statsQuery.refetch(); }, [refresh]); // eslint-disable-line react-hooks/exhaustive-deps
  const [searchLoading, setSearchLoading] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setAccounts([]); setSearchError(''); setSearchLoading(Boolean(query.trim()));
    if (!query.trim()) return () => controller.abort();
    const timer = setTimeout(() => {
      findLogAccounts(query.trim(), controller.signal).then(data => {
        if (!controller.signal.aborted) setAccounts(data);
      }).catch(() => {if (!controller.signal.aborted) setSearchError('Unable to load accounts. Check that the updated backend is deployed.');})
        .finally(() => {if (!controller.signal.aborted) setSearchLoading(false);});
    }, 300);
    return () => {clearTimeout(timer); controller.abort();};
  }, [query]);
  // Last loaded account totals and search results on this PC: the skeletons are drawn from them.
  const statsShape = useRememberedShape('admin_account_stats', stats, Boolean(stats));
  const accountsShape = useRememberedShape('admin_account_matches', accounts.length ? accounts.slice(0, 20) : null, accounts.length > 0);
  const seconds = value => `${((value || 0) / 1000).toLocaleString(undefined, {maximumFractionDigits: 1})} s`;
  const accountButtons = list => list.map(account => <button type="button" key={account._id} aria-pressed={actor === account._id}
      onClick={() => {onSelect(account._id); setQuery(''); setAccounts([]);}}><span className="al-avatar" aria-hidden="true">{(account.name || '?').slice(0, 1).toUpperCase()}</span><span>{account.name}{account.handle ? ` (@${account.handle})` : ''}<small>{account._id}</small></span></button>);
  return <section className="al-panel al-accounts">
    <header className="al-panel__header"><h2>Account insights</h2><span className="al-panel__hint">Lifetime totals per account. They ignore the time range and filters.</span></header>
    <label className="al-field al-accounts__search"><span className="al-field__label">Find an account</span>
      <input className="al-input" value={query} maxLength={254} onChange={event => {setAccounts([]); setSearchLoading(Boolean(event.target.value.trim())); setQuery(event.target.value);}} placeholder="Name, email, handle, or ID…"/>
    </label>
    {searchError && <p role="alert" className="al-alert">{searchError}</p>}
    {query.trim() && searchLoading && <Skeleton className="al-account-list" label="Finding accounts">{accountButtons(accountsShape || SAMPLE_ACCOUNTS)}</Skeleton>}
    {query.trim() && !searchLoading && <div className="al-account-list">{accountButtons(accounts)}
      {!accounts.length && <p className="al-muted">No accounts match.</p>}</div>}
    {query.trim()&&<p className="al-note">Up to 20 matches.</p>}
    {actor ? <>
      <div className="al-accounts__selected"><span>Selected account <code>{actor}</code></span><button type="button" className="ui-button ui-button--ghost" onClick={() => onSelect('')}>Clear account filter</button></div>
      {loading ? <Skeleton className="al-accounts__body" label="Loading account totals">{area === 'cad'
          ? <AccountCadTotals editing={statsShape?.editing?.cad?.runs ? statsShape.editing : SAMPLE_EDITING} seconds={seconds}/>
          : area === 'pdf' ? <AccountEditTotals editing={statsShape?.editing || SAMPLE_EDITING} seconds={seconds}/> : <AccountTotals stats={statsShape?.totals ? statsShape : SAMPLE_STATS} seconds={seconds}/>}</Skeleton> :
        statsError ? <p role="alert" className="al-alert">{statsError}</p> :
        area === 'cad' ? (!stats?.editing?.cad?.runs ? <p className="al-empty-inline">No PDF to CAD totals yet. Delivered conversions will appear here.</p>
          : <div className="al-accounts__body"><AccountCadTotals editing={stats.editing} seconds={seconds}/></div>) :
        area === 'pdf' ? (!stats?.editing?.totals?.edits ? <p className="al-empty-inline">No PDF editing totals yet. Delivered PDF Editor saves and Bulk Edit runs will appear here.</p>
          : <div className="al-accounts__body"><AccountEditTotals editing={stats.editing} seconds={seconds}/></div>) :
        !stats?.totals ? <p className="al-empty-inline">No totals yet. New delivered searches will appear here.</p> : <div className="al-accounts__body"><AccountTotals stats={stats} seconds={seconds}/></div>}
    </> : !query.trim() && <p className="al-empty-inline">Search for an account to see its lifetime totals. Selecting one also filters the other tabs.</p>}
  </section>;
}

const SAMPLE_EDITING = {trackingSince: '2026-01-01T00:00:00Z', totals: {edits: 40, single: 30, runs: 8, checks: 2, filesWritten: 120, filesChanged: 118, pagesIn: 2400, itemsChanged: 600, itemsAdded: 40},
  single: {saves: 30, failures: 1, durationMs: 30000, timed: 30}, bulk: {runs: 8, checks: 2, failures: 1, filesProcessed: 130, matches: 900, durationMs: 200000, timed: 10},
  statuses: {success: 38, failed: 2}, editTypes: {addText: 12, editText: 20}, ruleTypes: {replace: 6}, stepTypes: {pageNumbers: 3},
  cad: {runs: 12, failures: 1, filesProcessed: 60, filesFailed: 1, filesWritten: 59, pagesIn: 240, pagesOut: 236, pagesScanned: 30, pagesFailed: 4,
    textsOut: 9000, unsureWords: 40, durationMs: 300000, timed: 12, statuses: {success: 11, partial_failure: 1}, colours: {smart: 12}, scales: {paper: 12},
    options: {readScans: 12, plottedLettering: 12}}};
const words = {addText: 'Added text', addImage: 'Added picture', addShape: 'Added shape', whiteout: 'White-out', highlight: 'Highlight', underline: 'Underline',
  strike: 'Strike-through', editText: 'Edited text', moveItem: 'Moved item', resizeItem: 'Resized item', restyleItem: 'Restyled item', deleteItem: 'Deleted item',
  rotatePages: 'Rotated pages', deletePages: 'Deleted pages', addPages: 'Added pages', reorderPages: 'Reordered pages', find: 'Find only', replace: 'Replace',
  format: 'Format text', move: 'Move', delete: 'Delete', text: 'Header / footer', pageNumbers: 'Page numbers', watermark: 'Watermark', stamp: 'Stamp picture',
  rotate: 'Rotate pages', metadata: 'Document properties',
  smart: 'Smart colours', black: 'All black', white: 'All white', pdf: 'Colours from the PDF', paper: 'Paper size', drawing: 'Drawing scale',
  factor: 'Custom scale', readScans: 'Read scanned pages', plottedLettering: 'Read plotted lettering', notesAsParagraphs: 'Notes as paragraphs',
  dimensionObjects: 'Dimension objects', symbolBlocks: 'Symbols as blocks', smallFiles: 'Smaller files', readPen: 'Read pen marks'};

// PDF to CAD lifetime totals for one account: numbers and setting names only, never counted as edits.
function AccountCadTotals({editing, seconds}) {
  const cad = editing?.cad || {};
  const settingsTable = (title, values) => <div><h3 className="al-subheading">{title}</h3>
    {!Object.keys(values || {}).length ? <p className="al-muted">None yet.</p> : <div className="al-table-wrap"><table className="al-table al-table--compact">
      <thead><tr><th scope="col">Setting</th><th scope="col" className="al-num">Runs</th></tr></thead>
      <tbody>{Object.entries(values).sort((a, b) => b[1] - a[1]).map(([key, value]) => <tr key={key}><td>{words[key] || key}</td><td className="al-num">{count(value)}</td></tr>)}</tbody>
    </table></div>}</div>;
  return <>
    <p className="al-note">Persistent PDF to CAD totals since {editing?.trackingSince ? new Date(editing.trackingSince).toLocaleString() : '—'}. Last conversion {editing?.lastConvertAt ? new Date(editing.lastConvertAt).toLocaleString() : '—'}.</p>
    <div className="al-kpis">
      <div className="al-kpi al-kpi--violet"><span className="al-kpi__title">Conversions</span><strong className="al-kpi__value">{count(cad.runs)}</strong><small className="al-kpi__note">{count(cad.failures)} with problems · avg {cad.timed ? seconds(cad.durationMs / cad.timed) : '—'}</small></div>
      <div className="al-kpi al-kpi--blue"><span className="al-kpi__title">Files converted</span><strong className="al-kpi__value">{count(cad.filesWritten)}</strong><small className="al-kpi__note">{count(cad.filesProcessed)} file attempts · {count(cad.filesFailed)} failed</small></div>
      <div className="al-kpi al-kpi--green"><span className="al-kpi__title">DXF files written</span><strong className="al-kpi__value">{count(cad.pagesOut)}</strong><small className="al-kpi__note">{count(cad.pagesIn)} pages · {count(cad.pagesFailed)} failed</small></div>
      <div className="al-kpi al-kpi--gold"><span className="al-kpi__title">Scanned pages read</span><strong className="al-kpi__value">{count(cad.pagesScanned)}</strong><small className="al-kpi__note">{count(cad.textsOut)} texts · {count(cad.unsureWords)} unsure words</small></div>
    </div>
    <div className="al-overview__grid">
      {settingsTable('Colours and size', {...cad.colours, ...cad.scales})}
      {settingsTable('Settings switched on', cad.options)}
    </div>
    <div className="al-stat-grid">{Object.entries(cad.statuses || {}).map(([key, value]) => <div key={key}><span>{key.replaceAll('_', ' ')}</span><strong>{count(value)}</strong></div>)}</div>
  </>;
}

// PDF editing lifetime totals for one account: numbers only, kept apart from its search totals.
function AccountEditTotals({editing, seconds}) {
  const totals = editing?.totals || {};
  const single = editing?.single || {};
  const bulk = editing?.bulk || {};
  const typeTable = (title, values) => <div><h3 className="al-subheading">{title}</h3>
    {!Object.keys(values || {}).length ? <p className="al-muted">None yet.</p> : <div className="al-table-wrap"><table className="al-table al-table--compact">
      <thead><tr><th scope="col">Kind</th><th scope="col" className="al-num">Times used</th></tr></thead>
      <tbody>{Object.entries(values).sort((a, b) => b[1] - a[1]).map(([key, value]) => <tr key={key}><td>{words[key] || key}</td><td className="al-num">{count(value)}</td></tr>)}</tbody>
    </table></div>}</div>;
  return <>
    <p className="al-note">Persistent PDF editing totals since {editing.trackingSince ? new Date(editing.trackingSince).toLocaleString() : '—'}. Checks (Bulk Edit without saving) count towards bulk activity only.</p>
    <div className="al-kpis">
      <div className="al-kpi al-kpi--violet"><span className="al-kpi__title">PDF Editor saves</span><strong className="al-kpi__value">{count(single.saves)}</strong><small className="al-kpi__note">{count(single.failures)} failed · avg {single.timed ? seconds(single.durationMs / single.timed) : '—'}</small></div>
      <div className="al-kpi al-kpi--blue"><span className="al-kpi__title">Bulk runs / checks</span><strong className="al-kpi__value">{count(bulk.runs)} / {count(bulk.checks)}</strong><small className="al-kpi__note">{count(bulk.filesProcessed)} file attempts · {count(bulk.failures)} with problems</small></div>
      <div className="al-kpi al-kpi--green"><span className="al-kpi__title">Copies saved</span><strong className="al-kpi__value">{count(totals.filesWritten)}</strong><small className="al-kpi__note">{count(totals.pagesIn)} pages · {count(totals.pagesChanged)} changed</small></div>
      <div className="al-kpi al-kpi--gold"><span className="al-kpi__title">Changes made</span><strong className="al-kpi__value">{count((totals.itemsChanged || 0) + (totals.itemsAdded || 0))}</strong><small className="al-kpi__note">{count(bulk.matches)} found by bulk rules</small></div>
    </div>
    <div className="al-overview__grid">
      {typeTable('PDF Editor changes', editing.editTypes)}
      {typeTable('Bulk edit rules and steps', {...editing.ruleTypes, ...editing.stepTypes})}
    </div>
    <div className="al-stat-grid">{Object.entries(editing.statuses || {}).map(([key, value]) => <div key={key}><span>{key.replaceAll('_', ' ')}</span><strong>{count(value)}</strong></div>)}</div>
  </>;
}

function AccountTotals({stats, seconds}) {
  const totals = stats?.totals || {};
  const modeTotals = stats?.modeTotals || {};
  const semantic = stats?.semantic || {};
  return <>
          <p className="al-note">Persistent totals since {new Date(stats.trackingSince).toLocaleString()}. These survive the 90-day event expiry and ignore the event filters below. Earlier searches are not included.</p>
          <div className="al-kpis">
            <div className="al-kpi al-kpi--violet"><span className="al-kpi__title">Searches</span><strong className="al-kpi__value">{count(totals.searches)}</strong><small className="al-kpi__note">All outcomes</small></div>
            <div className="al-kpi al-kpi--blue"><span className="al-kpi__title">Files processed / matched</span><strong className="al-kpi__value">{count(totals.filesProcessed)} / {count(totals.filesMatched)}</strong><small className="al-kpi__note">File attempts across searches, not unique files</small></div>
            <div className="al-kpi al-kpi--green"><span className="al-kpi__title">Result passages</span><strong className="al-kpi__value">{count(totals.passages)}</strong><small className="al-kpi__note">Matching passages, not keyword occurrences</small></div>
            <div className="al-kpi al-kpi--gold"><span className="al-kpi__title">Total search time</span><strong className="al-kpi__value">{seconds(totals.durationMs)}</strong><small className="al-kpi__note">{count(totals.timedSearches)} timed searches; interrupted durations excluded</small></div>
          </div>
          <p className="al-note">Keywords supplied: {count(totals.keywordCount)} across {count(totals.keywordCountKnownSearches)} searches with known counts. Exclusions supplied: {count(totals.excludedKeywordCount)} across {count(totals.excludedKeywordCountKnownSearches)} searches with known counts. Older clients may omit counts.</p>
          <div className="al-overview__grid">
            <div><h3 className="al-subheading">By search type</h3><div className="al-table-wrap"><table className="al-table al-table--compact"><thead><tr><th scope="col">Type</th><th scope="col" className="al-num">Searches</th><th scope="col" className="al-num">Files</th><th scope="col" className="al-num">Passages</th><th scope="col" className="al-num">Failed</th><th scope="col" className="al-num">Avg time</th></tr></thead><tbody>
              {Object.entries(stats.modes || {}).map(([mode, scopes]) => {
                const extra = modeTotals[mode] || {};
                const searches = Object.values(scopes).reduce((sum, value) => sum + value, 0);
                return <tr key={mode}><td><span className={`al-badge al-mode--${mode}`}><i className="al-dot" aria-hidden="true"/>{mode}</span></td><td className="al-num">{count(searches)}</td>
                  <td className="al-num">{extra.filesProcessed === undefined ? '—' : count(extra.filesProcessed)}</td><td className="al-num">{extra.passages === undefined ? '—' : count(extra.passages)}</td>
                  <td className="al-num">{extra.searches === undefined ? '—' : count(extra.failures)}</td><td className="al-num">{extra.timedSearches ? seconds(extra.durationMs / extra.timedSearches) : '—'}</td></tr>;
              })}
            </tbody></table></div></div>
            <div><h3 className="al-subheading">File types</h3><div className="al-table-wrap"><table className="al-table al-table--compact"><thead><tr><th scope="col">Type</th><th scope="col" className="al-num">Processed</th><th scope="col" className="al-num">Matched</th><th scope="col" className="al-num">Failed</th><th scope="col" className="al-num">Passages</th></tr></thead><tbody>
              {Object.entries(stats.formats || {}).map(([format, data]) => <tr key={format}><td>{format.toUpperCase()}</td><td className="al-num">{count(data.processed)}</td><td className="al-num">{count(data.matched)}</td><td className="al-num">{count(data.failed)}</td><td className="al-num">{count(data.passages)}</td></tr>)}
            </tbody></table></div></div>
          </div>
          <div className="al-stat-grid">
            {Object.entries(stats.statuses || {}).map(([key,value])=><div key={key}><span>{key.replaceAll('_',' ')}</span><strong>{count(value)}</strong></div>)}
            {['filesDiscovered','filesEligible','filesSkipped','filesFailed','filesPending'].map(key=><div key={key}><span>{key.replace(/^files/,'').replace(/([A-Z])/g,' $1').trim()}</span><strong>{count(totals[key])}</strong></div>)}
            {totals.cacheHits !== undefined && <div><span>Reused from index or cache</span><strong>{count(totals.cacheHits)}</strong></div>}
            {semantic.modelLoadMs !== undefined && <div><span>Semantic model time</span><strong>{seconds(semantic.modelLoadMs)}</strong></div>}
            {semantic.prepareMs !== undefined && <div><span>Semantic preparing time</span><strong>{seconds(semantic.prepareMs)}</strong></div>}
            {totals.passagesPrepared !== undefined && <div><span>Passages embedded</span><strong>{count(totals.passagesPrepared)}</strong></div>}
          </div>
  </>;
}
