"""New formats (.doc, .rtf, .eml, .msg, .xls/.ods, files inside .zip), scanned-PDF
warnings and skipping junk folders such as .git and node_modules."""
import struct
import tempfile
import unittest
import zipfile
from email.message import EmailMessage
from pathlib import Path

from pdf_helpers import annotation_counts, make_pdf

import engine.search as engine
from engine.search import extractors, legacy_formats
from engine.search.utils import validate_file_selection

FIXTURES = Path(__file__).parent / 'fixtures'


def texts(path):
    return [text for _, text in extractors.extract_text_from_file(Path(path))]


class LegacyFormatTests(unittest.TestCase):
    def test_word_97_document_with_arabic_and_table(self):
        found = texts(FIXTURES / 'legacy.doc')
        self.assertIn('Quarterly invoice total for Cairo office', found)
        self.assertIn('فاتورة الكهرباء الشهرية', found)
        self.assertIn('Item | Gearbox', found)

    def test_word_97_document_plain(self):
        self.assertIn('Plain English café memo about the shipment', texts(FIXTURES / 'ascii.doc'))

    def test_word_97_eight_bit_piece_and_fields(self):
        text = 'Total \x13 HYPERLINK "x" \x14invoice\x15 due\rNext\x0cPage two'.encode('cp1252')
        word = bytearray(0x800)
        struct.pack_into('<HH', word, 0, 0xA5EC, 0)
        struct.pack_into('<H', word, 32, 14)
        struct.pack_into('<H', word, 62, 22)
        struct.pack_into('<H', word, 152, 0x5D)
        word[0x600:0x600 + len(text)] = text
        cps = struct.pack('<II', 0, len(text))
        pcd = struct.pack('<HIH', 0, (0x600 * 2) | 0x40000000, 0)
        clx = bytes([2]) + struct.pack('<I', len(cps) + len(pcd)) + cps + pcd
        struct.pack_into('<II', word, 154 + 33 * 8, 0, len(clx))
        self.assertEqual(legacy_formats._doc_text(bytes(word), clx), 'Total invoice due\rNext\x0cPage two')

    def test_encrypted_word_document_is_reported(self):
        word = bytearray(0x800)
        struct.pack_into('<HH', word, 0, 0xA5EC, 0)
        struct.pack_into('<H', word, 0x0A, 0x0100)
        with self.assertRaisesRegex(ValueError, 'password'):
            legacy_formats._doc_text(bytes(word), b'')

    def test_rtf_saved_as_doc_is_read(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'memo.doc'
            path.write_bytes(rb'{\rtf1\ansi Hello {\b invoice} world\par}')
            self.assertEqual(texts(path), ['Hello invoice world'])

    def test_rtf_with_arabic_font_charset_and_unicode(self):
        rtf = (rb'{\rtf1\ansi\ansicpg1252{\fonttbl{\f0\fswiss Arial;}{\f1\fnil\fcharset178 Arial;}}'
               rb'{\info{\title Hidden title}}\f0 Total due\par '
               rb'{\f1 \'e3\'cd\'e3\'cf}\par '
               rb'Caf\'e9 \u8364? price\tab 20\par}')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'note.rtf'
            path.write_bytes(rtf)
            self.assertEqual(texts(path), ['Total due', 'محمد', 'Café € price 20'])

    def test_generated_rtf(self):
        self.assertTrue(any('warranty clause' in t for t in texts(FIXTURES / 'legacy.rtf')))

    def test_old_excel_and_open_document_sheets(self):
        for name in ('legacy.xls', 'legacy.ods'):
            with self.subTest(name):
                found = texts(FIXTURES / name)
                self.assertIn('Marketing', found)
                self.assertIn('Department', found)

    def test_eml_headers_body_and_attachment_names(self):
        message = EmailMessage()
        message['Subject'] = 'Invoice for March'
        message['From'] = 'Accounts <accounts@example.com>'
        message['To'] = 'tarek@example.com'
        message.set_content('Hello,\n\nThe gearbox invoice is attached.\n')
        message.add_attachment(b'%PDF-1.4', maintype='application', subtype='pdf', filename='gearbox.pdf')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'mail.eml'
            path.write_bytes(bytes(message))
            blocks = list(extractors.extract_text_from_file(path))
        self.assertIn(('Subject', 'Invoice for March'), blocks)
        self.assertIn(('Body • Line 3', 'The gearbox invoice is attached.'), blocks)
        self.assertIn(('Attachment', 'gearbox.pdf'), blocks)

    def test_html_only_eml(self):
        message = EmailMessage()
        message['Subject'] = 'Report'
        message.set_content('<html><style>p{}</style><p>Shipment &amp; delivery</p></html>', subtype='html')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'mail.eml'
            path.write_bytes(bytes(message))
            self.assertIn('Shipment & delivery', texts(path))

    def test_outlook_message_properties(self):
        class FakeOle:
            streams = {
                '__substg1.0_0037001F': 'Contract renewal'.encode('utf-16-le'),
                '__substg1.0_0C1A001F': 'Mona'.encode('utf-16-le'),
                '__substg1.0_1000001E': b'Please review the warranty\r\nThanks',
                '__attach_version1.0_#00000000/__substg1.0_3707001F': 'terms.docx'.encode('utf-16-le'),
            }

            def exists(self, name):
                return name in self.streams

            def openstream(self, name):
                import io
                return io.BytesIO(self.streams[name])

        ole = FakeOle()
        self.assertEqual(legacy_formats._msg_property(ole, '', '0037'), 'Contract renewal')
        self.assertEqual(legacy_formats._msg_property(ole, '', '1000'), 'Please review the warranty\r\nThanks')
        self.assertEqual(legacy_formats._msg_property(ole, '__attach_version1.0_#00000000/', '3707'), 'terms.docx')
        self.assertEqual(legacy_formats._msg_property(ole, '', '0E04'), '')

    def test_damaged_msg_and_doc(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ('broken.msg', 'broken.doc'):
                path = Path(folder) / name
                path.write_bytes(b'not an ole file at all')
                with self.subTest(name), self.assertRaisesRegex(ValueError, 'corrupt'):
                    texts(path)


class ZipTests(unittest.TestCase):
    def test_files_inside_zip_are_searched_with_member_location(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / 'bundle.zip'
            with zipfile.ZipFile(archive, 'w') as z:
                z.writestr('notes/plan.txt', 'first line\nbudget approved\n')
                z.write(FIXTURES / 'legacy.doc', 'old/legacy.doc')
                z.writestr('image.png', b'\x89PNG')
                z.writestr('__MACOSX/notes/._plan.txt', 'junk')
                z.writestr('inner.zip', b'PK')
            blocks = list(extractors.extract_text_from_file(archive))
            self.assertIn(('notes/plan.txt • Line 2', 'budget approved'), blocks)
            self.assertIn(('old/legacy.doc • Page ~1', 'Item | Gearbox'), blocks)
            self.assertFalse(any('junk' in text for _, text in blocks))
            result = engine.search_keywords_in_files([folder], ['budget'])
        [match] = result['files']
        self.assertEqual(match['matches'][0]['location'], 'notes/plan.txt • Line 2')

    def test_zip_whose_only_files_fail_reports_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / 'bad.zip'
            with zipfile.ZipFile(archive, 'w') as z:
                z.writestr('broken.docx', b'not a docx')
            with self.assertRaisesRegex(ValueError, 'inside this zip'):
                texts(archive)

    def test_damaged_zip(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / 'bad.zip'
            archive.write_bytes(b'PK\x03\x04 broken')
            with self.assertRaisesRegex(ValueError, 'corrupt'):
                texts(archive)


class ScannedPdfTests(unittest.TestCase):
    def _image_pdf(self, path, with_text=False):
        make_pdf(path, [{'image': True, 'text': [(50, 400, 'Signed invoice')] if with_text else []}])

    def test_scan_without_text_layer_is_reported_with_reason(self):
        with tempfile.TemporaryDirectory() as folder:
            self._image_pdf(Path(folder) / 'scan.pdf')
            result = engine.search_keywords_in_files([folder], ['invoice'])
        [failure] = result['files']
        self.assertIn('no text layer', failure['error'])
        self.assertEqual(failure['reason'], 'scan')

    def test_pdf_with_text_and_images_is_searched_normally(self):
        with tempfile.TemporaryDirectory() as folder:
            self._image_pdf(Path(folder) / 'mixed.pdf', with_text=True)
            result = engine.search_keywords_in_files([folder], ['invoice'])
        [match] = result['files']
        self.assertNotIn('error', match)
        self.assertEqual(match['matches'][0]['location'], 1)

    def test_blank_pdf_is_not_called_a_scan(self):
        with tempfile.TemporaryDirectory() as folder:
            make_pdf(Path(folder) / 'blank.pdf', [{}])
            self.assertEqual(engine.search_keywords_in_files([folder], ['invoice'])['files'], [])


class JunkFolderTests(unittest.TestCase):
    def _tree(self, folder):
        root = Path(folder)
        for relative in ('report.txt', 'node_modules/pkg/readme.txt', '.git/notes.txt', 'src/__pycache__/x.txt',
                         'src/main.txt', '$RECYCLE.BIN/old.txt', '~$report.docx'):
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('invoice')
        return root

    def test_junk_folders_and_lock_files_are_skipped_by_default(self):
        with tempfile.TemporaryDirectory() as folder:
            root = self._tree(folder)
            metrics = {}
            found = validate_file_selection([root], metrics=metrics)
            self.assertEqual([p.relative_to(root).as_posix() for p in found], ['report.txt', 'src/main.txt'])
            self.assertEqual(metrics['foldersSkipped'], 4)

    def test_turning_the_setting_off_searches_everything(self):
        with tempfile.TemporaryDirectory() as folder:
            root = self._tree(folder)
            self.assertEqual(len(validate_file_selection([root], skip_junk=False)), 7)
            result = engine.search_keywords_in_files([root], ['invoice'], options={'skip_junk': False})
            self.assertEqual(sum(1 for f in result['files'] if f.get('matches')), 6)  # The lock file is not a docx.

    def test_a_junk_folder_picked_directly_is_still_searched(self):
        with tempfile.TemporaryDirectory() as folder:
            root = self._tree(folder)
            found = validate_file_selection([root / 'node_modules'])
            self.assertEqual([p.name for p in found], ['readme.txt'])


if __name__ == '__main__':
    unittest.main()


class PdfPreviewHighlightTests(unittest.TestCase):
    def test_preview_copy_has_highlights_and_original_is_untouched(self):
        import urllib.request
        from engine.preview import get_pdf_preview_url
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'report.pdf'
            make_pdf(path, [{'text': [(72, 72, 'Total invoice due this month')]},
                            {'text': [(72, 72, 'The invioce was sent with the shipping documents today')]}])
            before = path.read_bytes()
            response = get_pdf_preview_url(str(path), [
                {'text': 'invoice', 'kind': 'exact'}, {'text': 'invioce', 'kind': 'fuzzy'},
                {'text': 'shipping documents today', 'kind': 'semantic'}, 'ignored', {'text': ''}])
            self.assertTrue(response['highlighted'])
            data = urllib.request.urlopen(response['url']).read()
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(annotation_counts(data), [1, 2])
            plain = get_pdf_preview_url(str(path))
            self.assertFalse(plain['highlighted'])
            self.assertEqual(urllib.request.urlopen(plain['url']).read(), before)


class FileDropTests(unittest.TestCase):
    def test_dropped_paths_reach_the_page_and_duplicates_are_ignored(self):
        import json
        import sys
        import types
        sys.modules.setdefault('webview', types.SimpleNamespace(windows=[]))
        import main

        class Event(list):
            def __iadd__(self, handler):
                self.append(handler)
                return self

        class Handler:
            def __init__(self, callback, prevent_default=False):
                self.callback = callback

        class Window:
            def __init__(self):
                self.events = types.SimpleNamespace(loaded=Event())
                self.dom = types.SimpleNamespace(document=types.SimpleNamespace(events=types.SimpleNamespace(drop=Event())))
                self.sent = []

            def evaluate_js(self, code):
                self.sent.append(json.loads(code[code.index('(') + 1:-1]))

        window = Window()
        sys.modules['webview.dom'] = types.SimpleNamespace(DOMEventHandler=Handler)
        try:
            main.bind_file_drop(window)
            window.events.loaded[0]()
            drop = window.dom.document.events.drop[0].callback
            with tempfile.TemporaryDirectory() as folder:
                event = {'dataTransfer': {'files': [{'name': 'a', 'pywebviewFullPath': folder},
                                                    {'name': 'gone', 'pywebviewFullPath': folder + '/missing'}]}}
                drop(event)
                drop(event)
                drop({'dataTransfer': {'files': [{'name': 'x'}]}})
        finally:
            del sys.modules['webview.dom']
        self.assertEqual(window.sent[0], {'paths': [folder]})
        self.assertEqual(len(window.sent), 2)
        self.assertIn('error', window.sent[1])


class PdfLicenceTests(unittest.TestCase):
    def test_no_agpl_pymupdf_in_the_app(self):
        # PyMuPDF is AGPL, which a closed paid app cannot ship; pypdfium2 replaced it.
        app = Path(__file__).resolve().parents[1]
        files = list((app / 'engine').rglob('*.py')) + [app / 'requirements.txt']
        offenders = [str(f) for f in files
                     if any(word in f.read_text(encoding='utf-8', errors='ignore').lower()
                            for word in ('import pymupdf', 'import fitz', 'pymupdf=='))]
        self.assertEqual(offenders, [])

    def test_arabic_words_stored_left_to_right_are_put_back_in_reading_order(self):
        from engine.search import pdf_text

        class FakeTextPage:
            # "مرحبا" stored as drawn, left to right: PDFium hands it back reversed.
            text = 'ابحرم hello'

            def get_text_range(self):
                return self.text

            def count_chars(self):
                return len(self.text)

            def get_charbox(self, index, loose=False):
                return (10.0 * index, 0.0, 10.0 * index + 8, 10.0)

        self.assertEqual(pdf_text.page_text(FakeTextPage()), 'مرحبا hello')
