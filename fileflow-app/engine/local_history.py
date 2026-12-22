"""Detailed search and file history, kept only on this PC and only for the signed-in account.

Rules (see ADMIN-LOGGING.md / project privacy rule):
- Nothing in this module is ever sent anywhere. It has no network code and is never
  read by the diagnostics outbox (admin_logs.py).
- Each account gets its own folder: %LOCALAPPDATA%/FileFlow/History/<sha256(account)[:24]>.
  Another account signed in on the same PC opens a different folder and a different key.
- Every detail (words, file names, paths, options) is encrypted before it is written.
  On Windows the per-account key is locked with DPAPI (tied to this Windows user), and
  each record is sealed with DPAPI plus that key, so the files are unreadable when copied
  off the PC, opened by another Windows user, or opened with another account's key.
- History only opens while an account is signed in. Signing out closes it.
- Users cannot pause or delete it (Tarek's decision, 2026-12-04); the store trims itself
  to the newest MAX_SEARCHES / MAX_FILES entries.

Stored per account:
- searches: one row per distinct set of settings (words, folders/files, file types and
  options). Running the same settings again updates that row (run count, last run).
- runs: when each search ran and how many files matched (for the activity chart).
- files: files the user opened, previewed, exported, or that matched a search.
- edits: PDF editing, kept apart from searching (added 2026-12-12). One row per PDF Editor save
  (kind 'single') or Bulk Edit run/check (kind 'bulk'): which files, where the copies went,
  what was changed (texts typed, rules and steps) and how it went. PDF to CAD conversions
  (kind 'cad', added 2026-12-22) live there too: which files, the DXF files written, the settings
  and what failed.
"""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

SCHEMA_VERSION = 1
MAX_SEARCHES = 500
MAX_RUNS = 20000
MAX_FILES = 2000
MAX_EDITS = 500
EDIT_KINDS = ('single', 'bulk', 'cad')
MAX_FOUND_FILES = 50          # Matched files remembered per search run.
MAX_HIT_FILES = 50            # Every saved file keeps its top matches with context.
MAX_HITS = 5                  # Top matches with context kept per file (about 60 KB per search at most).
MAX_TEXT = 2000               # Longest single word/path kept.
FILE_ACTIONS = ('opened', 'previewed', 'exported', 'found')
OPTION_KEYS = {
    'case_sensitive': bool, 'whole_word': bool, 'search_type': str, 'semantic_limit': int,
    'match_all': bool, 'exclude_keywords': list, 'fuzzy_tolerance': int, 'date_filter': str,
    'size_filter': str, 'search_scope': str, 'skip_junk': bool,
}
SEARCH_TYPES = ('standard', 'fuzzy', 'semantic')


class HistoryUnavailable(Exception):
    """History cannot be opened (signed out, or this PC cannot protect it)."""


# ---------------------------------------------------------------- protection

class DpapiProtector:
    """Windows DPAPI (CryptProtectData), bound to the current Windows user."""

    def __init__(self):
        if os.name != 'nt':
            raise HistoryUnavailable('History protection needs Windows.')
        import ctypes
        from ctypes import wintypes
        self._ctypes = ctypes

        class Blob(ctypes.Structure):
            _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]
        self._Blob = Blob
        crypt32 = ctypes.WinDLL('crypt32', use_last_error=True)
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        self._protect = crypt32.CryptProtectData
        self._unprotect = crypt32.CryptUnprotectData
        self._free = kernel32.LocalFree
        args = [ctypes.POINTER(Blob), wintypes.LPCWSTR, ctypes.POINTER(Blob), ctypes.c_void_p,
                ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
        self._protect.argtypes = args
        self._unprotect.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob), ctypes.c_void_p,
                                    ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
        self._free.argtypes = [ctypes.c_void_p]

    def _blob(self, data):
        buffer = self._ctypes.create_string_buffer(data, len(data))
        return self._Blob(len(data), self._ctypes.cast(buffer, self._ctypes.POINTER(self._ctypes.c_char))), buffer

    def _call(self, function, data, entropy, *extra):
        source, keep1 = self._blob(data)
        salt, keep2 = self._blob(entropy)
        output = self._Blob()
        CRYPTPROTECT_UI_FORBIDDEN = 0x1
        if not function(self._ctypes.byref(source), *extra, self._ctypes.byref(salt), None, None,
                        CRYPTPROTECT_UI_FORBIDDEN, self._ctypes.byref(output)):
            raise HistoryUnavailable('Could not unlock local history.')
        try:
            return self._ctypes.string_at(output.pbData, output.cbData)
        finally:
            self._free(self._ctypes.cast(output.pbData, self._ctypes.c_void_p))

    def seal(self, data, entropy):
        return self._call(self._protect, data, entropy, None)

    def open(self, data, entropy):
        return self._call(self._unprotect, data, entropy, None)


def default_protector():
    return DpapiProtector()


# ---------------------------------------------------------------- helpers

def base_directory():
    configured = os.environ.get('FILEFLOW_HISTORY_DIR')
    if configured:
        return Path(configured)
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'FileFlow' / 'History'


def account_folder(owner, base=None):
    return Path(base or base_directory()) / hashlib.sha256(str(owner).encode()).hexdigest()[:24]


def _text(value):
    return value[:MAX_TEXT] if isinstance(value, str) else ''


def _texts(values, limit=200):
    if not isinstance(values, (list, tuple)):
        values = [values]
    return [_text(value) for value in values if isinstance(value, str) and value.strip()][:limit]


def clean_options(options):
    options = options if isinstance(options, dict) else {}
    cleaned = {}
    for key, kind in OPTION_KEYS.items():
        if key not in options:
            continue
        value = options[key]
        if kind is bool:
            cleaned[key] = bool(value)
        elif kind is int and isinstance(value, (int, float)) and not isinstance(value, bool):
            cleaned[key] = int(value)
        elif kind is str and isinstance(value, str):
            cleaned[key] = value[:40]
        elif kind is list:
            cleaned[key] = _texts(value)
    if cleaned.get('search_type') not in SEARCH_TYPES:
        cleaned['search_type'] = 'standard'
    return cleaned


def search_settings(paths, keywords, extensions, options):
    """The part of a search that defines it; used to recognise a repeated search."""
    return {'keywords': _texts(keywords), 'paths': _texts(paths, 500),
            'extensions': sorted({str(ext).lower() for ext in extensions if isinstance(ext, str)})[:64]
            if isinstance(extensions, (list, tuple)) else None,
            'options': clean_options(options)}


SNIPPET_CHARS = 180


def short_snippet(match, limit=SNIPPET_CHARS):
    """A short line of the first match, kept so saved results are recognisable."""
    if not isinstance(match, dict):
        return ''
    focus = match.get('focus') if isinstance(match.get('focus'), dict) else None
    text = focus.get('text') if focus and isinstance(focus.get('text'), str) else match.get('context')
    if not isinstance(text, str):
        return ''
    text = ' '.join(text.split())
    if len(text) <= limit:
        return text
    at = text.find('[HIGHLIGHT]')
    start = max(0, at - limit // 3) if at >= 0 else 0
    piece = text[start:start + limit]
    # Never cut a highlight marker in half.
    if piece.count('[HIGHLIGHT]') > piece.count('[/HIGHLIGHT]'):
        piece += '[/HIGHLIGHT]'
    return ('…' if start else '') + piece.strip() + '…'


def _top_matches(matches):
    """The best MAX_HITS matches: highest score for semantic, otherwise the first ones in the file."""
    matches = [match for match in matches if isinstance(match, dict)]
    if any('score' in match for match in matches):
        matches = sorted(matches, key=lambda match: -(match.get('score') or 0))
    return matches[:MAX_HITS]


def search_outcome(response):
    response = response if isinstance(response, dict) else {}
    files = response.get('files') if isinstance(response.get('files'), list) else []
    matched = [item for item in files if isinstance(item, dict) and item.get('matches') and not item.get('error')]
    if (response.get('error')):
        status = 'failed'
    elif response.get('cancelled'):
        status = 'cancelled'
    else:
        status = 'success'
    if (response.get('options') or {}).get('search_type') == 'semantic' or any('score' in item for item in matched):
        matched = sorted(matched, key=lambda item: -(item.get('score') or 0))
    else:
        matched = sorted(matched, key=lambda item: -len(item.get('matches') or []))
    found = []
    for index, item in enumerate(matched[:MAX_FOUND_FILES]):
        if not isinstance(item.get('file'), str):
            continue
        matches = item.get('matches') or []
        entry = {'path': _text(item.get('file')), 'matches': len(matches), 'snippet': short_snippet(matches[0] if matches else None)}
        if index < MAX_HIT_FILES:
            entry['hits'] = [{'page': match.get('page') if isinstance(match.get('page'), int) else None,
                              'where': _text(match.get('location'))[:60] if isinstance(match.get('location'), str) else '',
                              'text': short_snippet(match, 220)}
                             for match in _top_matches(matches) if isinstance(match, dict)]
        found.append(entry)
    return {'status': status, 'matched': len(matched),
            'failed': sum(1 for item in files if isinstance(item, dict) and item.get('error')), 'found': found}


def _path_state(path):
    try:
        if os.path.isdir(path):
            return 'folder'
        if os.path.isfile(path):
            return 'file'
    except (OSError, ValueError, TypeError):
        pass
    return 'missing'


def _cad_file_view(item):
    """One converted file with what is still on this PC: the original, and the first DXF file that is left."""
    outputs = [path for path in item.get('outputs') or [] if isinstance(path, str) and path]
    left = next((path for path in outputs if _path_state(path) == 'file'), None)
    view = {**item, 'exists': _path_state(item.get('path') or '') == 'file', 'outputExists': left is not None}
    if left:
        view['openOutput'] = left
    return view


# ---------------------------------------------------------------- store

class LocalHistory:
    """One account's encrypted history. Open with LocalHistory.open(owner)."""

    def __init__(self, owner, folder, protector):
        self.owner = owner
        self.folder = Path(folder)
        self._protector = protector
        self._lock = threading.RLock()
        self.folder.mkdir(parents=True, exist_ok=True)
        self._key = self._load_key()
        self._connection = sqlite3.connect(str(self.folder / 'history.sqlite3'), timeout=5, check_same_thread=False)
        with self._lock, self._connection as connection:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.execute('PRAGMA secure_delete=ON')  # Deleted history is overwritten, not left in free pages.
            connection.execute('CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            connection.execute('CREATE TABLE IF NOT EXISTS searches(id INTEGER PRIMARY KEY, sig TEXT UNIQUE NOT NULL, created REAL NOT NULL, last_run REAL NOT NULL, runs INTEGER NOT NULL, data BLOB NOT NULL)')
            connection.execute('CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, search_id INTEGER NOT NULL, at REAL NOT NULL, matched INTEGER NOT NULL)')
            connection.execute('CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY, sig TEXT UNIQUE NOT NULL, last REAL NOT NULL, data BLOB NOT NULL)')
            connection.execute('CREATE INDEX IF NOT EXISTS searches_last ON searches(last_run DESC)')
            connection.execute('CREATE INDEX IF NOT EXISTS runs_at ON runs(at)')
            connection.execute('CREATE INDEX IF NOT EXISTS runs_search ON runs(search_id)')
            connection.execute('CREATE INDEX IF NOT EXISTS files_last ON files(last DESC)')
            connection.execute('CREATE TABLE IF NOT EXISTS edits(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, at REAL NOT NULL, data BLOB NOT NULL)')
            connection.execute('CREATE INDEX IF NOT EXISTS edits_at ON edits(at DESC)')
            connection.execute('INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)', ('schema', str(SCHEMA_VERSION)))

    @classmethod
    def open(cls, owner, base=None, protector=None):
        if not owner:
            raise HistoryUnavailable('Sign in to use history.')
        return cls(owner, account_folder(owner, base), protector or default_protector())

    def close(self):
        with self._lock:
            try:
                self._connection.close()
            except sqlite3.Error:
                pass

    # -- key and record sealing

    def _entropy(self, purpose):
        return f'FileFlow history {purpose} {self.owner}'.encode()

    def _load_key(self):
        path = self.folder / 'key.bin'
        if path.exists():
            return self._protector.open(path.read_bytes(), self._entropy('key'))
        key = secrets.token_bytes(32)
        temporary = path.with_suffix('.tmp')
        temporary.write_bytes(self._protector.seal(key, self._entropy('key')))
        os.replace(temporary, path)
        return key

    def _seal(self, value):
        return self._protector.seal(json.dumps(value, separators=(',', ':')).encode(), self._key)

    def _open(self, blob):
        return json.loads(self._protector.open(bytes(blob), self._key).decode())

    def _sig(self, kind, value):
        raw = json.dumps(value, sort_keys=True, separators=(',', ':')).encode()
        return hmac.new(self._key, kind.encode() + b'\0' + raw, hashlib.sha256).hexdigest()

    # -- writing

    def record_search(self, paths, keywords, extensions, options, response, at=None):
        settings = search_settings(paths, keywords, extensions, options)
        if not settings['keywords'] or not settings['paths']:
            return None
        outcome = search_outcome({**(response or {}), 'options': settings['options']})
        at = time.time() if at is None else at
        sig = self._sig('search', settings)
        with self._lock, self._connection as connection:
            row = connection.execute('SELECT id, data, runs FROM searches WHERE sig=?', (sig,)).fetchone()
            if row:
                search_id, runs = row[0], row[2] + 1
                data = {**self._open(row[1]), 'last': outcome}
                connection.execute('UPDATE searches SET last_run=?, runs=?, data=? WHERE id=?', (at, runs, self._seal(data), search_id))
            else:
                data = {**settings, 'last': outcome}
                search_id = connection.execute('INSERT INTO searches(sig, created, last_run, runs, data) VALUES(?,?,?,?,?)',
                                               (sig, at, at, 1, self._seal(data))).lastrowid
            connection.execute('INSERT INTO runs(search_id, at, matched) VALUES(?,?,?)', (search_id, at, outcome['matched']))
            for item in outcome['found'][:10]:
                self._touch_file(connection, item['path'], 'found', at)
            self._prune(connection)
        return search_id

    def record_file(self, path, action, at=None):
        if action not in FILE_ACTIONS or not isinstance(path, str) or not path.strip():
            return False
        with self._lock, self._connection as connection:
            self._touch_file(connection, _text(path), action, time.time() if at is None else at)
            self._prune(connection)
        return True

    def record_edit(self, kind, data, at=None):
        """One PDF Editor save (kind 'single'), Bulk Edit run/check (kind 'bulk') or PDF to CAD run (kind 'cad')."""
        if kind not in EDIT_KINDS or not isinstance(data, dict):
            return None
        at = time.time() if at is None else at
        with self._lock, self._connection as connection:
            edit_id = connection.execute('INSERT INTO edits(kind, at, data) VALUES(?,?,?)', (kind, at, self._seal(data))).lastrowid
            connection.execute('DELETE FROM edits WHERE id NOT IN (SELECT id FROM edits ORDER BY at DESC LIMIT ?)', (MAX_EDITS,))
        return edit_id

    def _touch_file(self, connection, path, action, at):
        sig = self._sig('file', os.path.normcase(path))
        row = connection.execute('SELECT data FROM files WHERE sig=?', (sig,)).fetchone()
        data = self._open(row[0]) if row else {'path': path, 'counts': {}}
        data['counts'][action] = data['counts'].get(action, 0) + 1
        # "Found in a search" never hides a more meaningful last action like opened.
        if action != 'found' or 'action' not in data:
            data['action'] = action
        data['path'] = path
        connection.execute('INSERT INTO files(sig, last, data) VALUES(?,?,?) ON CONFLICT(sig) DO UPDATE SET last=excluded.last, data=excluded.data',
                           (sig, at, self._seal(data)))

    def _prune(self, connection):
        connection.execute('DELETE FROM searches WHERE id NOT IN (SELECT id FROM searches ORDER BY last_run DESC LIMIT ?)', (MAX_SEARCHES,))
        connection.execute('DELETE FROM runs WHERE search_id NOT IN (SELECT id FROM searches)')
        connection.execute('DELETE FROM runs WHERE id NOT IN (SELECT id FROM runs ORDER BY at DESC LIMIT ?)', (MAX_RUNS,))
        connection.execute('DELETE FROM files WHERE id NOT IN (SELECT id FROM files ORDER BY last DESC LIMIT ?)', (MAX_FILES,))

    # -- reading

    def _search_view(self, row, check_paths=False):
        search_id, created, last_run, runs, blob = row
        data = self._open(blob)
        view = {'id': search_id, 'created': created, 'lastRun': last_run, 'runs': runs,
                'keywords': data['keywords'], 'paths': data['paths'], 'extensions': data['extensions'],
                'options': data['options'], 'last': data.get('last', {})}
        if check_paths:
            view['pathStates'] = {path: _path_state(path) for path in data['paths']}
            view['last'] = {**view['last'], 'found': [{**item, 'exists': _path_state(item['path']) == 'file'}
                                                      for item in view['last'].get('found', [])]}
        return view

    def searches(self, limit=50, check_paths=False):
        limit = max(1, min(MAX_SEARCHES, int(limit)))
        with self._lock:
            rows = self._connection.execute('SELECT id, created, last_run, runs, data FROM searches ORDER BY last_run DESC LIMIT ?', (limit,)).fetchall()
        return [self._search_view(row, check_paths) for row in rows]

    def search(self, search_id):
        with self._lock:
            row = self._connection.execute('SELECT id, created, last_run, runs, data FROM searches WHERE id=?', (int(search_id),)).fetchone()
        return self._search_view(row, True) if row else None

    def files(self, limit=50, check_paths=False):
        limit = max(1, min(MAX_FILES, int(limit)))
        with self._lock:
            rows = self._connection.execute('SELECT id, last, data FROM files ORDER BY last DESC LIMIT ?', (limit,)).fetchall()
        items = []
        for file_id, last, blob in rows:
            data = self._open(blob)
            item = {'id': file_id, 'last': last, 'path': data['path'], 'action': data.get('action', 'found'), 'counts': data.get('counts', {})}
            if check_paths:
                item['exists'] = _path_state(data['path']) == 'file'
            items.append(item)
        return items

    def _edit_view(self, row, check_paths=False, deep=False):
        edit_id, kind, at, blob = row
        data = self._open(blob)
        view = {'id': edit_id, 'kind': kind, 'at': at, **data}
        if kind in ('bulk', 'cad') and not deep:
            # Lists stay light: the full file list comes with get_history_edit(id).
            view['files'] = (data.get('files') or [])[:5]
            view['moreFiles'] = max(0, len(data.get('files') or []) - 5)
        if check_paths:
            if kind == 'single':
                view['sourceExists'] = _path_state(data.get('source') or '') == 'file'
                view['outputExists'] = _path_state(data.get('output') or '') == 'file'
            elif deep and kind == 'bulk':  # every file of a run is only checked when that one run is opened
                view['files'] = [{**item, 'exists': _path_state(item.get('path') or '') == 'file',
                                  **({'outputExists': _path_state(item['output']) == 'file'} if item.get('output') else {})}
                                 for item in data.get('files') or []]
            elif deep and kind == 'cad':
                view['files'] = [_cad_file_view(item) for item in data.get('files') or [] if isinstance(item, dict)]
            if kind in ('bulk', 'cad'):
                folder = (data.get('output') or {}).get('folder')
                if folder:
                    view['outputExists'] = _path_state(folder) == 'folder'
        return view

    def edits(self, limit=50, check_paths=False):
        limit = max(1, min(MAX_EDITS, int(limit)))
        with self._lock:
            rows = self._connection.execute('SELECT id, kind, at, data FROM edits ORDER BY at DESC LIMIT ?', (limit,)).fetchall()
        return [self._edit_view(row, check_paths) for row in rows]

    def edit(self, edit_id):
        with self._lock:
            row = self._connection.execute('SELECT id, kind, at, data FROM edits WHERE id=?', (int(edit_id),)).fetchone()
        return self._edit_view(row, True, True) if row else None

    def edit_activity(self, days=182):
        since = time.time() - max(1, min(400, int(days))) * 86400
        with self._lock:
            rows = self._connection.execute('SELECT at FROM edits WHERE at>=? ORDER BY at', (since,)).fetchall()
        return [row[0] for row in rows]

    def activity(self, days=182):
        since = time.time() - max(1, min(400, int(days))) * 86400
        with self._lock:
            rows = self._connection.execute('SELECT at FROM runs WHERE at>=? ORDER BY at', (since,)).fetchall()
        return [row[0] for row in rows]

    def counts(self):
        with self._lock:
            return {name: self._connection.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0] for name in ('searches', 'runs', 'files', 'edits')}


class HistoryManager:
    """Opens the signed-in account's history and closes it when the account changes."""

    def __init__(self, base=None, protector_factory=None):
        self._base = base
        self._protector_factory = protector_factory or default_protector
        self._lock = threading.Lock()
        self._current = None

    def for_owner(self, owner):
        with self._lock:
            if not owner:
                self._close()
                raise HistoryUnavailable('Sign in to use history.')
            if self._current is not None and self._current.owner == owner:
                return self._current
            self._close()
            self._current = LocalHistory.open(owner, self._base, self._protector_factory())
            return self._current

    def close(self):
        with self._lock:
            self._close()

    def _close(self):
        if self._current is not None:
            self._current.close()
            self._current = None
