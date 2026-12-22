import AccountSearchStats from '../models/AccountSearchStats.js';
import AccountEditStats from '../models/AccountEditStats.js';
import {catchAsync} from '../utils/catchAsync.js';

// Identity comes exclusively from the verified session, never route/query input.
// Search totals at the top level (as before); PDF editing totals under `editing`, kept separate
// (PDF to CAD conversions are in `editing.cad`).
export const getMyStatistics = catchAsync(async (req, res) => {
  const [data, editing] = await Promise.all([
    AccountSearchStats.findById(req.user._id)
      .select('trackingSince lastReceivedAt lastSearchAt totals formats modes modeTotals semantic statuses -_id').lean(),
    AccountEditStats.findById(req.user._id)
      .select('trackingSince lastReceivedAt lastEditAt lastConvertAt totals single bulk statuses editTypes ruleTypes stepTypes cad -_id').lean(),
  ]);
  res.set('Cache-Control', 'no-store');
  res.json({success: true, data: data || editing ? {...(data || {}), editing: editing || null} : null});
});
