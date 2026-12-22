"""Persistent local text index shared by standard, fuzzy and semantic search.

Each searched file is extracted once. Its text blocks are stored compressed
(zlib) in one SQLite row, keyed by path and checked against the file's size and
modification time, so later searches skip opening PDFs, Word and Excel files.
Files that cannot be parsed are remembered as failed until they change.

Size: the stored data is capped (default 1 GiB, changeable in Settings). When
a write takes it over the cap, the least recently used files are removed until
it is back under 90% of the cap, and the freed pages are returned to the disk.

The index holds extracted document text, so it never leaves this PC. It lives
in %LOCALAPPDATA%/FileFlow/Index (FILEFLOW_INDEX_DIR overrides it).
"""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import threading
import time
import zlib

FORMAT_VERSION = 2           # Bump when extraction output changes; old rows are re-extracted.
DEFAULT_LIMIT = 1024 ** 3    # 1 GiB of stored data
MIN_LIMIT = 64 * 1024 ** 2
MAX_LIMIT = 50 * 1024 ** 3
TRIM_TARGET = 0.9
ROW_OVERHEAD = 128           # Rough per-row bytes beyond the blob, so many tiny files still count.
DB_NAME = 'text-index-v1.sqlite3'

_write_lock = threading.RLock()


def directory():
    configured = os.environ.get('FILEFLOW_INDEX_DIR')
    if configured:
        return Path(configured)
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'FileFlow' / 'Index'


def database_path(folder=None):
    return Path(folder or directory()) / DB_NAME


def _settings_path():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'FileFlow' / 'index_settings.json'


def get_limit():
    try:
        value = int(json.loads(_settings_path().read_text(encoding='utf-8')).get('limitBytes', DEFAULT_LIMIT))
    except (OSError, ValueError, TypeError, AttributeError):
        return DEFAULT_LIMIT
    return min(MAX_LIMIT, max(MIN_LIMIT, value))


def set_limit(limit_bytes):
    limit = int(limit_bytes)
    if not MIN_LIMIT <= limit <= MAX_LIMIT:
        raise ValueError('Choose a size between 64 MB and 50 GB.')
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps({'limitBytes': limit}), encoding='utf-8')
    os.replace(temporary, path)
    with _write_lock, closing(connect()) as connection:
        trim(connection, limit)
    return limit


def connect(folder=None):
    path = database_path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=5)
    # auto_vacuum must be set before the first table exists to take effect.
    connection.execute('PRAGMA auto_vacuum=INCREMENTAL')
    connection.execute('PRAGMA journal_mode=WAL')  # Search workers read while the app writes.
    connection.execute('PRAGMA synchronous=NORMAL')
    connection.execute('''CREATE TABLE IF NOT EXISTS files(
        path TEXT PRIMARY KEY, mtime_ns INTEGER NOT NULL, size INTEGER NOT NULL,
        version INTEGER NOT NULL, status TEXT NOT NULL, error TEXT, issue TEXT,
        blocks BLOB, bytes INTEGER NOT NULL, indexed_at REAL NOT NULL,
        last_used REAL NOT NULL, uses INTEGER NOT NULL DEFAULT 0)''')
    connection.execute('CREATE INDEX IF NOT EXISTS files_lru ON files(last_used, uses)')
    connection.commit()
    return connection


def encode_blocks(blocks):
    return zlib.compress(json.dumps([[loc, text] for loc, text in blocks], ensure_ascii=False).encode('utf-8'), 6)


def decode_blocks(blob):
    return [(loc, text) for loc, text in json.loads(zlib.decompress(blob).decode('utf-8'))]


def lookup(connection, path, info):
    """('ok', blocks) | ('failed', message, issue) for a fresh entry, else None."""
    row = connection.execute('SELECT mtime_ns,size,version,status,error,issue,blocks FROM files WHERE path=?',
                             (str(path),)).fetchone()
    if not row or row[0] != info.st_mtime_ns or row[1] != info.st_size or row[2] != FORMAT_VERSION:
        return None
    if row[3] == 'failed':
        return ('failed', row[4] or 'This file could not be read.', json.loads(row[5]) if row[5] else None)
    return ('ok', decode_blocks(row[6]))


def entry(path, info, blocks=None, error=None, issue=None):
    """A row to store: extracted blocks, or a remembered parse failure."""
    blob = encode_blocks(blocks) if error is None else None
    return (str(path), info.st_mtime_ns, info.st_size, 'ok' if error is None else 'failed',
            None if error is None else str(error)[:500], json.dumps(issue) if issue else None, blob)


def put_many(connection, entries, limit=None, now=None):
    """Store rows from `entry`. Rows larger than the cap are skipped."""
    if not entries:
        return
    limit = get_limit() if limit is None else limit
    now = time.time() if now is None else now
    rows = []
    for path, mtime_ns, size, status, error, issue, blob in entries:
        stored = len(blob or b'') + len(path.encode('utf-8')) + len((error or '').encode('utf-8')) + ROW_OVERHEAD
        if stored > limit * TRIM_TARGET:
            continue
        rows.append((path, mtime_ns, size, FORMAT_VERSION, status, error, issue, blob, stored, now, now))
    with _write_lock:
        with connection:
            connection.executemany('''INSERT INTO files(path,mtime_ns,size,version,status,error,issue,blocks,bytes,indexed_at,last_used,uses)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,1)
                ON CONFLICT(path) DO UPDATE SET mtime_ns=excluded.mtime_ns,size=excluded.size,version=excluded.version,
                status=excluded.status,error=excluded.error,issue=excluded.issue,blocks=excluded.blocks,bytes=excluded.bytes,
                indexed_at=excluded.indexed_at,last_used=excluded.last_used,uses=files.uses+1''', rows)
        if total(connection) > limit:
            trim(connection, limit)


def touch(connection, paths, now=None):
    """Record use of index hits so eviction removes the least used files first."""
    if not paths:
        return
    now = time.time() if now is None else now
    with _write_lock, connection:
        connection.executemany('UPDATE files SET last_used=?, uses=uses+1 WHERE path=?', [(now, str(p)) for p in paths])


def total(connection):
    return connection.execute('SELECT COALESCE(SUM(bytes),0) FROM files').fetchone()[0]


def trim(connection, limit=None):
    """Evict least recently (then least often) used files down to 90% of the cap."""
    limit = get_limit() if limit is None else limit
    used = total(connection)
    if used <= limit:
        return 0
    target = limit * TRIM_TARGET
    removed = 0
    with _write_lock:
        with connection:
            for path, size in connection.execute('SELECT path,bytes FROM files ORDER BY last_used ASC, uses ASC').fetchall():
                if used <= target:
                    break
                connection.execute('DELETE FROM files WHERE path=?', (path,))
                used -= size
                removed += 1
        connection.execute('PRAGMA incremental_vacuum')
        connection.commit()
    return removed


def info(folder=None):
    path = database_path(folder)
    with closing(connect(folder)) as connection:
        files, used = connection.execute('SELECT COUNT(*), COALESCE(SUM(bytes),0) FROM files').fetchone()
    disk = sum(p.stat().st_size for p in path.parent.glob(DB_NAME + '*') if p.is_file())
    return {'files': files, 'bytes': used, 'diskBytes': disk, 'limitBytes': get_limit()}


def clear(folder=None):
    with _write_lock, closing(connect(folder)) as connection:
        with connection:
            connection.execute('DELETE FROM files')
        connection.execute('PRAGMA incremental_vacuum')
        connection.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        connection.commit()
    return info(folder)


def get_blocks(path):
    """Text blocks for one file from the index, extracting and storing on a miss.

    Used by semantic search and previews (in the app process). Raises like the
    extractor when the file cannot be read.
    """
    from .search import extractors
    path = Path(path)
    info_ = path.stat()
    connection = None
    try:
        connection = connect()
        found = lookup(connection, path, info_)
    except (OSError, sqlite3.Error, ValueError, zlib.error):
        found = None
    try:
        if found and found[0] == 'ok':
            touch(connection, [path])
            return found[1]
        if found and found[0] == 'failed':
            raise ValueError(found[1])
        try:
            blocks = list(extractors.extract_text_from_file(path, None))
        except Exception as exc:
            if connection is not None and not is_transient(exc):
                try:
                    put_many(connection, [entry(path, info_, error=exc)])
                except (sqlite3.Error, OSError):
                    pass
            raise
        if connection is not None:
            try:
                put_many(connection, [entry(path, info_, blocks)])
            except (sqlite3.Error, OSError):
                pass
        return blocks
    finally:
        if connection is not None:
            connection.close()


def is_transient(exc):
    """Locked, missing or permission errors may clear up; do not remember them."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, (PermissionError, FileNotFoundError, MemoryError)) or (
                isinstance(exc, OSError) and not isinstance(exc, (UnicodeError,))):
            return True
        text = str(exc).lower()
        if 'permission denied' in text or 'being used by another process' in text or 'access is denied' in text:
            return True
        exc = exc.__cause__ or exc.__context__
    return False
