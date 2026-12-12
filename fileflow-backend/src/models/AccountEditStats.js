import mongoose from 'mongoose';

// PDF editing totals per account (PDF Editor saves and Bulk Edit runs/checks), kept apart from
// search totals. Numbers and closed names only: never file names, paths or the words edited.
const schema = new mongoose.Schema({
  _id: {type: mongoose.Schema.Types.ObjectId, ref: 'User'},
  trackingSince: {type: Date, required: true},
  lastReceivedAt: Date, lastEditAt: Date,
  totals: {type: mongoose.Schema.Types.Mixed, default: {}},
  single: {type: mongoose.Schema.Types.Mixed, default: {}},
  bulk: {type: mongoose.Schema.Types.Mixed, default: {}},
  statuses: {type: mongoose.Schema.Types.Mixed, default: {}},
  editTypes: {type: mongoose.Schema.Types.Mixed, default: {}},
  ruleTypes: {type: mongoose.Schema.Types.Mixed, default: {}},
  stepTypes: {type: mongoose.Schema.Types.Mixed, default: {}},
}, {strict: 'throw', versionKey: false});
export default mongoose.model('AccountEditStats', schema);
