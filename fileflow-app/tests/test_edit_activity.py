"""PDF editing activity: the Editor's saves and Bulk Edit runs reach the admin outbox as closed
numbers only, and the user's encrypted local history with the details, kept apart from searches."""
import json
from contextlib import closing
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from engine.admin_logs import AdminLogOutbox
from engine.api import AppAPI
from engine.edit_activity import bulk_config, bulk_diagnostics, bulk_error_code, describe_single
from engine.local_history import HistoryManager
from engine.log_contract import CODES, EDIT_TYPES, METRIC_KEYS, RULE_TYPES, STEP_TYPES
from pdf_helpers import make_pdf
from test_local_history import A, B, FakeProtector, token
from test_pdf_bulk import make_report

FIXTURE = Path(__file__).resolve().parents[2] / 'fileflow-backend' / 'tests' / 'fixtures' / 'python-pdf-editing-events.json'


class SummaryTests(unittest.TestCase):
    def test_single_save_is_described_by_kind_of_change(self):
        edits = {
            'pages': [{'key': '1', 'rotate': 90}, {'key': 'blank-x'}, {'key': '0'}],
            'items': [{'page': '0', 'type': 'text', 'text': 'Typed SECRET'}, {'page': '0', 'type': 'whiteout'},
                      {'page': '0', 'type': 'rect'}, {'page': '1', 'type': 'highlight'}],
            'existing': {'0': [{'id': 'b1', 'spans': [{'text': 'New SECRET '}, {'text': 'words'}]},
                               {'id': 'b2', 'dx': 4, 'dy': 0}, {'id': 'i1', 'delete': True}]},
        }
        summary = describe_single(edits, 3)
        self.assertEqual(summary['counts'], {'addText': 1, 'whiteout': 1, 'addShape': 1, 'highlight': 1, 'editText': 1,
                                             'moveItem': 1, 'deleteItem': 1, 'rotatePages': 1, 'addPages': 1,
                                             'deletePages': 1, 'reorderPages': 1})
        self.assertEqual([t['text'] for t in summary['texts']], ['Typed SECRET', 'New SECRET words'])
        self.assertLessEqual(set(summary['counts']), EDIT_TYPES)

    def test_bulk_config_only_holds_closed_names(self):
        recipe = {'overlap': 'fit', 'rules': [
            {'find': {'text': 'SECRET', 'textMode': 'regex'}, 'act': {'replace': 'NEW', 'replaceOn': True}},
            {'find': {'text': 'x'}, 'act': {}, 'findOnly': True},
            {'find': {'text': 'y'}, 'act': {'size': {'mode': 'set', 'value': 16}}},
            {'find': {'text': 'off'}, 'act': {'delete': True}, 'off': True}],
            'actions': [{'kind': 'pageNumbers'}, {'kind': 'watermark', 'text': 'SECRET'}]}
        config = bulk_config(recipe, 'run', {'folder': 'C:/SECRET', 'skipUnchanged': True})
        self.assertEqual(config['ruleTypes'], ['find', 'format', 'replace'])
        self.assertEqual(config['stepTypes'], ['pageNumbers', 'watermark'])
        self.assertEqual(config['ruleCount'], 3)
        self.assertTrue(config['usedPattern'])
        self.assertNotIn('SECRET', json.dumps(config))
        self.assertLessEqual(set(config['ruleTypes']), RULE_TYPES)
        self.assertLessEqual(set(config['stepTypes']), STEP_TYPES)

    def test_bulk_errors_become_codes_never_messages(self):
        snapshot = {'state': 'done', 'total': 3, 'results': [
            {'path': 'C:/a.pdf', 'status': 'ok', 'changed': True, 'matches': 4, 'pages': 2, 'blocks': 3, 'ms': 10},
            {'path': 'C:/b.pdf', 'status': 'failed', 'error': 'it is locked with a password (SECRET.pdf)', 'ms': 5},
            {'path': 'C:/c.pdf', 'status': 'failed', 'error': 'file not found (moved or deleted?)', 'ms': 1}]}
        status, stats, errors = bulk_diagnostics(snapshot, 'run')
        self.assertEqual(status, 'partial_failure')
        self.assertEqual({e['code'] for e in errors}, {'DOCUMENT_ENCRYPTED', 'FILE_MISSING'})
        self.assertNotIn('SECRET', json.dumps([stats, errors]))
        self.assertLessEqual(set(stats['metrics']), METRIC_KEYS)
        for message in ('', 'weird', 'could not be processed (MemoryError: x)'):
            self.assertIn(bulk_error_code(message)[0], CODES)


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.api = AppAPI()
        self.api._history = HistoryManager(self.base / 'history', FakeProtector)
        self.api._diagnostics_token = token(A)
        self.api._logs = AdminLogOutbox(lambda: self.api._diagnostics_token, self.base / 'diag', start_worker=False)
        self.folder = self.base / 'SECRET folder'
        self.folder.mkdir()

    def tearDown(self):
        self.api._logs.close()
        self.api._history.close()
        self.temp.cleanup()

    def outbox(self):
        # closing(): on Windows an open connection keeps the temporary folder from being removed.
        with closing(sqlite3.connect(self.base / 'diag' / 'outbox.sqlite3')) as connection:
            return [(json.loads(payload), ready) for payload, ready in connection.execute('SELECT payload, ready FROM outbox ORDER BY rowid')]

    def wait_for_edit(self, count=1):
        for _ in range(100):
            edits = self.api.get_history_edits().get('edits') or []
            if len(edits) >= count:
                return edits
            time.sleep(0.1)
        self.fail('the bulk run never reached the history')

    def test_editor_save_goes_to_history_and_closed_log(self):
        source = self.folder / 'Contract_SECRET.pdf'
        make_pdf(source, [{'text': [(72, 72, 'Hello SECRET page 1')]}, {'text': [(72, 72, 'page 2')]}])
        opened = self.api.pdf_editor_open(str(source))
        edits = {'pages': [{'key': '1', 'rotate': 90}, {'key': '0'}],
                 'items': [{'page': '0', 'type': 'text', 'x': 72, 'y': 200, 'text': 'Typed SECRETWORD', 'size': 12},
                           {'page': '0', 'type': 'whiteout', 'x': 60, 'y': 300, 'w': 50, 'h': 20}]}
        result = self.api.pdf_editor_save(opened['session'], edits, str(self.folder / 'Contract_SECRET (edited).pdf'))
        self.assertEqual(result['status'], 'success')

        item = self.api.get_history_edits()['edits'][0]
        self.assertEqual(item['kind'], 'single')
        self.assertEqual(item['status'], 'saved')
        self.assertEqual(item['source'], str(source.resolve()))
        self.assertTrue(item['outputExists'])
        self.assertEqual(item['counts'], {'addText': 1, 'whiteout': 1, 'rotatePages': 1, 'reorderPages': 1})
        self.assertEqual(item['texts'][0]['text'], 'Typed SECRETWORD')
        self.assertEqual(self.api.get_history_searches()['searches'], [])   # kept apart from searches

        (event, ready), = self.outbox()
        self.assertEqual(ready, 1)
        self.assertEqual(event['kind'], 'pdf_edit')
        self.assertEqual(event['status'], 'success')
        self.assertEqual(event['config']['editTypes'], ['addText', 'reorderPages', 'rotatePages', 'whiteout'])
        self.assertEqual(event['metrics']['pagesIn'], 2)
        self.assertEqual(event['metrics']['itemsAdded'], 2)
        raw = json.dumps(event)
        self.assertNotIn('SECRET', raw)
        self.assertNotIn(str(self.base), raw)
        self.events = [event]

    def test_failed_save_is_logged_with_a_code(self):
        source = self.folder / 'a.pdf'
        make_pdf(source, [{'text': [(72, 72, 'x')]}])
        opened = self.api.pdf_editor_open(str(source))
        result = self.api.pdf_editor_save(opened['session'], {'pages': [{'key': '0'}], 'items': []}, str(self.base / 'missing' / 'x.pdf'))
        self.assertIn('error', result)
        (event, _), = self.outbox()
        self.assertEqual(event['status'], 'failed')
        self.assertIn(event['errors'][0]['code'], CODES)
        self.assertEqual(self.api.get_history_edits()['edits'][0]['status'], 'failed')

    def test_bulk_run_goes_to_history_and_closed_log(self):
        files = [make_report(self.folder / f'Report_SECRET_{n}.pdf', pages=2) for n in range(2)]
        listed = self.api.pdf_bulk_list([str(self.folder)])
        recipe = {'rules': [{'find': {'text': 'Costs'}, 'act': {'replace': 'Spending SECRETNEW', 'replaceOn': True}, 'label': 'Rename costs'}],
                  'actions': [{'kind': 'pageNumbers'}]}
        out = self.base / 'Edited SECRET'
        first = self.api.pdf_bulk_start('run', listed['files'], recipe, {'folder': str(out)})
        self.assertIn('job', first)
        item = self.wait_for_edit()[0]
        self.assertEqual(item['kind'], 'bulk')
        self.assertEqual(item['mode'], 'run')
        self.assertEqual(item['fileCount'], 2)
        self.assertEqual(item['rules'][0]['find'], 'Costs')
        self.assertEqual(item['rules'][0]['replace'], 'Spending SECRETNEW')
        self.assertEqual(item['steps'][0]['kind'], 'pageNumbers')
        self.assertTrue(item['outputExists'])
        detail = self.api.get_history_edit(item['id'])['edit']
        self.assertEqual({Path(f['path']).name for f in detail['files']}, {f.name for f in files})
        self.assertTrue(all(f['exists'] and f['outputExists'] for f in detail['files']))
        self.assertEqual(len(self.api.get_history_edit_activity()['runs']), 1)

        for _ in range(50):
            rows = self.outbox()
            if rows and rows[0][1]:
                break
            time.sleep(0.1)
        (event, ready), = rows
        self.assertEqual((event['kind'], event['status'], ready), ('pdf_bulk', 'success', 1))
        self.assertEqual(event['config']['bulkRun'], 'run')
        self.assertEqual(event['config']['ruleTypes'], ['replace'])
        self.assertEqual(event['config']['stepTypes'], ['pageNumbers'])
        self.assertEqual(event['metrics']['filesWritten'], 2)
        self.assertGreater(event['metrics']['matches'], 0)
        raw = json.dumps(event)
        self.assertNotIn('SECRET', raw)
        self.assertNotIn('Costs', raw)
        self.assertNotIn('Spending', raw)

        # The fixture the backend tests read is the real payload of a save and a run
        # (rewritten only when asked: FILEFLOW_WRITE_FIXTURES=1).
        if os.environ.get('FILEFLOW_WRITE_FIXTURES') and FIXTURE.parent.is_dir():
            source = self.folder / 'one.pdf'
            make_pdf(source, [{'text': [(72, 72, 'x')]}])
            opened = self.api.pdf_editor_open(str(source))
            self.api.pdf_editor_save(opened['session'], {'pages': [{'key': '0', 'rotate': 90}], 'items': [
                {'page': '0', 'type': 'highlight', 'rects': [[72, 75, 60, 24]]}]}, str(self.folder / 'one (edited).pdf'))
            events = [payload for payload, _ in self.outbox()][-2:]
            FIXTURE.write_text(json.dumps({'events': events}, indent=2), encoding='utf-8')

    def test_other_account_never_sees_edits(self):
        source = self.folder / 'a.pdf'
        make_pdf(source, [{'text': [(72, 72, 'x')]}])
        opened = self.api.pdf_editor_open(str(source))
        self.api.pdf_editor_save(opened['session'], {'pages': [{'key': '0', 'rotate': 90}], 'items': []}, str(self.folder / 'b.pdf'))
        self.assertEqual(len(self.api.get_history_edits()['edits']), 1)
        self.api._diagnostics_token = token(B)
        self.assertEqual(self.api.get_history_edits()['edits'], [])
        self.api._diagnostics_token = None
        self.assertTrue(self.api.get_history_edits()['unavailable'])

    def test_history_or_log_failure_never_breaks_saving(self):
        self.api._history = HistoryManager(self.base / 'history', lambda: (_ for _ in ()).throw(RuntimeError('no dpapi')))
        self.api._logs.close()
        source = self.folder / 'a.pdf'
        make_pdf(source, [{'text': [(72, 72, 'x')]}])
        opened = self.api.pdf_editor_open(str(source))
        result = self.api.pdf_editor_save(opened['session'], {'pages': [{'key': '0'}], 'items': []}, str(self.folder / 'b.pdf'))
        self.assertEqual(result['status'], 'success')


class OutboxFamilyTests(unittest.TestCase):
    def test_rejected_pdf_records_never_hold_back_search_records(self):
        with tempfile.TemporaryDirectory() as directory:
            sent = []

            def sender(_token, events):
                if any(e['kind'].startswith('pdf_') for e in events):
                    error = RuntimeError('older backend')
                    error.code = 400
                    raise error
                sent.extend(events)
                return [e['eventId'] for e in events]
            outbox = AdminLogOutbox(lambda: token(A), directory=directory, start_worker=False, sender=sender)
            edit = outbox.begin(A, 'pdf_edit', config={'editTypes': ['addText']})
            outbox.finish(A, edit, 'success', 5, {'metrics': {'filesProcessed': 1}})
            search = outbox.begin(A, config={'mode': 'standard', 'scope': 'content'})
            outbox.finish(A, search, 'success', 5)
            outbox.flush_once()
            self.assertEqual([e['kind'] for e in sent], ['search'])
            self.assertEqual(outbox.status()['pending'], 1)
            self.assertEqual(outbox.status()['issue'], 'UPLOAD_REJECTED')
            outbox.close()


if __name__ == '__main__':
    unittest.main()
