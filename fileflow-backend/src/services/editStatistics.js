// Permanent per-account PDF editing totals. Every key below comes from the closed event schema.
const sums = ['filesProcessed', 'filesFailed', 'filesChanged', 'filesWritten', 'filesSkipped', 'pagesIn', 'pagesOut',
  'pagesChanged', 'matches', 'itemsAdded', 'itemsChanged', 'overlaps', 'itemsFitted', 'itemsSkipped'];

export const isEditEvent = event => event.kind === 'pdf_edit' || event.kind === 'pdf_bulk';

export function editIncrementsFor(events) {
  const increments = {};
  const add = (key, value) => { if (value) increments[key] = (increments[key] || 0) + value; };
  for (const event of events) {
    // single = one PDF Editor save; bulk run = edited copies written; bulk check = counted only.
    const group = event.kind === 'pdf_edit' ? 'single' : event.config.bulkRun === 'scan' ? 'checks' : 'runs';
    const section = event.kind === 'pdf_edit' ? 'single' : 'bulk';
    add('totals.edits', 1);
    add(`totals.${group}`, 1);
    add(`statuses.${event.status}`, 1);
    add(`${section}.${group === 'single' ? 'saves' : group}`, 1);
    if (['failed', 'partial_failure'].includes(event.status)) add(`${section}.failures`, 1);
    for (const field of sums) {
      add(`${section}.${field}`, event.metrics[field] || 0);
      // A check (scan) changes nothing, so it does not add to the "edited" totals.
      if (group !== 'checks') add(`totals.${field}`, event.metrics[field] || 0);
    }
    if (event.status !== 'interrupted') {
      add(`${section}.durationMs`, event.metrics.durationMs);
      add(`${section}.timed`, 1);
    }
    for (const type of event.config.editTypes || []) add(`editTypes.${type}`, 1);
    for (const type of event.config.ruleTypes || []) add(`ruleTypes.${type}`, 1);
    for (const type of event.config.stepTypes || []) add(`stepTypes.${type}`, 1);
  }
  return increments;
}
