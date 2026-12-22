"""Account-scoped semantic cache lifecycle. Never touches source documents.

Format v2: one row per file with float16 vectors as a BLOB, plus one row per
passage for its text and location. Ranking reads only the vector BLOBs; text
is fetched for the few accepted passages.
"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

MAX_BYTES=1024*1024*1024
TRIM_TARGET=0.9      # Evict down to 90% so the next files do not each trigger eviction.
RETENTION_SECONDS=30*86400
PATTERN='e5-small-*-v2.sqlite3'
OBSOLETE='e5-small-*-v1.sqlite3'   # JSON payload format; superseded by v2 and removed on maintain.
DIMENSIONS=384

def directory(owner):
    return Path(os.environ.get('LOCALAPPDATA',str(Path.home()))) / 'FileFlow' / 'Semantic' / hashlib.sha256(str(owner).encode()).hexdigest()[:24]

def database_name(model_id):
    return f'e5-small-{model_id}-v2.sqlite3'

def connect(path):
    connection=sqlite3.connect(path,timeout=2)
    initialise(connection)
    return connection

def initialise(connection, now=None):
    now=time.time() if now is None else now
    # Must precede table creation to take effect on a new database.
    connection.execute('PRAGMA auto_vacuum=INCREMENTAL')
    connection.execute('PRAGMA secure_delete=ON')
    connection.execute('PRAGMA foreign_keys=ON')
    connection.execute('CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, stamp TEXT NOT NULL, last_used REAL NOT NULL, bytes INTEGER NOT NULL, count INTEGER NOT NULL, vectors BLOB NOT NULL, short BLOB NOT NULL)')
    connection.execute('CREATE TABLE IF NOT EXISTS passages(path TEXT NOT NULL REFERENCES files(path) ON DELETE CASCADE, idx INTEGER NOT NULL, location TEXT, text TEXT NOT NULL, PRIMARY KEY(path, idx)) WITHOUT ROWID')
    connection.execute('CREATE INDEX IF NOT EXISTS files_last_used ON files(last_used)')
    connection.commit()

def lookup(connection,path):
    """Return (stamp, count, vectors_blob, short_blob) or None."""
    return connection.execute('SELECT stamp,count,vectors,short FROM files WHERE path=?',(path,)).fetchone()

def stamp(connection,path):
    """The stored stamp for a file, without reading its vectors."""
    row=connection.execute('SELECT stamp FROM files WHERE path=?',(path,)).fetchone()
    return row[0] if row else None

def touch(connection,paths,now=None):
    """Record access for many cache hits in a single transaction."""
    if not paths:return
    now=time.time() if now is None else now
    connection.executemany('UPDATE files SET last_used=? WHERE path=?',[(now,path) for path in paths])
    connection.commit()

def passages(connection,path,indexes):
    marks=','.join('?'*len(indexes))
    rows=connection.execute(f'SELECT idx,location,text FROM passages WHERE path=? AND idx IN ({marks})',(path,*indexes)).fetchall()
    return {idx:(json.loads(location),text) for idx,location,text in rows}

def put(connection,path,stamp,locations,texts,vectors,short,limit=MAX_BYTES,now=None):
    """Store one prepared file. `vectors` is float16 bytes, `short` uint8 bytes."""
    now=time.time() if now is None else now
    encoded=[json.dumps(location,ensure_ascii=True) for location in locations]
    size=len(vectors)+len(short)+sum(len(text.encode('utf-8'))+len(loc) for text,loc in zip(texts,encoded))
    with connection:
        connection.execute('DELETE FROM files WHERE path=?',(path,))
        if size>limit:return
        connection.execute('INSERT INTO files(path,stamp,last_used,bytes,count,vectors,short) VALUES(?,?,?,?,?,?,?)',(path,stamp,now,size,len(texts),vectors,short))
        connection.executemany('INSERT INTO passages(path,idx,location,text) VALUES(?,?,?,?)',[(path,i,loc,text) for i,(loc,text) in enumerate(zip(encoded,texts))])
    if total(connection)>limit:
        trim(connection,limit,now)

def total(connection):
    return connection.execute('SELECT COALESCE(SUM(bytes),0) FROM files').fetchone()[0]

def trim(connection,limit=MAX_BYTES,now=None):
    now=time.time() if now is None else now
    with connection:
        deleted=connection.execute('DELETE FROM files WHERE last_used < ?',(now-RETENTION_SECONDS,)).rowcount
        used=total(connection)
        if used>limit:
            target=int(limit*TRIM_TARGET)
            for path,size in connection.execute('SELECT path,bytes FROM files ORDER BY last_used,path').fetchall():
                connection.execute('DELETE FROM files WHERE path=?',(path,));deleted+=1;used-=size
                if used<=target:break
    # Return freed pages to the OS without rewriting the whole database.
    if deleted:connection.execute('PRAGMA incremental_vacuum')
    return used

def maintain(owner):
    root=directory(owner)
    if not root.exists():return
    for path in root.glob(OBSOLETE):
        if path.resolve().parent==root.resolve():path.unlink()
    databases=sorted(root.glob(PATTERN),key=lambda path:path.stat().st_mtime,reverse=True)
    # One shared quota across old and current model caches for this account.
    remaining=MAX_BYTES
    for path in databases:
        with closing(connect(path)) as connection:
            used=trim(connection,remaining)
            remaining=max(0,remaining-used)

def _databases(root):
    return [*root.glob(PATTERN),*root.glob(OBSOLETE)] if root.exists() else []

def info(owner):
    root=directory(owner)
    maintain(owner)
    return {'bytes':sum(path.stat().st_size for path in _databases(root)),'limitBytes':MAX_BYTES,'retentionDays':30}

def clear(owner):
    root=directory(owner).resolve()
    for path in _databases(root):
        if path.resolve().parent!=root:raise ValueError('Invalid cache path')
        path.unlink()
    return {'success':True,**info(owner)}
