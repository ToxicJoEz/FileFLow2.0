import mongoose from 'mongoose';

// PDF editing totals per account (PDF Editor saves and Bulk Edit runs/checks), kept apart from
// search totals. Numbers and closed names only: never file names, paths or the words edited.
// PDF to CAD conversions have their own section (`cad`) and are not counted as edits.
const schema = new mongoose.Schema({
  _id: {type: mongoose.Schema.Types.ObjectId, ref: 'User'},
  trackingSince: {type: Date, required: true},
  lastReceivedAt: Date, lastEditAt: Date, lastConvertAt: Date,
  totals: {type: mongoose.Schema.Types.Mixed, default: {}},
  single: {type: mongoose.Schema.Types.Mixed, default: {}},
  bulk: {type: mongoose.Schema.Types.Mixed, default: {}},
  statuses: {type: mongoose.Schema.Types.Mixed, default: {}},
  editTypes: {type: mongoose.Schema.Types.Mixed, default: {}},
  ruleTypes: {type: mongoose.Schema.Types.Mixed, default: {}},
  stepTypes: {type: mongoose.Schema.Types.Mixed, default: {}},
  cad: {type: mongoose.Schema.Types.Mixed, default: {}},
}, {strict: 'throw', versionKey: false});
export default mongoose.model('AccountEditStats', schema);
