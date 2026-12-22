# Admin diagnostics

The desktop records technical events for every authenticated search, independently
of search mode/scope/options. The old search-history model, endpoints and client
service have been retired. No user-facing search history is created.

## Data and access

Events contain random operation IDs, account association, timestamps, outcomes,
configuration flags, counts, aggregate formats, app/parser versions, durations,
cache counts, and controlled error codes/component names. Exceptions are classified
locally; raw messages, tracebacks, filenames, paths, search terms, excluded terms,
snippets, full document text, file hashes and credentials are not submitted.

The server validates a strict, closed payload before writing to the new `adminlogs`
collection. Identity/role are taken from verified authentication, never the payload.
Only administrators can read lists or summaries. Users can submit their own events
but have no read endpoint. The route guard and all three navigation layouts also
require the admin role. A user's device owner can naturally inspect their own local
technical outbox; app RBAC is enforced for the shared server records.

The new page is `/admin/logs` in the desktop's hash router, labelled **Admin Logs**.
It provides filters, pagination, event inspection, error grouping/affected account
counts, format and version comparisons, and median/P95 performance. Summary metrics
are explicitly limited to the latest 5,000 matching records; total counts cover all
matching retained records. Receipt-time filters work even if client clocks differ.

Matching-passage totals retain existing grouping, not individual occurrence counts.
Processing/prefilter time is summed worker time and may exceed wall time. Skipped
counts include unsupported/unselected formats, metadata filters and duplicate
discovery visits. Actual file-read failures are distinguished from zero matches.
There are at most 64 grouped error categories per event; `errorGroupsOmitted`
reports any additional categories. Total failed-file counts remain complete.

Preview records describe preview preparation/text extraction, not the native PDF
viewer's internal rendering. Export records describe the real workbook operation,
not cancellation of a save-file dialog. Those operations link to their search ID.

## Delivery and durability

`engine/admin_logs.py` keeps a SQLite WAL outbox in
`%LOCALAPPDATA%/FileFlow/Diagnostics/outbox.sqlite3`. It persists operation start
and final outcome in two small, fully synchronous local transactions. Background
HTTP batches never run while holding the local storage lock. Account queues are
separate, tokens stay in memory/OS keyring, and only explicit server acknowledgements
remove events. Duplicate delivery is idempotent by account plus event ID.

Failed uploads retry with backoff and survive restarts. Settings and the admin page
show local delivery health. A process that terminates mid-operation is detected on
the next app start and its record is finalized as interrupted. Another live app
instance is not interrupted. PID checks on Windows use read-only process queries.

The server acknowledges only after a successful majority/journalled MongoDB write.
Server records expire 90 days after receipt via a TTL index and are excluded from
read queries after expiry. Unacknowledged outbox records are never silently evicted.
Old search-event database records are not migrated or automatically deleted.

No system can guarantee persistence with a failed/full disk, destroyed outbox,
permanently invalid credentials, or an unreachable backend forever. Storage errors
retain an in-memory retry where possible and show a warning without breaking search.
Interrupted operations cannot reach the server until the app runs again. Normal
offline/backend failures preserve durable events for later delivery.

## Deployment

1. Deploy the updated `fileflow-backend` source through your normal process.
   Startup awaits `AdminLog.init()` so unique/TTL indexes exist before accepting
   traffic. The MongoDB account must be allowed to create collections/indexes.
2. Restart the desktop with `start-dev.bat` to load the Python bridge and UI source.
   Existing EXEs and generated UI bundles are not updated by these source changes.
3. Sign in as an administrator, open **Admin Logs**, perform a search, then refresh.
   Other accounts produce logs but cannot see this page or read its API.
4. Publish the accompanying privacy/terms copy with the website when releasing
   this behavior: technical logging is automatic and account-linked, not anonymous
   or opt-in. No other placeholder functionality is enabled by this feature.

Production defaults remain the existing Railway API. For local development only,
set `FILEFLOW_API_URL=http://127.0.0.1:5000/api` before starting the desktop; this
selects the dev Vite proxy, Python sign-in exchange and diagnostic uploader together.
Set `FILEFLOW_VERSION` to a numeric release version for release comparisons. The
fallback `0.0.0` matches the current UI manifest; parser versions are detected.
`FILEFLOW_DIAGNOSTICS_DIR` can redirect the local outbox for isolated tests.

No push, remote deployment, live test records, legacy-data purge or EXE build is
performed automatically. A backend that has not been deployed yields
`BACKEND_NOT_DEPLOYED` delivery status while events stay queued.

## Checks

From `fileflow-app`:

```powershell
python -m unittest discover -s tests -v
cd ui
node tests/auth-store.test.cjs
node tests/search-hook.test.mjs
node tests/profile-actions.test.mjs
node tests/admin-access.test.mjs
npm run build
```

From `fileflow-backend`:

```powershell
node --test tests/*.test.js
```

Tests use temporary documents/outboxes, mocked uploads/MongoDB and localhost HTTP.
They do not submit test diagnostics to the production database.


## Per-user admin statistics

The Admin Logs tab now has an account picker (name, handle, or account ID),
clickable account names in events, and permanent per-account numeric totals.
Selecting an account also filters the retained event list and sampled summary.
Persistent totals ignore event filters and are not limited to 5,000 events.
They start with searches delivered after this update; no historical backfill is
claimed. Older clients contribute file/timing totals but not unknown term counts.
Keyword counts count non-empty supplied entries (a phrase is one entry), not words
inside a phrase. No actual search or excluded terms are transmitted.

Operational records expire 90 days after receipt. Separate numeric account totals
and minimal account/event deduplication keys do not expire. Deduplication keys
contain no terms, paths, filenames, contents, metrics or timestamps. Totals count
file attempts across searches, not unique documents. Results count passages.
Preview and export events do not increment search totals. Interrupted durations
are excluded, and count coverage is shown for clients that omit keyword counts.

Backend ingestion uses a MongoDB transaction for logs, receipts and counters,
with majority/journaled commit before acknowledging delivery. MongoDB must run as
a replica set (including Atlas) or sharded cluster; standalone MongoDB does not
support transactions. Failed transactions are retried by the background outbox;
they do not affect search execution. No website user-statistics routes or screens
have been added. New routes under /api/admin-logs/accounts require an admin role.


## Semantic search records and filters (2026-11-15)

Semantic searches were already logged as mode `semantic`; they now carry the same
level of detail as other searches, still with no description text, paths, file
names or passages:

- metrics: `discoveryMs`, `engineMs`, `modelLoadMs` (worker start + query), `prepareMs`
  (embedding uncached files), `scoringMs`, `passagesPrepared`, `passagesScored`,
  `firstResultMs`, `warmStart`, per-format `processingMs`;
- config: `resultLimit`, `semanticBackend` (onnx / onnx-int8 / torch / other),
  `semanticDevice` (cpu / gpu), `semanticFallback`;
- error codes: `SEMANTIC_NOT_INSTALLED`, `SEMANTIC_TIMEOUT`, `SEMANTIC_WORKER_FAILED`,
  `INVALID_INPUT`. Newer formats (doc, rtf, xls, xlsm, xlsb, ods, eml, msg, zip) are
  reported by name instead of `other`.

Per-account totals add `modeTotals.<mode>` (searches, files, passages, failures, time),
`semantic.*` timing sums and runtime counts, and cache / passage totals.

Contract fix: searches that skipped junk folders sent `metrics.foldersSkipped`, which
the server rejected, so whole batches stayed queued. The backend now accepts it, and
`log_contract.METRIC_KEYS` drops any metric the server does not know before saving.
`tests/test_log_contract.py` checks the Python lists against the backend schema.

The Admin Logs page has Overview / Events / Problems / Accounts tabs, quick filters for
operation, search type and outcome, an "All filters" panel for every field the backend
accepts (35 filters), sorting, a daily activity chart and a structured event drawer.
`GET /api/admin-logs/facets` (admin only) lists the versions present for the dropdowns.
