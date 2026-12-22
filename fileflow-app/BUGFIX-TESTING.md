# Desktop bugfix verification

Run from `fileflow-app` using the Python environment used by the desktop app:

```powershell
python -m unittest discover -s tests -v
cd ui
node tests/auth-store.test.cjs
node tests/search-hook.test.mjs
node tests/profile-actions.test.mjs
npm run build
```

The Python suite uses temporary documents and localhost HTTP servers. It does not
open the GUI, contact production, or build an executable. The JavaScript hook tests
use deterministic state/dependency harnesses; they are not a native WebView UI test.
The UI build is a frontend compilation check only.

From `fileflow-backend`:

```powershell
node --test tests/account-regressions.test.js
```

Backend tests mock database and Google calls. They never connect to live services.

The desktop still uses its existing hosted API by default. Backend source fixes
must be deployed separately before the hosted service gains those fixes.

Restart the desktop after updating Python bridge code. OCR, bulk editing,
metadata tools, static dashboards/settings, and dormant telemetry remain unchanged.
Search counts describe matching passages; grouping and export rows are preserved.
Cancellation is cooperative: a parser already in a native call can finish that
call before observing the cancellation flag. Processes are kept warm for reuse.
