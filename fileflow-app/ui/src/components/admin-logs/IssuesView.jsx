import React from 'react';
import { AlertOctagon, FileType2, GitBranch } from 'lucide-react';
import { Panel } from './Overview';
import { formatLabel, label, ms, number, percent } from './logFormat';

export default function IssuesView({summary, onFilter}) {
  const maxIssue = Math.max(1, ...summary.topErrors.map(issue => issue.count));
  return <div className="al-issues">
    <Panel title="Recurring problems" icon={AlertOctagon} hint="Grouped by error, step, file type and app version. Click an error to filter.">
      {!summary.topErrors.length ? <p className="al-empty-inline">No technical errors in this view. Nice.</p> :
        <div className="al-table-wrap"><table className="al-table">
          <thead><tr><th scope="col">Error</th><th scope="col">Failed while</th><th scope="col">File type</th><th scope="col">Version</th><th scope="col" className="al-num">Times</th><th scope="col" className="al-num">Accounts</th></tr></thead>
          <tbody>{summary.topErrors.map(issue => <tr key={issue.fingerprint}>
            <td><button type="button" className="ui-link ui-link--strong" onClick={() => onFilter('code', issue.code)}>{label(issue.code)}</button>
              <span className="al-inline-bar" aria-hidden="true"><span style={{width: `${issue.count / maxIssue * 100}%`}}/></span></td>
            <td><button type="button" className="ui-link" onClick={() => onFilter('stage', issue.stage)}>{label(issue.stage)}</button></td>
            <td><button type="button" className="ui-link" onClick={() => onFilter('format', issue.format)}>{formatLabel(issue.format)}</button></td>
            <td>{issue.version}</td><td className="al-num">{number(issue.count)}</td><td className="al-num">{number(issue.affectedUsers)}</td>
          </tr>)}</tbody>
        </table></div>}
    </Panel>
    <div className="al-overview__grid">
      <Panel title="App versions" icon={GitBranch} hint="Compare releases">
        <div className="al-table-wrap"><table className="al-table al-table--compact">
          <thead><tr><th scope="col">Version</th><th scope="col" className="al-num">Records</th><th scope="col" className="al-num">Problem rate</th><th scope="col" className="al-num">Median</th><th scope="col" className="al-num">95%</th></tr></thead>
          <tbody>{summary.versions.map(version => <tr key={version.version}>
            <td><button type="button" className="ui-link" onClick={() => onFilter('version', version.version)}>{version.version}</button></td>
            <td className="al-num">{number(version.events)}</td><td className="al-num">{percent(version.failures, version.events)}</td>
            <td className="al-num">{ms(version.medianMs)}</td><td className="al-num">{ms(version.p95Ms)}</td>
          </tr>)}</tbody>
        </table></div>
      </Panel>
      <Panel title="File types" icon={FileType2} hint="Average time per file">
        {!summary.formats.length ? <p className="al-empty-inline">No files processed in this view.</p> : <div className="al-table-wrap"><table className="al-table al-table--compact">
          <thead><tr><th scope="col">Type</th><th scope="col" className="al-num">Processed</th><th scope="col" className="al-num">Failed</th><th scope="col" className="al-num">Fail rate</th><th scope="col" className="al-num">Avg time</th></tr></thead>
          <tbody>{summary.formats.map(format => <tr key={format.format}>
            <td><button type="button" className="ui-link" onClick={() => onFilter('format', format.format)}>{formatLabel(format.format)}</button></td>
            <td className="al-num">{number(format.processed)}</td><td className="al-num">{number(format.failed)}</td>
            <td className={`al-num${format.failed ? ' al-bad-text' : ''}`}>{percent(format.failed, format.processed)}</td>
            <td className="al-num">{ms(format.processed ? format.processingMs / format.processed : null)}</td>
          </tr>)}</tbody>
        </table></div>}
      </Panel>
    </div>
  </div>;
}
