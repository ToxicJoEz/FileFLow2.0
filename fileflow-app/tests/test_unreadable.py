import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine.search as engine
from engine.search import extractors, worker
from engine.search.utils import validate_file_selection
import crash_helper


class UnreadableFolders(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / 'open').mkdir()
        (self.root / 'locked').mkdir()
        (self.root / 'open' / 'a.txt').write_text('alpha here', encoding='utf-8')
        (self.root / 'locked' / 'b.txt').write_text('alpha hidden', encoding='utf-8')
        self.original_executor, self.original_workers = engine._global_executor, engine._max_workers
        engine._max_workers = 2
        engine._global_executor = engine._new_executor()
        real_scandir = os.scandir

        def scandir(path='.'):
            if os.path.basename(os.fspath(path)) == 'locked':
                raise PermissionError(13, 'Access is denied', os.fspath(path))
            return real_scandir(path)
        self.patch = patch('os.scandir', side_effect=scandir)

    def tearDown(self):
        engine._global_executor.shutdown(wait=True, cancel_futures=True)
        engine._global_executor, engine._max_workers = self.original_executor, self.original_workers
        extractors.FILE_CACHE.clear()
        self.temp.cleanup()

    def test_locked_folder_is_reported_and_the_rest_is_searched(self):
        problems = []
        with self.patch:
            files = validate_file_selection([self.root], None, {}, problems)
        self.assertEqual([p.name for p in files], ['a.txt'])
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0]['file'].endswith('locked'))
        self.assertIn('access denied', problems[0]['error'])

    def test_search_continues_and_marks_the_folder(self):
        with self.patch:
            result = engine.search_keywords_in_files([str(self.root)], ['alpha'])
        names = {Path(f['file']).name: f for f in result['files']}
        self.assertEqual(names['a.txt']['total_matches'], 1)
        self.assertIn('error', names['locked'])
        self.assertEqual(result['diagnostics']['errors'][0]['code'], 'PERMISSION_DENIED')
        self.assertEqual(result['diagnostics']['errors'][0]['stage'], 'discovery')

    def test_missing_selected_folder_does_not_stop_other_paths(self):
        result = engine.search_keywords_in_files([str(self.root / 'gone'), str(self.root / 'open')], ['alpha'])
        names = {Path(f['file']).name: f for f in result['files']}
        self.assertEqual(names['a.txt']['total_matches'], 1)
        self.assertIn('error', names['gone'])

class BadFiles(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.original_executor, self.original_workers = engine._global_executor, engine._max_workers
        engine._max_workers = 2
        engine._global_executor = engine._new_executor()

    def tearDown(self):
        engine._global_executor.shutdown(wait=True, cancel_futures=True)
        engine._global_executor, engine._max_workers = self.original_executor, self.original_workers
        extractors.FILE_CACHE.clear()
        self.temp.cleanup()

    def test_corrupt_files_are_marked_and_the_search_goes_on(self):
        (self.root / 'broken.pdf').write_bytes(b'%PDF-1.4 garbage')
        (self.root / 'broken.xlsx').write_bytes(b'not a workbook')
        (self.root / 'good.txt').write_text('alpha', encoding='utf-8')
        result = engine.search_keywords_in_files([str(self.root)], ['alpha'])
        names = {Path(f['file']).name: f for f in result['files']}
        self.assertEqual(names['good.txt']['total_matches'], 1)
        self.assertIn('error', names['broken.pdf'])
        self.assertIn('error', names['broken.xlsx'])

    def test_a_file_that_crashes_its_worker_is_isolated(self):
        for index in range(6):
            (self.root / f'ok{index}.txt').write_text('alpha', encoding='utf-8')
        (self.root / 'crash.txt').write_text('alpha', encoding='utf-8')
        with patch.object(engine, 'process_file_worker', crash_helper.crashing_worker):
            result = engine.search_keywords_in_files([str(self.root)], ['alpha'])
        names = {Path(f['file']).name: f for f in result['files']}
        self.assertEqual(sum(1 for name, f in names.items() if name.startswith('ok') and f['total_matches'] == 1), 6,
                         'every other file is still searched')
        self.assertIn('error', names['crash.txt'])
        self.assertEqual(result['diagnostics']['errors'][0]['code'], 'WORKER_CRASH')
        # The pool works again for the next search.
        again = engine.search_keywords_in_files([str(self.root / 'ok0.txt')], ['alpha'])
        self.assertEqual(again['files'][0]['total_matches'], 1)


if __name__ == '__main__':
    unittest.main()
