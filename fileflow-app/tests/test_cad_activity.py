"""PDF to CAD activity: a conversion reaches the admin outbox as closed names and numbers only
(in its own upload family), and the user's encrypted local history with the details."""
import json
from contextlib import closing
import os
import re
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from engine import pdf_cad
from engine.admin_logs import AdminLogOutbox
from engine.api import AppAPI
from engine.cad_activity import MAX_FILES, MAX_OUTPUTS, cad_config, cad_diagnostics, cad_error_code, cad_history
from engine.local_history import HistoryManager, LocalHistory
from engine.log_contract import (CAD_COLOURS, CAD_OPTIONS, CAD_SCALES, CODES, EXCEPTIONS, FORMATS, KINDS, METRIC_KEYS,
                                 STAGES)
from pdf_helpers import make_pdf
from test_local_history import A, B, FakeProtector, token

FIXTURE = Path(__file__).resolve().parents[2] / 'fileflow-backend' / 'tests' / 'fixtures' / 'python-pdf-cad-events.json'
BACKEND = Path(__file__).resolve().parents[2] / 'fileflow-backend' / 'src' / 'validations' / 'adminLog.validation.js'
SECRET = 'SECRET'


def page(number, scan=False, texts=4, unsure=0, folder='C:/Drawings SECRET/out', stem='Plan SECRET'):
    return {'page': number, 'dxf': f'{folder}/{stem} - {number}.dxf', 'seconds': 1.5, 'scan': scan, 'texts': texts,
            'polylines': 6, 'circles': 1, 'arcs': 2, 'hatches': 1, 'pictures': 0, 'unsure': unsure, 'comments': 0,
            'drawing_scale': '1:100 SECRET', 'title_data': 'Project SECRET'}


def snapshot(**extra):
    """The shape engine/pdf_cad.py gives for a finished run: names, paths and messages full of SECRET."""
    files = [
        {'index': 0, 'path': 'C:/Drawings SECRET/Plan SECRET.pdf', 'name': 'Plan SECRET.pdf', 'kind': 'pdf', 'status': 'done',
         'pages': 3, 'pagesDone': 3, 'pagesFailed': 0, 'scanned': 1,
         'outputs': [f'C:/Drawings SECRET/out/Plan SECRET - {n}.dxf' for n in (1, 2, 3)],
         'folder': 'C:/Drawings SECRET/out', 'renamed': True, 'error': '', 'failures': [], 'seconds': 4.5,
         'details': [page(1, scan=True, texts=10, unsure=3), page(2), page(3)]},
        {'index': 1, 'path': 'C:/Drawings SECRET/Site photo SECRET.jpg', 'name': 'Site photo SECRET.jpg', 'kind': 'picture',
         'status': 'partial', 'pages': 2, 'pagesDone': 1, 'pagesFailed': 1, 'scanned': 2,
         'outputs': ['C:/Drawings SECRET/out/Site photo SECRET.dxf'], 'folder': 'C:/Drawings SECRET/out', 'renamed': False,
         'error': '', 'failures': [{'page': 2, 'error': 'The page could not be converted (ValueError).'}], 'seconds': 9.0,
         'details': [page(1, scan=True, texts=2, unsure=1)]},
        {'index': 2, 'path': 'C:/Drawings SECRET/Locked SECRET.pdf', 'name': 'Locked SECRET.pdf', 'kind': 'pdf', 'status': 'failed',
         'pages': 0, 'pagesDone': 0, 'pagesFailed': 0, 'scanned': 0, 'outputs': [], 'folder': '', 'renamed': False,
         'error': 'The PDF is password-protected. Remove the password and try again.', 'failures': [], 'seconds': 0, 'details': []},
    ]
    snap = {'job': 'abc', 'state': 'done', 'phase': 'finishing', 'total': 3, 'pagesTotal': 5, 'pagesDone': 4, 'pagesFailed': 1,
            'dxfs': 4, 'elapsed': 12.3, 'workers': 6, 'error': '',
            'counts': {'done': 1, 'partial': 1, 'failed': 1, 'stopped': 0, 'waiting': 0},
            'output': {'mode': 'folder', 'folder': 'C:/Drawings SECRET/out', 'keepFolders': False},
            'options': {'colours': 'black', 'scale': 'factor', 'scaleFactor': 50.0, 'readScans': True, 'plottedLettering': True,
                        'notesAsParagraphs': False, 'dimensionObjects': True, 'symbolBlocks': False, 'smallFiles': False, 'readPen': False},
            'files': files}
    snap.update(extra)
    return snap


class DiagnosticsTests(unittest.TestCase):
    def test_config_holds_only_fixed_names(self):
        config = cad_config(snapshot())
        self.assertEqual(config, {'outputMode': 'folder', 'colours': 'black', 'cadScale': 'factor',
                                  'cadOptions': ['dimensionObjects', 'plottedLettering', 'readScans'], 'keepFolders': False})
        self.assertNotIn(SECRET, json.dumps(config))
        # Unknown or missing values fall back to the defaults instead of passing through.
        odd = cad_config({'options': {'colours': 'SECRET', 'scale': {'x': 1}, 'readPen': 'yes', 'symbolBlocks': True},
                          'output': {'mode': 'SECRET', 'folder': 'C:/SECRET'}})
        self.assertEqual(odd, {'outputMode': 'beside', 'colours': 'smart', 'cadScale': 'paper', 'cadOptions': ['symbolBlocks']})
        self.assertEqual(cad_config(None)['outputMode'], 'beside')

    def test_metrics_count_files_pages_and_drawings(self):
        status, stats, errors = cad_diagnostics(snapshot(), 12345.6)
        self.assertEqual(status, 'partial_failure')
        m = stats['metrics']
        self.assertEqual((m['filesDiscovered'], m['filesProcessed'], m['filesFailed'], m['filesPartial'], m['filesPending']), (3, 3, 1, 1, 0))
        self.assertEqual((m['filesWritten'], m['imageFiles']), (2, 1))
        self.assertEqual((m['pagesIn'], m['pagesOut'], m['pagesFailed'], m['pagesScanned']), (5, 4, 1, 2))
        self.assertEqual((m['textsOut'], m['unsureWords'], m['workerCount']), (20, 4, 6))
        self.assertEqual(m['shapesOut'], 4 * 10)
        self.assertEqual(m['processingMs'], 6000)
        self.assertLessEqual(set(m), METRIC_KEYS)
        self.assertEqual({f['format'] for f in stats['formats']}, {'pdf', 'other'})
        self.assertLessEqual({f['format'] for f in stats['formats']}, FORMATS)

    def test_nothing_private_leaves(self):
        status, stats, errors = cad_diagnostics(snapshot(error='The conversion stopped: SECRET'), 10)
        raw = json.dumps([status, stats, errors])
        for word in (SECRET, 'Drawings', 'Plan', '.dxf', '.pdf', 'password', '1:100', 'Project', 'C:/'):
            self.assertNotIn(word, raw)
        for value in json.loads(json.dumps(stats['metrics'])).values():
            self.assertIsInstance(value, (int, float))

    def test_failures_become_grouped_codes(self):
        _, _, errors = cad_diagnostics(snapshot(), 10)
        by_code = {e['code']: e for e in errors}
        self.assertEqual(set(by_code), {'CONVERT_FAILURE', 'DOCUMENT_ENCRYPTED'})
        self.assertEqual(by_code['CONVERT_FAILURE']['exception'], 'ValueError')   # the type named in the message
        self.assertEqual(by_code['CONVERT_FAILURE']['format'], 'other')           # a picture, not a PDF
        self.assertEqual(by_code['DOCUMENT_ENCRYPTED']['format'], 'pdf')
        for error in errors:
            self.assertIn(error['code'], CODES)
            self.assertIn(error['stage'], STAGES)
            self.assertIn(error['exception'], EXCEPTIONS)
            self.assertGreaterEqual(error['count'], 1)

    def test_every_message_friendly_error_gives_has_a_code(self):
        class PDFSyntaxError(Exception):
            pass

        class BrokenProcessPool(Exception):
            pass

        class Strange(Exception):
            pass
        cases = [(FileNotFoundError('C:/SECRET.pdf'), 'FILE_MISSING'), (PermissionError('SECRET'), 'PERMISSION_DENIED'),
                 (Exception('password required for SECRET'), 'DOCUMENT_ENCRYPTED'), (MemoryError(), 'MEMORY_EXHAUSTED'),
                 (BrokenProcessPool(), 'WORKER_CRASH'), (PDFSyntaxError('bad'), 'DOCUMENT_CORRUPT'),
                 (OSError('[Errno 28] No space left on device'), 'SAVE_FAILURE'), (Strange('SECRET'), 'CONVERT_FAILURE'),
                 (ValueError('SECRET'), 'CONVERT_FAILURE'),
                 (pdf_cad.CadError('The file is over 500 MB, which is more than FileFlow converts.'), 'FILE_TOO_LARGE'),
                 (pdf_cad.CadError('The file has no pages.'), 'DOCUMENT_CORRUPT'),
                 (pdf_cad.CadError('The page gave no drawing.'), 'CONVERT_FAILURE')]
        for exc, expected in cases:
            message = pdf_cad.friendly_error(exc)
            code, stage, exception = cad_error_code(message)
            self.assertEqual(code, expected, message)
            self.assertIn(stage, STAGES)
            self.assertIn(exception, EXCEPTIONS)
        self.assertEqual(cad_error_code(pdf_cad.friendly_error(ValueError('x')))[2], 'ValueError')
        self.assertEqual(cad_error_code(pdf_cad.friendly_error(Strange('x')))[2], 'OtherError')
        self.assertEqual(cad_error_code(pdf_cad.friendly_error(BrokenProcessPool()))[1], 'worker')
        for message in ('', None, 'SECRET', 'The conversion stopped: SECRET'):
            self.assertIn(cad_error_code(message)[0], CODES)

    def test_statuses(self):
        clean = snapshot(counts={'done': 3}, pagesFailed=0,
                         files=[{**f, 'status': 'done', 'failures': [], 'error': ''} for f in snapshot()['files']])
        self.assertEqual(cad_diagnostics(clean, 1)[0], 'success')
        self.assertEqual(cad_diagnostics(snapshot(state='cancelled'), 1)[0], 'cancelled')
        failed = snapshot(state='failed', error='The conversion stopped: A helper process stopped unexpectedly. Try the file again.')
        status, _, errors = cad_diagnostics(failed, 1)
        self.assertEqual(status, 'failed')
        self.assertIn('WORKER_CRASH', {e['code'] for e in errors})
        all_failed = snapshot(counts={'failed': 3}, files=[{**f, 'status': 'failed'} for f in snapshot()['files']])
        self.assertEqual(cad_diagnostics(all_failed, 1)[0], 'failed')
        self.assertEqual(cad_diagnostics({}, 1)[0], 'success')
        self.assertEqual(cad_diagnostics(None, 1)[1]['metrics']['filesDiscovered'], 0)

    def test_outbox_keeps_the_whole_record_inside_the_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            outbox = AdminLogOutbox(lambda: None, directory=directory, start_worker=False)
            event = outbox.begin(A, 'pdf_cad', config=cad_config(snapshot()))
            status, stats, errors = cad_diagnostics(snapshot(), 2500)
            event = outbox.finish(A, event, status, 2500, stats, errors)
            outbox.close()
        self.assertIn(event['kind'], KINDS)
        self.assertLessEqual(set(event['metrics']), METRIC_KEYS)
        self.assertEqual(event['metrics']['durationMs'], 2500)
        self.assertNotIn(SECRET, json.dumps(event))

    @unittest.skipUnless(BACKEND.is_file(), 'backend source is not next to the app')
    def test_settings_match_backend_validation(self):
        source = BACKEND.read_text(encoding='utf-8')
        for name, values in (('cadColours', CAD_COLOURS), ('cadScales', CAD_SCALES), ('cadOptions', CAD_OPTIONS)):
            found = set(re.search(r"export const %s = '([^']+)'" % name, source).group(1).split())
            self.assertEqual(found, set(values), name)
        areas = re.search(r'export const areas = \{([^}]+)\}', source).group(1)
        self.assertIn("cad: ['pdf_cad']", areas)


class HistoryEntryTests(unittest.TestCase):
    def test_entry_keeps_the_details_for_this_pc(self):
        data = cad_history(snapshot(), 12345.6)
        self.assertEqual(data['status'], 'partial_failure')
        self.assertEqual(data['fileCount'], 3)
        self.assertEqual(data['durationMs'], 12346)
        self.assertEqual(data['totals'], {'files': 3, 'done': 1, 'partial': 1, 'failed': 1, 'stopped': 0, 'pictures': 1, 'pages': 5,
                                          'dxfs': 4, 'pagesFailed': 1, 'scanned': 2, 'texts': 20, 'unsure': 4})
        self.assertEqual(data['output'], {'mode': 'folder', 'folder': 'C:/Drawings SECRET/out', 'keepFolders': False})
        self.assertEqual(data['options']['scale'], 'factor')
        self.assertEqual(data['options']['scaleFactor'], 50.0)
        self.assertTrue(data['options']['dimensionObjects'])
        first, photo, locked = data['files']
        self.assertEqual(first['path'], 'C:/Drawings SECRET/Plan SECRET.pdf')
        self.assertEqual(first['outputCount'], 3)
        self.assertTrue(first['renamed'])
        self.assertEqual((first['scanned'], first['texts'], first['unsure']), (1, 18, 3))
        self.assertEqual(photo['kind'], 'picture')
        self.assertEqual(photo['failures'], [{'page': 2, 'error': 'The page could not be converted (ValueError).'}])
        self.assertEqual(locked['status'], 'failed')
        self.assertIn('password', locked['error'])
        self.assertNotIn('details', first)            # per-page drawing details stay out of the history
        self.assertNotIn('title_data', json.dumps(data))
        json.dumps(data)                               # stored as JSON

    def test_beside_the_originals_names_the_folder_only_when_there_is_one(self):
        one = cad_history(snapshot(output={'mode': 'beside', 'folder': '', 'keepFolders': True}), 1)
        self.assertEqual(one['output']['folder'], 'C:/Drawings SECRET/out')
        files = snapshot()['files']
        files[1] = {**files[1], 'folder': 'D:/Elsewhere'}
        two = cad_history(snapshot(output={'mode': 'beside'}, files=files), 1)
        self.assertEqual(two['output'], {'mode': 'beside', 'folder': '', 'keepFolders': True})

    def test_long_runs_are_capped_and_problem_files_kept(self):
        base = snapshot()['files'][0]
        files = [{**base, 'index': n, 'path': f'C:/D/{n}.pdf', 'outputs': [f'C:/D/{n} - {p}.dxf' for p in range(1, 61)]} for n in range(120)]
        files[110] = {**files[110], 'status': 'failed', 'error': 'The file could not be found. It may have been moved or deleted.', 'outputs': []}
        data = cad_history(snapshot(files=files, total=120), 1)
        self.assertEqual(len(data['files']), MAX_FILES)
        self.assertEqual(data['fileCount'], 120)
        self.assertIn('C:/D/110.pdf', [f['path'] for f in data['files']])
        indexes = [int(Path(f['path']).stem) for f in data['files']]
        self.assertEqual(indexes, sorted(indexes))   # still in the order they were converted
        self.assertEqual(len(data['files'][0]['outputs']), MAX_OUTPUTS)
        self.assertEqual(data['files'][0]['outputCount'], 60)

    def test_odd_snapshots_never_raise(self):
        for odd in (None, {}, {'files': [None, 'x', {'status': 'weird', 'details': [None, {'texts': 'many'}]}]},
                    {'total': 'x', 'workers': -3, 'options': None, 'output': 'x'}):
            cad_history(odd, 'x')
            cad_diagnostics(odd, 0)
            cad_config(odd)


class LocalHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.store = LocalHistory.open(A, self.base / 'history', FakeProtector())

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_cad_entries_are_stored_listed_and_checked_on_this_pc(self):
        out = self.base / 'out'
        out.mkdir()
        source = self.base / 'Plan.pdf'
        source.write_bytes(b'%PDF-1.4')
        kept = out / 'Plan - 2.dxf'
        kept.write_text('0\nEOF\n')
        files = [{'index': n, 'path': str(source), 'kind': 'pdf', 'status': 'done', 'pages': 2, 'pagesDone': 2, 'folder': str(out),
                  'outputs': [str(out / 'Plan - 1.dxf'), str(kept)], 'details': []} for n in range(7)]
        data = cad_history(snapshot(files=files, total=7, output={'mode': 'folder', 'folder': str(out)}), 10)
        edit_id = self.store.record_edit('cad', data)
        self.assertIsNotNone(edit_id)
        listed, = self.store.edits(check_paths=True)
        self.assertEqual(listed['kind'], 'cad')
        self.assertEqual(len(listed['files']), 5)
        self.assertEqual(listed['moreFiles'], 2)
        self.assertTrue(listed['outputExists'])
        detail = self.store.edit(edit_id)
        self.assertEqual(len(detail['files']), 7)
        first = detail['files'][0]
        self.assertTrue(first['exists'])
        self.assertTrue(first['outputExists'])
        self.assertEqual(first['openOutput'], str(kept))    # the first DXF still on this PC
        kept.unlink()
        self.assertFalse(self.store.edit(edit_id)['files'][0]['outputExists'])
        self.assertEqual(len(self.store.edit_activity()), 1)
        self.assertIsNone(self.store.record_edit('other', data))


class BridgeTests(unittest.TestCase):
    """A real conversion through the bridge: history entry plus one closed pdf_cad record."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.api = AppAPI()
        self.api._history = HistoryManager(self.base / 'history', FakeProtector)
        self.api._diagnostics_token = token(A)
        self.api._logs = AdminLogOutbox(lambda: self.api._diagnostics_token, self.base / 'diag', start_worker=False)
        self.folder = self.base / 'SECRET drawings'
        self.folder.mkdir()

    def tearDown(self):
        self.api._logs.close()
        self.api._history.close()
        pdf_cad.shutdown()
        self.temp.cleanup()

    def outbox(self):
        with closing(sqlite3.connect(self.base / 'diag' / 'outbox.sqlite3')) as connection:
            return [(json.loads(payload), ready) for payload, ready in connection.execute('SELECT payload, ready FROM outbox ORDER BY rowid')]

    def wait_for_edit(self):
        for _ in range(1200):
            edits = self.api.get_history_edits().get('edits') or []
            if edits:
                return edits[0]
            time.sleep(0.1)
        self.fail('the conversion never reached the history')

    def test_conversion_goes_to_history_and_closed_log(self):
        drawing = make_pdf(self.folder / 'Pump SECRET.pdf', [{'text': [(72, 72, 'PUMP SECRET-101')]}, {'text': [(72, 72, 'VALVE SECRET-7')]}]) \
            or self.folder / 'Pump SECRET.pdf'
        missing = self.folder / 'Gone SECRET.pdf'
        out = self.base / 'DXF SECRET'
        listed = self.api.pdf_cad_list([str(self.folder)])
        files = listed['files'] + [{'path': str(missing), 'name': missing.name, 'kind': 'pdf'}]
        started = self.api.pdf_cad_start(files, {'output': {'mode': 'folder', 'folder': str(out)}, 'colours': 'black'})
        self.assertIn('job', started, started)

        item = self.wait_for_edit()
        self.assertEqual(item['kind'], 'cad')
        self.assertEqual(item['fileCount'], 2)
        self.assertEqual(item['status'], 'partial_failure')
        self.assertEqual(item['totals']['dxfs'], 2)
        self.assertEqual(item['totals']['failed'], 1)
        self.assertTrue(item['outputExists'])
        self.assertEqual(item['output']['folder'], str(out.resolve()))
        detail = self.api.get_history_edit(item['id'])['edit']
        converted = next(f for f in detail['files'] if f['status'] == 'done')
        self.assertEqual(Path(converted['path']).name, Path(drawing).name)
        self.assertEqual(converted['outputCount'], 2)
        self.assertTrue(converted['outputExists'])
        self.assertTrue(Path(converted['openOutput']).is_file())
        gone = next(f for f in detail['files'] if f['status'] == 'failed')
        self.assertIn('could not be found', gone['error'])
        self.assertEqual(self.api.get_history_searches()['searches'], [])   # kept apart from searches

        for _ in range(100):
            rows = self.outbox()
            if rows and rows[-1][1]:
                break
            time.sleep(0.1)
        (event, ready), = rows
        self.assertEqual((event['kind'], event['status'], ready), ('pdf_cad', 'partial_failure', 1))
        self.assertEqual(event['config']['colours'], 'black')
        self.assertEqual(event['config']['outputMode'], 'folder')
        self.assertEqual(event['metrics']['pagesOut'], 2)
        self.assertEqual(event['metrics']['filesFailed'], 1)
        self.assertEqual(event['errors'][0]['code'], 'FILE_MISSING')
        raw = json.dumps(event)
        self.assertNotIn(SECRET, raw)
        self.assertNotIn(str(self.base), raw)
        self.assertNotIn('PUMP', raw)

        # The fixture the backend tests read is the real payload of this run
        # (rewritten only when asked: FILEFLOW_WRITE_FIXTURES=1).
        if os.environ.get('FILEFLOW_WRITE_FIXTURES') and FIXTURE.parent.is_dir():
            FIXTURE.write_text(json.dumps({'events': [event]}, indent=2), encoding='utf-8')

    def test_another_account_never_sees_conversions(self):
        make_pdf(self.folder / 'a.pdf', [{'text': [(72, 72, 'x')]}])
        listed = self.api.pdf_cad_list([str(self.folder)])
        self.api.pdf_cad_start(listed['files'], {})
        self.wait_for_edit()
        self.api._diagnostics_token = token(B)
        self.assertEqual(self.api.get_history_edits()['edits'], [])


class OutboxFamilyTests(unittest.TestCase):
    def test_rejected_conversions_never_hold_back_searches_or_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            sent, tries = [], []

            def sender(_token, events):
                tries.append([e['kind'] for e in events])
                if any(e['kind'] == 'pdf_cad' for e in events):
                    error = RuntimeError('backend without PDF to CAD')
                    error.code = 400
                    raise error
                sent.extend(events)
                return [e['eventId'] for e in events]
            outbox = AdminLogOutbox(lambda: token(A), directory=directory, start_worker=False, sender=sender)
            for _ in range(12):
                cad = outbox.begin(A, 'pdf_cad', config={'colours': 'smart'})
                outbox.finish(A, cad, 'success', 5, {'metrics': {'pagesOut': 1}})
            edit = outbox.begin(A, 'pdf_edit', config={'editTypes': ['addText']})
            outbox.finish(A, edit, 'success', 5)
            search = outbox.begin(A, config={'mode': 'standard', 'scope': 'content'})
            outbox.finish(A, search, 'success', 5)
            outbox.flush_once()
            self.assertEqual(sorted(e['kind'] for e in sent), ['pdf_edit', 'search'])
            # Never mixed: each upload holds one family, and a rejected one sends at most ten records.
            self.assertTrue(all(len(set(kinds)) == 1 for kinds in tries))
            self.assertEqual(max(len(kinds) for kinds in tries if kinds[0] == 'pdf_cad'), 10)
            self.assertEqual(outbox.status()['pending'], 12)
            self.assertEqual(outbox.status()['issue'], 'UPLOAD_REJECTED')
            # The rejected records wait (retried later), then go through once the backend knows them.
            with closing(sqlite3.connect(Path(directory) / 'outbox.sqlite3')) as connection, connection:
                connection.execute('UPDATE outbox SET next_attempt=0')
            outbox.sender = lambda _token, events: (sent.extend(events), [e['eventId'] for e in events])[1]
            outbox.flush_once()
            outbox.flush_once()
            self.assertEqual(outbox.status()['pending'], 0)
            self.assertIsNone(outbox.status()['issue'])
            outbox.close()

    def test_interrupted_conversion_is_recovered_with_the_convert_stage(self):
        with tempfile.TemporaryDirectory() as directory:
            outbox = AdminLogOutbox(lambda: token(A), directory=directory, start_worker=False)
            outbox.begin(A, 'pdf_cad', config={'colours': 'smart'})
            outbox.close()
            with closing(sqlite3.connect(Path(directory) / 'outbox.sqlite3')) as connection, connection:
                connection.execute('UPDATE outbox SET pid=2147483647')
            recovered = AdminLogOutbox(lambda: token(A), directory=directory, start_worker=False)
            with closing(sqlite3.connect(Path(directory) / 'outbox.sqlite3')) as connection:
                payload, ready = connection.execute('SELECT payload, ready FROM outbox').fetchone()
            recovered.close()
        payload = json.loads(payload)
        self.assertEqual((payload['status'], ready), ('interrupted', 1))
        self.assertEqual(payload['errors'][0], {'code': 'INTERRUPTED', 'stage': 'convert', 'format': 'pdf',
                                                'exception': 'OtherError', 'count': 1})


if __name__ == '__main__':
    unittest.main()
