import tempfile
import unittest
from pathlib import Path

from engine.search import extractors, worker
from engine.search.encoding import detect_bytes
from engine.search.matcher import search_in_text
from engine.search.normalize import normalize, normalize_with_map, original_span


class ArabicNormalisation(unittest.TestCase):
    def test_letters_diacritics_tatweel_and_digits(self):
        self.assertEqual(normalize('أحمد'), 'احمد')
        self.assertEqual(normalize('إسلام آمن ٱلله'), 'اسلام امن الله')
        self.assertEqual(normalize('مَدْرَسَةٌ'), 'مدرسه')
        self.assertEqual(normalize('مستشفى'), 'مستشفي')
        self.assertEqual(normalize('جمـــيل'), 'جميل')
        self.assertEqual(normalize('عام ٢٠٢٤ و ۱۴۰۳'), 'عام 2024 و 1403')
        self.assertEqual(normalize('plain English'), 'plain English')

    def test_presentation_forms_from_pdfs(self):
        # "سلام" written with Arabic presentation-form glyphs, as some PDFs store it.
        self.assertEqual(normalize('ﺳﻼﻡ'), 'سلام')

    def test_spans_map_back_to_original_text(self):
        text = 'قال مُحَمَّدٌ ذلك'
        norm, starts = normalize_with_map(text)
        start = norm.index('محمد')
        begin, end = original_span(text, starts, start, start + 4)
        self.assertEqual(text[begin:end], 'مُحَمَّدٌ')


class ArabicSearch(unittest.TestCase):
    def search(self, blocks, keywords, **options):
        return search_in_text(blocks, keywords, options)

    def test_standard_matches_across_spelling_variants(self):
        blocks = [('Line 1', 'ذهب أَحْمَدُ إلى المدرسة')]
        for query in ['احمد', 'أحمد', 'المدرسه', 'مدرسة']:
            with self.subTest(query=query):
                result = self.search(blocks, [query])
                self.assertEqual(len(result), 1)
        context = self.search(blocks, ['احمد'])[0]['context']
        self.assertIn('[HIGHLIGHT]أَحْمَدُ[/HIGHLIGHT]', context, 'the original spelling is highlighted')

    def test_whole_word_match_all_and_exclude_with_arabic(self):
        blocks = [('Line 1', 'تقرير المستشفى السنوي')]
        self.assertEqual(len(self.search(blocks, ['مستشفي'], whole_word=True)), 0)
        self.assertEqual(len(self.search(blocks, ['المستشفي'], whole_word=True)), 1)
        self.assertEqual(len(self.search(blocks, ['تقرير', 'السنوى'], match_all=True)), 2)
        self.assertEqual(self.search(blocks, ['تقرير'], exclude_keywords=['السنوى']), [])

    def test_fuzzy_arabic_and_digits(self):
        blocks = [('Page 1', 'مشروع الاستثمار العقاري لعام ٢٠٢٤')]
        fuzzy = self.search(blocks, ['الاستتمار'], search_type='fuzzy')
        self.assertEqual(len(fuzzy), 1)
        self.assertIn('[FUZZY_HIGHLIGHT]', fuzzy[0]['context'])
        self.assertEqual(len(self.search(blocks, ['2024'])), 1)

    def test_english_behaviour_is_unchanged(self):
        blocks = [('Line 1', 'Searching documents quickly')]
        self.assertEqual(self.search(blocks, ['document'])[0]['context'], 'Searching [HIGHLIGHT]document[/HIGHLIGHT]s quickly')
        self.assertEqual(len(self.search(blocks, ['document'], whole_word=True)), 0)
        self.assertIn('[FUZZY_HIGHLIGHT]', self.search(blocks, ['documants'], search_type='fuzzy')[0]['context'])


class Encodings(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        worker.initialize_worker(None)

    def tearDown(self):
        extractors.FILE_CACHE.clear()
        extractors._cache_bytes = 0
        self.temp.cleanup()

    def write(self, name, text, encoding):
        path = self.root / name
        path.write_bytes(text.encode(encoding))
        return path

    def search(self, path, keywords, **options):
        return worker.process_file_worker((str(path), [{'keyword': kw} for kw in keywords], options))

    def test_detects_common_windows_encodings(self):
        self.assertEqual(detect_bytes('hello'.encode('utf-16')), 'utf-16')
        self.assertEqual(detect_bytes('﻿hello'.encode('utf-8')), 'utf-8-sig')
        self.assertEqual(detect_bytes('hello world'.encode('utf-16-le')), 'utf-16-le')
        self.assertEqual(detect_bytes('مرحبا'.encode('utf-8')), 'utf-8')

    def test_text_files_in_each_encoding_are_searchable(self):
        cases = [
            ('utf16.txt', 'Quarterly report\nالتقرير الربعي\n', 'utf-16', ['Quarterly', 'الربعي']),
            ('utf16le.txt', 'Invoice number 42\n', 'utf-16-le', ['Invoice']),
            ('bom.txt', '﻿Invoice total\n', 'utf-8', ['Invoice']),
            ('arabic-1256.txt', 'هذا تقرير مالي عن الشركة والأرباح السنوية للموظفين في المكتب الرئيسي\n' * 20, 'cp1256', ['تقرير', 'الارباح']),
            ('latin.txt', 'Café résumé naïve façade über Größe déjà vu\n' * 20, 'cp1252', ['résumé']),
        ]
        for name, text, encoding, keywords in cases:
            path = self.write(name, text, encoding)
            for keyword in keywords:
                with self.subTest(file=name, keyword=keyword):
                    result = self.search(path, [keyword])
                    self.assertNotIn('error', result)
                    self.assertGreater(result['total_matches'], 0)

    def test_csv_in_utf16_and_cp1256_and_ragged_rows(self):
        utf16 = self.write('people.csv', 'name,city\nAhmed,Cairo\n', 'utf-16')
        self.assertGreater(self.search(utf16, ['Cairo'])['total_matches'], 0)
        arabic = self.write('arabic.csv', 'الاسم,المدينة\nمحمد,القاهرة\n' * 10, 'cp1256')
        self.assertGreater(self.search(arabic, ['القاهره'])['total_matches'], 0)
        ragged = self.write('ragged.csv', 'a,b\n1,2,3,4\nfinal,row\n', 'utf-8')
        result = self.search(ragged, ['final'])
        self.assertNotIn('error', result)
        self.assertGreater(result['total_matches'], 0)


if __name__ == '__main__':
    unittest.main()
