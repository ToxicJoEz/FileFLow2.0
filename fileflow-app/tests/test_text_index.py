import concurrent.futures
import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import docx
from engine import text_index
from engine.search import extractors, worker
import engine.search as engine


class IndexTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.docs = self.root / 'docs'
        self.docs.mkdir()
        self.env = patch.dict(os.environ, {'FILEFLOW_INDEX_DIR': str(self.root / 'index'), 'LOCALAPPDATA': str(self.root / 'appdata')})
        self.env.start()
        worker._index.clear()
        worker.initialize_worker(None)
        self.original_executor, self.original_workers = engine._global_executor, engine._max_workers
        engine._max_workers = 2
        engine._global_executor = engine._new_executor()

    def tearDown(self):
        engine._global_executor.shutdown(wait=True, cancel_futures=True)
        engine._global_executor, engine._max_workers = self.original_executor, self.original_workers
        for connection in worker._index.values():
            if connection is not None:
                connection.close()
        worker._index.clear()
        extractors.FILE_CACHE.clear()
        extractors._cache_bytes = 0
        self.env.stop()
        self.temp.cleanup()

    def write(self, name, text):
        path = self.docs / name
        path.write_text(text, encoding='utf-8')
        return path

    def rows(self):
        with closing(sqlite3.connect(text_index.database_path())) as connection:
            return {row[0]: row[1:] for row in connection.execute('SELECT path,status,uses FROM files')}

    def search(self, keywords, **options):
        return engine.search_keywords_in_files([str(self.docs)], keywords, options=options)


class TextIndexTests(IndexTestCase):
    def test_first_search_builds_the_index_and_later_searches_use_it(self):
        self.write('a.txt', 'alpha report\nsecond line')
        self.write('b.txt', 'beta notes')
        first = self.search(['alpha'])
        self.assertEqual(len(first['files']), 1)
        self.assertEqual(first['diagnostics']['metrics']['cacheMisses'], 2)
        self.assertEqual(len(self.rows()), 2, 'files without matches are indexed too')

        second = self.search(['beta'])
        self.assertEqual(second['diagnostics']['metrics']['cacheHits'], 2)
        self.assertEqual(second['diagnostics']['metrics']['cacheMisses'], 0)
        self.assertEqual([Path(f['file']).name for f in second['files']], ['b.txt'])

    def test_all_three_modes_read_the_index(self):
        path = self.write('c.txt', 'quarterly financial summary')
        self.search(['summary'])
        fuzzy = self.search(['sumary'], search_type='fuzzy')
        self.assertEqual(fuzzy['diagnostics']['metrics']['cacheHits'], 1)
        self.assertEqual(len(fuzzy['files']), 1)
        # Semantic search and previews take their blocks from text_index.get_blocks.
        with patch.object(extractors, 'extract_text_from_file', side_effect=AssertionError('should come from the index')):
            self.assertEqual(text_index.get_blocks(path), [('Line 1', 'quarterly financial summary')])

    def test_changed_files_are_re_extracted(self):
        path = self.write('d.txt', 'old words')
        self.search(['old'])
        time.sleep(0.01)
        path.write_text('new words entirely', encoding='utf-8')
        os.utime(path, ns=(time.time_ns(), time.time_ns()))
        result = self.search(['new'])
        self.assertEqual(result['diagnostics']['metrics']['cacheMisses'], 1)
        self.assertEqual(len(result['files']), 1)
        self.assertEqual(text_index.get_blocks(path), [('Line 1', 'new words entirely')])

    def test_broken_files_are_remembered_as_failed_until_they_change(self):
        broken = self.docs / 'broken.docx'
        broken.write_bytes(b'not a zip file')
        first = self.search(['alpha'])
        self.assertIn('error', first['files'][0])
        self.assertEqual(self.rows()[str(broken)][0], 'failed')
        second = self.search(['alpha'])
        self.assertIn('error', second['files'][0])
        self.assertEqual(second['diagnostics']['metrics']['cacheHits'], 1, 'not parsed again')
        document = docx.Document()
        document.add_paragraph('alpha fixed')
        document.save(broken)
        third = self.search(['alpha'])
        self.assertEqual(third['files'][0]['total_matches'], 1)

    def test_name_search_does_not_need_the_index(self):
        self.write('invoice.txt', 'nothing')
        result = self.search(['invoice'], search_scope='name')
        self.assertEqual(len(result['files']), 1)
        self.assertFalse(text_index.database_path().exists() and self.rows())

    def test_semantic_blocks_come_from_and_fill_the_index(self):
        path = self.write('e.txt', 'one\ntwo')
        self.assertEqual(text_index.get_blocks(path), [('Line 1', 'one'), ('Line 2', 'two')])
        self.assertEqual(self.rows()[str(path)][0], 'ok')
        result = self.search(['two'])
        self.assertEqual(result['diagnostics']['metrics']['cacheHits'], 1)


class SizeLimitTests(IndexTestCase):
    def test_limit_evicts_least_recently_used_files_first(self):
        limit = 16 * 1024 * 1024
        with closing(text_index.connect()) as connection:
            info = os.stat(self.write('x.txt', 'x'))
            entries = []
            for index in range(10):
                blocks = [(f'Line {n}', os.urandom(400_000).hex()) for n in range(10)]  # ~8 MB raw, incompressible
                entries.append(text_index.entry(self.docs / f'f{index}.txt', info, blocks))
            for index, row in enumerate(entries):
                text_index.put_many(connection, [row], limit=10 ** 12, now=1000 + index)
            text_index.touch(connection, [self.docs / 'f0.txt'], now=5000)  # f0 was used recently
            removed = text_index.trim(connection, limit)
            kept = {Path(p).name for (p,) in connection.execute('SELECT path FROM files')}
            self.assertGreater(removed, 0)
            self.assertLessEqual(text_index.total(connection), limit * text_index.TRIM_TARGET)
            self.assertIn('f0.txt', kept, 'recently used files survive')
            self.assertNotIn('f1.txt', kept, 'the least recently used file goes first')

    def test_writes_over_the_limit_trim_automatically_and_free_disk(self):
        info = os.stat(self.write('y.txt', 'y'))
        limit = 64 * 1024 * 1024
        with closing(text_index.connect()) as connection:
            for index in range(14):
                blocks = [(f'Line {n}', os.urandom(300_000).hex()) for n in range(10)]  # ~6 MB stored each
                text_index.put_many(connection, [text_index.entry(self.docs / f'g{index}.txt', info, blocks)], limit=limit, now=index)
                self.assertLessEqual(text_index.total(connection), limit)
            connection.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        disk = text_index.database_path().stat().st_size
        self.assertLess(disk, limit * 1.2, 'freed pages are returned to the disk')

    def test_file_larger_than_the_limit_is_searched_but_not_stored(self):
        info = os.stat(self.write('z.txt', 'z'))
        with closing(text_index.connect()) as connection:
            row = text_index.entry(self.docs / 'huge.txt', info, [('Line 1', os.urandom(1_000_000).hex())])
            text_index.put_many(connection, [row], limit=1_000_000)
            self.assertEqual(text_index.total(connection), 0)

    def test_limit_setting_is_saved_validated_and_applied(self):
        self.assertEqual(text_index.get_limit(), text_index.DEFAULT_LIMIT)
        text_index.set_limit(256 * 1024 * 1024)
        self.assertEqual(text_index.get_limit(), 256 * 1024 * 1024)
        with self.assertRaises(ValueError):
            text_index.set_limit(1024)
        self.assertEqual(text_index.info()['limitBytes'], 256 * 1024 * 1024)

    def test_clear_removes_everything(self):
        self.write('k.txt', 'keep')
        self.search(['keep'])
        self.assertEqual(text_index.info()['files'], 1)
        self.assertEqual(text_index.clear()['files'], 0)


if __name__ == '__main__':
    unittest.main()
