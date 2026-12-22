"""Run with python -m unittest discover -s tests -v (no GUI/network required)."""
import concurrent.futures
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

import docx
import xlsxwriter
from engine.api import AppAPI
from engine.preview import get_pdf_preview_url
from engine.search import extractors, worker
from engine.search.matcher import search_in_text
from engine.search.quick_check import quick_check_file
from pdf_helpers import make_pdf


class SearchRegressions(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        worker.initialize_worker(None)

    def tearDown(self):
        extractors.FILE_CACHE.clear()
        extractors._cache_bytes = 0
        worker.initialize_worker(None)
        self.temp.cleanup()

    def text_file(self, text, name='sample.txt'):
        path = self.root / name
        path.write_text(text, encoding='utf-8')
        return path

    def search(self, path, keywords, **options):
        return worker.process_file_worker((str(path), [{'keyword': kw} for kw in keywords], options))

    def test_unicode_case_and_special_ascii_folds(self):
        for text, keyword in [('CAFÉ', 'café'), ('İstanbul', 'istanbul'), ('Kelvin', 'kelvin'), ('ſearch', 'search')]:
            path = self.text_file(text)
            self.assertTrue(quick_check_file(path, [keyword]))
            self.assertGreater(self.search(path, [keyword])['total_matches'], 0)

    def test_docx_split_runs_and_entities(self):
        path = self.root / 'split.docx'
        document = docx.Document()
        paragraph = document.add_paragraph()
        paragraph.add_run('hel').bold = True
        paragraph.add_run('lo & goodbye')
        document.save(path)
        for keyword in ['hello', '&', 'hello & goodbye']:
            self.assertTrue(quick_check_file(path, [keyword]))
            self.assertGreater(self.search(path, [keyword])['total_matches'], 0)

    def test_whole_word_exclusions_do_not_reject_substrings(self):
        path = self.text_file('alpha scatter')
        self.assertGreater(self.search(path, ['alpha'], whole_word=True, exclude_keywords=['cat'])['total_matches'], 0)
        self.assertEqual(self.search(path, ['alpha'], exclude_keywords=['cat'])['total_matches'], 0)

    def test_long_keyword_crosses_prefilter_chunk(self):
        keyword = 'z' * 450
        path = self.text_file('a' * (1024 * 1024 - 300) + keyword)
        self.assertTrue(quick_check_file(path, [keyword], case_sensitive=True))

    def test_utf8_chunk_boundaries_and_invalid_bytes(self):
        path = self.root / 'boundary.txt'
        path.write_bytes(b'a' * (1024 * 1024 - 1) + 'İstanbul'.encode('utf-8'))
        self.assertTrue(quick_check_file(path, ['istanbul']))
        path.write_bytes(b'he' + b'\xff' * (1024 * 1024) + b'llo')
        self.assertTrue(quick_check_file(path, ['hello']))

    def test_duplicate_match_all_keywords(self):
        path = self.text_file('alpha')
        self.assertTrue(quick_check_file(path, ['alpha', 'alpha'], match_all=True))
        self.assertTrue(quick_check_file(path, ['Alpha', 'alpha'], match_all=True))

    def test_folder_named_like_a_document_is_not_searched(self):
        from engine.search.utils import validate_file_selection
        (self.root / 'folder.pdf').mkdir()
        path = self.text_file('alpha')
        self.assertEqual(validate_file_selection([self.root]), [path])

    def test_csv_headers_and_numeric_values(self):
        path = self.text_file('customer_id,total\nABC,1.00\n', 'table.csv')
        self.assertGreater(self.search(path, ['customer_id'])['total_matches'], 0)
        self.assertGreater(self.search(path, ['1.0'])['total_matches'], 0)

    def test_xlsx_rich_text_numbers_and_entities(self):
        path = self.root / 'book.xlsx'
        with xlsxwriter.Workbook(path) as workbook:
            sheet = workbook.add_worksheet()
            fmt = workbook.add_format({'bold': True})
            sheet.write_rich_string(0, 0, fmt, 'hel', 'lo & goodbye')
            sheet.write_number(1, 0, 1.5)
            sheet.write_boolean(2, 0, True)
        for keyword in ['hello', '&', '1.5', 'True']:
            self.assertGreater(self.search(path, [keyword])['total_matches'], 0, keyword)

    def test_prefilter_never_rejects_extracted_matches(self):
        document = docx.Document()
        document.add_paragraph('Alpha café & beta scatter İSTANBUL')
        path = self.root / 'matrix.docx'
        document.save(path)
        text = list(extractors.extract_text_from_file(path))
        for keyword in ['Alpha', 'alpha', 'café', '&', 'beta', 'scatter', 'istanbul', 'missing']:
            for case_sensitive in [False, True]:
                for whole_word in [False, True]:
                    for excludes in [[], ['cat'], ['beta']]:
                        options = dict(case_sensitive=case_sensitive, whole_word=whole_word, exclude_keywords=excludes)
                        expected = search_in_text(text, [keyword], options)
                        actual = self.search(path, [keyword], **options)
                        self.assertEqual(actual.get('matches'), expected, (keyword, options))

    def test_fuzzy_and_filename_search_still_work(self):
        path = self.text_file('document searching', 'invoice.txt')
        self.assertGreater(self.search(path, ['documant'], search_type='fuzzy')['total_matches'], 0)
        self.assertGreater(self.search(path, ['invoice'], search_scope='name')['total_matches'], 0)

    def test_unreadable_file_is_an_error(self):
        result = self.search(self.root / 'missing.txt', ['alpha'])
        self.assertIn('error', result)
        path = self.root / 'broken.docx'
        path.write_bytes(b'not a zip')
        self.assertIn('error', self.search(path, ['alpha']))

    def test_empty_text_file(self):
        self.assertEqual(self.search(self.text_file(''), ['alpha'])['total_matches'], 0)

    def test_cache_budget_and_invalidation(self):
        with patch.object(extractors, 'MAX_CACHE_ENTRIES', 2):
            for index in range(3):
                list(extractors.extract_text_from_file(self.text_file(f'alpha{index}', f'{index}.txt')))
            self.assertEqual(len(extractors.FILE_CACHE), 2)
        path = self.text_file('first')
        list(extractors.extract_text_from_file(path))
        path.write_text('second text', encoding='utf-8')
        self.assertEqual(list(extractors.extract_text_from_file(path))[0][1], 'second text')

    def test_excel_collisions_apostrophes_and_formula_text(self):
        path = self.root / 'export.xlsx'
        keywords = ['a/b', 'ab', 'AB', 'x'*40+'a', 'x'*40+'b', "'name'", 'history', '???']
        result = AppAPI().generate_excel(str(path), [{'name': '=1+1', 'path': 'sample', 'allMatches': [dict(keyword=kw, context='=1+1', location='Row 1') for kw in keywords]}])
        self.assertEqual(result.get('status'), 'success', result)
        from openpyxl import load_workbook
        workbook = load_workbook(path)
        try:
            self.assertEqual(len(workbook.sheetnames), len(keywords))
            self.assertEqual(len(set(n.casefold() for n in workbook.sheetnames)), len(keywords))
            self.assertEqual(workbook.worksheets[0]['A2'].data_type, 's')
        finally:
            workbook.close()

    def test_pdf_preview_only_grants_exact_file(self):
        path = self.root / 'sample.pdf'
        make_pdf(path, [{'text': [(72, 72, 'preview')]}])
        url = get_pdf_preview_url(path)['url']
        with urllib.request.urlopen(url) as response:
            self.assertTrue(response.read().startswith(b'%PDF'))
            self.assertIsNone(response.headers.get('Access-Control-Allow-Origin'))
        for suffix in ['/preview?path='+str(path), '/preview?token=wrong']:
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(url.split('/preview')[0]+suffix)
        with self.assertRaises(ValueError):
            get_pdf_preview_url(self.text_file('secret'))

    def test_cancelled_worker_skips_file(self):
        event = threading.Event()
        event.set()
        worker.initialize_worker(event)
        self.assertEqual(self.search(self.root/'missing.txt', ['alpha'])['total_matches'], 0)

    def test_api_rejects_overlapping_searches_without_resetting_cancel(self):
        api = AppAPI()
        api._search_lock.acquire()
        try:
            api.cancel_search()
            self.assertIn('error', api.run_search([], ['alpha']))
            self.assertTrue(api._cancel_search)
        finally:
            api._search_lock.release()

    def test_oauth_callback_rejects_wrong_state_and_accepts_valid_state(self):
        from engine.api import OAuthCallbackHandler, HTTPServer
        server = HTTPServer(('127.0.0.1', 0), OAuthCallbackHandler)
        server.oauth_state = 'test-state'
        server.access_token = None
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f'http://127.0.0.1:{server.server_port}/token'
        try:
            for payload in [{'state':'wrong','access_token':'test'}, {'state':'test-state'}, []]:
                request = urllib.request.Request(url, data=json.dumps(payload).encode())
                with self.assertRaises(urllib.error.HTTPError):
                    urllib.request.urlopen(request)
                self.assertIsNone(server.access_token)
            request = urllib.request.Request(url, data=json.dumps({'state':'test-state','access_token':'test-token'}).encode())
            with urllib.request.urlopen(request) as response:
                self.assertEqual(response.status, 200)
            self.assertEqual(server.access_token, 'test-token')
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

    def test_process_pool_cancel_then_search_again(self):
        import engine.search as engine
        original_executor = engine._global_executor
        original_workers = engine._max_workers
        engine._max_workers = 2
        engine._global_executor = concurrent.futures.ProcessPoolExecutor(
            max_workers=2, initializer=worker.initialize_worker, initargs=(engine._cancel_event,))
        try:
            paths = [str(self.text_file('alpha\n'*10000, f'bulk-{i}.txt')) for i in range(20)]
            calls = []
            result = engine.search_keywords_in_files(paths, ['alpha'], progress_callback=lambda *a, **k: calls.append(a), cancel_check=lambda: len(calls) >= 2)
            self.assertTrue(result['cancelled'])
            result = engine.search_keywords_in_files([paths[0]], ['alpha'])
            self.assertFalse(result['cancelled'])
            self.assertEqual(len(result['files']), 1)
            result = engine.search_keywords_in_files([paths[0]], ['alpha', ' alpha '], options={'match_all': True})
            self.assertEqual(len(result['files']), 1)
        finally:
            engine._global_executor.shutdown(wait=True, cancel_futures=True)
            engine._global_executor = original_executor
            engine._max_workers = original_workers


if __name__ == '__main__':
    unittest.main()
