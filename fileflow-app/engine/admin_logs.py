"""Durable technical outbox. No network operation runs on a search thread."""
import base64
import json
import os
import re
import sqlite3
import threading
import time
import uuid
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from contextlib import contextmanager
from .log_contract import CAD_KINDS, PDF_KINDS, environment, known_metrics, utc_now


def token_owner(token):
    # Routing hint only. The server verifies the JWT and derives the actual actor.
    try:
        part = token.split('.')[1]
        value = json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4))).get('id')
        return value if isinstance(value, str) and re.fullmatch(r'[a-fA-F0-9]{24}', value) else None
    except (ValueError, AttributeError, IndexError, TypeError):
        return None


def process_alive(pid):
    if pid == os.getpid():
        return True
    if os.name == 'nt':
        # os.kill(pid, 0) is not a safe liveness probe on Windows.
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5  # Access denied: preserve another process's work.
        try:
            status = wintypes.DWORD()
            return not kernel.GetExitCodeProcess(handle, ctypes.byref(status)) or status.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


class AdminLogOutbox:
    def __init__(self, token_provider, directory=None, endpoint=None, start_worker=True, sender=None):
        directory = Path(directory or os.environ.get('FILEFLOW_DIAGNOSTICS_DIR') or
                         Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'FileFlow' / 'Diagnostics')
        self.path = directory / 'outbox.sqlite3'
        self.token_provider = token_provider
        self.endpoint = endpoint or os.environ.get('FILEFLOW_API_URL', 'https://fileflow20-production.up.railway.app/api').rstrip('/') + '/admin-logs/batch'
        self.sender = sender or self._send
        self._memory = {}
        self._lock = threading.RLock()
        self._connection = None
        self._wake = threading.Event()
        self._stop = threading.Event()
        self.last_error = None
        self._initialized = False
        self._environment = environment()
        try:
            self._initialize()
            self._recover()
        except (OSError, sqlite3.Error, ValueError):
            self.last_error = 'LOCAL_STORAGE_UNAVAILABLE'
        if start_worker:
            threading.Thread(target=self._run, daemon=True, name='FileFlow admin logs').start()

    @contextmanager
    def _connect(self):
        # Keep WAL open between operations. Reopening/checkpointing it for each
        # record costs much more than the actual small, durable transactions.
        with self._lock:
            if self._stop.is_set():
                raise sqlite3.ProgrammingError('Outbox is closed')
            if self._connection is None:
                self._connection = sqlite3.connect(self.path, timeout=0.02, check_same_thread=False)
                self._connection.execute('PRAGMA synchronous=FULL')
            with self._connection:
                yield self._connection

    def _initialize(self):
        if self._initialized:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.execute('CREATE TABLE IF NOT EXISTS outbox (id TEXT PRIMARY KEY, owner TEXT NOT NULL, payload TEXT NOT NULL, ready INTEGER NOT NULL, pid INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL DEFAULT 0)')
            connection.execute('CREATE INDEX IF NOT EXISTS pending_owner ON outbox(owner, ready, next_attempt)')
        self._initialized = True

    def _recover(self):
        with self._connect() as connection:
            rows = connection.execute('SELECT id,owner,payload,pid FROM outbox WHERE ready=0').fetchall()
            for event_id, owner, raw, pid in rows:
                if process_alive(pid):
                    continue
                payload = json.loads(raw)
                finished = utc_now()
                if datetime.fromisoformat(finished) < datetime.fromisoformat(payload['startedAt']):
                    finished = payload['startedAt']
                payload.update(status='interrupted', finishedAt=finished)
                payload['metrics']['durationMs'] = 0  # Actual end time is unknown, not a restart-time duration.
                kind = payload.get('kind')
                stage = 'edit' if kind in PDF_KINDS else 'convert' if kind in CAD_KINDS else 'search'
                payload['errors'] = [{'code': 'INTERRUPTED', 'stage': stage,
                                      'format': 'other' if stage == 'search' else 'pdf', 'exception': 'OtherError', 'count': 1}]
                connection.execute('UPDATE outbox SET ready=1,payload=? WHERE id=?', (json.dumps(payload), event_id))

    def begin(self, owner, kind='search', parent_id=None, config=None):
        event_id = str(uuid.uuid4())
        payload = {'eventId': event_id, 'schemaVersion': 1, 'kind': kind, 'startedAt': utc_now(),
                   'status': 'running', 'environment': self._environment, 'config': config or {},
                   'metrics': {}, 'formats': [], 'errors': []}
        if parent_id:
            payload['searchId'] = parent_id
        self._save(owner, payload, False)
        return payload

    def finish(self, owner, payload, status, duration_ms, stats=None, errors=None):
        finished = utc_now()
        if datetime.fromisoformat(finished) < datetime.fromisoformat(payload['startedAt']):
            finished = payload['startedAt']
        payload = {**payload, 'status': status, 'finishedAt': finished}
        # stats is produced by the engine, never a bridge/UI supplied result object.
        stats = stats or {}
        payload['metrics'] = {**known_metrics(stats.get('metrics')), 'durationMs': round(max(0, duration_ms), 3)}
        if stats.get('config'):
            # Engine-detected settings (e.g. which semantic runtime ran); closed vocabulary only.
            payload['config'] = {**payload.get('config', {}), **stats['config']}
        payload['formats'] = stats.get('formats', [])
        payload['errors'] = (errors if errors is not None else stats.get('errors', []))[:64]
        self._save(owner, payload, True)
        self._wake.set()
        return payload

    def _save(self, owner, payload, ready):
        value = (owner, json.dumps(payload, separators=(',', ':')), int(ready))
        with self._lock:
            self._memory[payload['eventId']] = value
            self._flush_memory()

    def _flush_memory(self):
        # Very short local transactions. Never hold an SQLite connection over HTTP.
        with self._lock:
            if not self._memory:
                return
            try:
                self._initialize()
                with self._connect() as connection:
                    for event_id, (owner, raw, ready) in self._memory.items():
                        connection.execute('INSERT INTO outbox(id,owner,payload,ready,pid) VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,ready=excluded.ready WHERE excluded.ready>=outbox.ready',
                                           (event_id, owner, raw, ready, os.getpid()))
                self._memory.clear()
                if self.last_error == 'LOCAL_STORAGE_UNAVAILABLE':
                    self.last_error = None
            except (sqlite3.Error, OSError):
                self.last_error = 'LOCAL_STORAGE_UNAVAILABLE'

    def _send(self, token, events):
        request = urllib.request.Request(self.endpoint, data=json.dumps({'events': events}).encode(),
                                         headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
        with urllib.request.urlopen(request, timeout=8) as response:
            return json.loads(response.read(65536)).get('accepted', [])

    # Searches, PDF editing and PDF to CAD go up in separate batches, so a server that does not know
    # one of the newer kinds yet (older backend, answers 400) can never hold back the other records.
    # A rejected family is retried like any failed upload (every 30 s, at most ten records a try)
    # and goes through once the updated backend is live.
    FAMILIES = (('search', 'preview', 'export'), tuple(sorted(PDF_KINDS)), tuple(sorted(CAD_KINDS)))

    def flush_once(self):
        self._flush_memory()
        token = self.token_provider()
        owner = token_owner(token)
        if not owner:
            return
        issues = [self._flush_family(token, owner, family) for family in self.FAMILIES]
        sent = [issue for issue in issues if issue != 'NOTHING_PENDING']
        if sent:
            self.last_error = next((issue for issue in sent if issue), None)

    def _flush_family(self, token, owner, family):
        """Sends up to ten records of one family. Returns None, an issue code, or NOTHING_PENDING."""
        rows = []
        marks = ','.join('?' * len(family))
        try:
            with self._connect() as connection:
                rows = connection.execute(f"SELECT id,payload,attempts FROM outbox WHERE owner=? AND ready=1 AND next_attempt<=? AND coalesce(json_extract(payload,'$.kind'),'search') IN ({marks}) ORDER BY rowid LIMIT 10",
                                          (owner, time.time(), *family)).fetchall()
            if not rows:
                return 'NOTHING_PENDING'
            accepted = self.sender(token, [json.loads(row[1]) for row in rows])
            accepted = set(accepted) & {row[0] for row in rows}
            with self._connect() as connection:
                for event_id, _, attempts in rows:
                    if event_id in accepted:
                        connection.execute('DELETE FROM outbox WHERE id=? AND owner=?', (event_id, owner))
                    else:
                        connection.execute('UPDATE outbox SET attempts=attempts+1,next_attempt=? WHERE id=?', (time.time()+min(300, 2**min(attempts+1, 8)), event_id))
            if len(accepted) == len(rows) == 10:
                self._wake.set()  # Drain a recovered backlog without adding a 2s delay per batch.
            return None if len(accepted) == len(rows) else 'UPLOAD_NOT_ACKNOWLEDGED'
        except Exception as exc:
            # Never expose an HTTP exception/body: it can contain credentials.
            issue = {400:'UPLOAD_REJECTED',401:'UPLOAD_AUTH_REQUIRED',403:'UPLOAD_AUTH_REQUIRED',
                     404:'BACKEND_NOT_DEPLOYED',413:'UPLOAD_REJECTED',429:'UPLOAD_RATE_LIMITED'}.get(getattr(exc,'code',None),'UPLOAD_UNAVAILABLE')
            try:
                with self._connect() as connection:
                    for event_id, _, _ in rows:
                        connection.execute('UPDATE outbox SET attempts=attempts+1,next_attempt=? WHERE id=? AND owner=?',
                                           (time.time()+30, event_id, owner))
            except sqlite3.Error:
                issue = 'LOCAL_STORAGE_UNAVAILABLE'
            return issue

    def status(self):
        owner = token_owner(self.token_provider())
        try:
            with self._connect() as connection:
                count = connection.execute('SELECT count(*) FROM outbox WHERE owner=?', (owner,)).fetchone()[0]
        except sqlite3.Error:
            count = 0
        return {'pending': count + sum(value[0] == owner for value in self._memory.values()), 'issue': self.last_error}

    def wake(self):
        self._wake.set()

    def close(self):
        self._stop.set()
        self._wake.set()
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    def _run(self):
        while not self._stop.is_set():
            self._wake.wait(2)
            self._wake.clear()
            if not self._stop.is_set():
                self.flush_once()
