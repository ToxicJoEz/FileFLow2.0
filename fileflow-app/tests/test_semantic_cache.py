from contextlib import closing
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from engine import semantic_cache as cache

def store(db,path,now,count=1,text='12345',limit=cache.MAX_BYTES):
    vectors=np.ones((count,2),dtype=np.float16).tobytes();short=bytes(count)
    cache.put(db,path,'s',[f'Line {i+1}' for i in range(count)],[text]*count,vectors,short,limit=limit,now=now)

class CacheLifecycleTests(unittest.TestCase):
    def test_round_trip_and_passage_lookup(self):
        with closing(sqlite3.connect(':memory:')) as db:
            cache.initialise(db,100)
            store(db,'doc',100,count=3,text='hello')
            stamp,count,vectors,short=cache.lookup(db,'doc')
            self.assertEqual((stamp,count),('s',3))
            self.assertEqual(np.frombuffer(vectors,dtype=np.float16).reshape(count,-1).shape,(3,2))
            self.assertEqual(cache.passages(db,'doc',[0,2]),{0:('Line 1','hello'),2:('Line 3','hello')})
            store(db,'doc',200,count=1)
            self.assertEqual(db.execute('SELECT count(*) FROM passages').fetchone()[0],1)

    def test_inactivity_uses_last_access_and_batched_touch(self):
        with closing(sqlite3.connect(':memory:')) as db:
            now=10_000_000
            cache.initialise(db,now)
            store(db,'a',now);store(db,'b',now)
            cache.touch(db,['a'],now=now+100)
            cache.trim(db,now=now+cache.RETENTION_SECONDS+1)
            self.assertEqual([r[0] for r in db.execute('SELECT path FROM files')],['a'])
            self.assertEqual(db.execute('SELECT count(*) FROM passages').fetchone()[0],1)

    def test_lru_evicts_below_target_and_skips_oversized(self):
        with closing(sqlite3.connect(':memory:')) as db:
            cache.initialise(db,100)
            store(db,'old',100);size=db.execute('SELECT bytes FROM files').fetchone()[0]
            limit=size*3
            store(db,'recent',200,limit=limit);store(db,'newer',300,limit=limit)
            self.assertEqual(db.execute('SELECT count(*) FROM files').fetchone()[0],3)
            store(db,'newest',400,limit=limit)
            # Over the limit: evicts oldest until at or below 90% of it, not just one entry.
            self.assertEqual([r[0] for r in db.execute('SELECT path FROM files ORDER BY path')],['newer','newest'])
            store(db,'oversized',500,text='x'*(limit+1),limit=limit)
            self.assertIsNone(cache.lookup(db,'oversized'))

    def test_trim_does_not_full_vacuum(self):
        with closing(sqlite3.connect(':memory:')) as db:
            cache.initialise(db,100)
            store(db,'a',100)
            statements=[]
            db.set_trace_callback(statements.append)
            cache.trim(db,now=100+cache.RETENTION_SECONDS+1)
            self.assertFalse(any(s.strip().upper()=='VACUUM' for s in statements))
            self.assertIn('PRAGMA incremental_vacuum',statements)

    def test_clear_is_account_scoped_removes_old_format_and_keeps_documents(self):
        with tempfile.TemporaryDirectory() as temp,patch.dict(os.environ,{'LOCALAPPDATA':temp}):
            document=Path(temp)/'original.txt';document.write_text('keep')
            for owner in ['a','b']:
                root=cache.directory(owner);root.mkdir(parents=True)
                with closing(cache.connect(root/cache.database_name('test'))) as db:
                    store(db,str(document),None)
            old=cache.directory('a')/'e5-small-test-v1.sqlite3';old.write_bytes(b'old')
            result=cache.clear('a')
            self.assertEqual(result['bytes'],0)
            self.assertFalse(old.exists())
            self.assertGreater(cache.info('b')['bytes'],0)
            self.assertEqual(document.read_text(),'keep')

    def test_maintain_removes_obsolete_v1_databases(self):
        with tempfile.TemporaryDirectory() as temp,patch.dict(os.environ,{'LOCALAPPDATA':temp}):
            root=cache.directory('a');root.mkdir(parents=True)
            old=root/'e5-small-x-v1.sqlite3';old.write_bytes(b'old')
            cache.maintain('a')
            self.assertFalse(old.exists())
