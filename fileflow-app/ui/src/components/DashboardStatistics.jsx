import React from 'react';
import { BarChart3, Search } from 'lucide-react';
import Skeleton from './common/Skeleton';
import { digest } from './dashboard/dashFormat';
import { FormatsPanel, HabitsPanel, Hero, ModesPanel, OutcomesPanel, SemanticPanel, SimpleSummary, Tiles, TypeDonut } from './dashboard/StatsSections';

// Stand-in numbers for the very first load on a PC, before any real statistics were seen here.
export const SAMPLE_STATISTICS = {
  totals: { searches: 48, filesProcessed: 12400, filesMatched: 560, passages: 10400, durationMs: 2700000, timedSearches: 48, keywordCount: 96, excludedKeywordCount: 4,
    keywordCountKnownSearches: 48, excludedKeywordCountKnownSearches: 48, cacheHits: 6200, cacheMisses: 6200, filesFailed: 12, passagesMatched: 10400 },
  formats: { pdf: { processed: 4200, matched: 220 }, docx: { processed: 2600, matched: 120 }, xlsx: { processed: 1900, matched: 80 }, txt: { processed: 1500, matched: 60 },
    csv: { processed: 900, matched: 40 }, pptx: { processed: 700, matched: 30 }, md: { processed: 600, matched: 10 } },
  modes: { standard: { content: 40, name: 2 }, fuzzy: { content: 4 }, semantic: { content: 2 } },
  modeTotals: { standard: { searches: 42, durationMs: 2300000, timedSearches: 42, filesProcessed: 10000, filesMatched: 480 },
    fuzzy: { searches: 4, durationMs: 250000, timedSearches: 4, filesProcessed: 1500, filesMatched: 50 },
    semantic: { searches: 2, durationMs: 150000, timedSearches: 2, filesProcessed: 900, filesMatched: 30 } },
  statuses: { success: 46, failed: 1, cancelled: 1 },
  lastSearchAt: '2026-01-01T00:00:00Z', firstSearchAt: '2025-12-01T00:00:00Z', trackingSince: '2025-12-01T00:00:00Z',
};

function StatsView({data, loading = false, name, onSearch, view}) {
  const d = digest(data);
  if (!d.searches) return <section className="db-welcome">
    <span className="db-welcome__icon" aria-hidden="true"><BarChart3 size={28}/></span>
    <h2>Your statistics start with your first search</h2>
    <p>Run a search and this page fills in with how much you've searched, which file types you work with and how fast results arrive.</p>
    <button type="button" className="ui-button ui-button--gold" onClick={onSearch}><Search size={16}/>Start a search</button>
  </section>;
  if (view !== 'detailed') return <>
    <Hero d={d} name={name} simple><TypeDonut formats={d.formats}/></Hero>
    <SimpleSummary d={d}/>
  </>;
  return <>
    <Hero d={d} name={name}/>
    <Tiles d={d}/>
    <div className="db-columns">
      <div className="db-column">
        <ModesPanel d={d} onSearch={onSearch}/>
        <FormatsPanel d={d}/>
      </div>
      <div className="db-column">
        <OutcomesPanel d={d}/>
        <HabitsPanel d={d}/>
        <SemanticPanel d={d} onSearch={onSearch}/>
      </div>
    </div>
  </>;
}

const hasSearches = data => Boolean(digest(data).searches);

// Personal totals only: numbers, never file names, paths or search words.
// `shape` is the statistics this PC loaded last time: the skeleton is drawn from it, so it has the same size.
export default function DashboardStatistics({data, loading, error, name, onRetry, onSearch, view = 'simple', shape}) {
  if (loading && !data) {
    const stand = shape || SAMPLE_STATISTICS;
    return <Skeleton className={hasSearches(stand) ? 'db-stats' : ''} label="Loading your statistics">
      <StatsView data={stand} name={name} view={view}/>
    </Skeleton>;
  }
  if (error) return <div className="db-alert" role="alert"><span>{error}</span><button type="button" className="ui-button" onClick={onRetry}>Try again</button></div>;
  if (!hasSearches(data)) return <StatsView data={data} name={name} onSearch={onSearch} view={view}/>;
  return <div className={`db-stats${loading ? ' db-stats--busy' : ''}`} aria-busy={loading}>
    <StatsView data={data} loading={loading} name={name} onSearch={onSearch} view={view}/>
  </div>;
}
