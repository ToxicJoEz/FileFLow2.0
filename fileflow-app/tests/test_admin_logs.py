import base64
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import contextmanager

from engine.admin_logs import AdminLogOutbox
from engine.log_contract import configuration, safe_error
from engine.api import AppAPI
import engine.search as search
from engine.search import worker
import concurrent.futures
import threading


def token(actor='1'*24):
    payload=base64.urlsafe_b64encode(json.dumps({'id':actor}).encode()).decode().rstrip('=')
    return 'test.'+payload+'.not-a-real-signature'


@contextmanager
def database(path):
    connection=sqlite3.connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


class AdminLogsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.directory=Path(self.temp.name)
        self.current_token=token()
        self.sent=[]
        def sender(auth,events):
            self.sent.extend(events)
            return [event['eventId'] for event in events]
        self.store=AdminLogOutbox(lambda:self.current_token,self.directory,start_worker=False,sender=sender)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def rows(self):
        with database(self.store.path) as connection:
            return connection.execute('SELECT owner,payload,ready FROM outbox').fetchall()

    def event(self):
        event=self.store.begin('1'*24,config=configuration({},None))
        return self.store.finish('1'*24,event,'success',12)

    def test_success_is_durable_before_network_and_ack_removes_it(self):
        event=self.event()
        self.assertEqual(len(self.rows()),1)
        self.assertEqual(self.sent,[])
        self.store.flush_once()
        self.assertEqual(self.rows(),[])
        self.assertEqual(self.sent[0]['eventId'],event['eventId'])

    def test_failed_upload_survives_reopen_and_retries(self):
        self.event()
        self.store.sender=lambda *_: (_ for _ in ()).throw(TimeoutError('private-secret-token'))
        self.store.flush_once()
        self.assertEqual(len(self.rows()),1)
        self.assertEqual(self.store.last_error,'UPLOAD_UNAVAILABLE')
        with database(self.store.path) as connection:
            connection.execute('UPDATE outbox SET next_attempt=0')
        other=AdminLogOutbox(lambda:self.current_token,self.directory,start_worker=False,sender=lambda _,events:[event['eventId'] for event in events])
        other.flush_once()
        self.assertEqual(self.rows(),[])
        other.close()

    def test_account_switch_cannot_upload_previous_accounts_events(self):
        self.event()
        self.current_token=token('2'*24)
        self.store.flush_once()
        self.assertEqual(self.sent,[])
        self.assertEqual(len(self.rows()),1)

    def test_missing_ack_does_not_drop_event(self):
        self.event()
        self.store.sender=lambda *_:[]
        self.store.flush_once()
        self.assertEqual(len(self.rows()),1)
        self.assertEqual(self.store.last_error,'UPLOAD_NOT_ACKNOWLEDGED')

    def test_crashed_operation_recovered_as_interrupted(self):
        self.store.begin('1'*24,config=configuration({},None))
        with database(self.store.path) as connection:
            connection.execute('UPDATE outbox SET pid=2147483647')
        recovered=AdminLogOutbox(lambda:self.current_token,self.directory,start_worker=False)
        row=self.rows()[0]
        self.assertEqual(row[2],1)
        self.assertEqual(json.loads(row[1])['status'],'interrupted')
        self.assertEqual(json.loads(row[1])['errors'][0]['code'],'INTERRUPTED')
        recovered.close()

    def test_live_operations_are_not_interrupted_by_another_instance(self):
        from engine.admin_logs import process_alive
        self.assertTrue(process_alive(os.getpid()))
        self.store.begin('1'*24,config=configuration({},None))
        other=AdminLogOutbox(lambda:self.current_token,self.directory,start_worker=False)
        self.assertEqual(self.rows()[0][2],0)
        other.close()

    def test_fatal_search_failure_is_queued_without_private_details(self):
        api=AppAPI();api._diagnostics_token=self.current_token;api._logs=self.store
        with patch.object(api,'_run_search',side_effect=RuntimeError('PRIVATE_PATH SECRET_CONTENT')):
            response=api.run_search(['PRIVATE_PATH'],['SECRET_QUERY'])
        self.assertIn('error',response)
        payload=json.loads(self.rows()[0][1])
        self.assertEqual(payload['status'],'failed')
        self.assertEqual(payload['errors'][0]['code'],'SEARCH_FAILURE')
        self.assertNotIn('PRIVATE',json.dumps(payload))
        self.assertNotIn('SECRET',json.dumps(payload))

    def test_slow_http_upload_never_holds_search_persistence_lock(self):
        self.event()
        entered=threading.Event();release=threading.Event()
        def slow_sender(_,events):
            entered.set();release.wait(5)
            return [event['eventId'] for event in events]
        self.store.sender=slow_sender
        thread=threading.Thread(target=self.store.flush_once)
        thread.start()
        try:
            self.assertTrue(entered.wait(2))
            started=time.perf_counter()
            self.event()
            self.assertLess(time.perf_counter()-started,.25)
            self.assertEqual(len(self.rows()),2)
        finally:
            release.set();thread.join(3)

    def test_cancelled_outcome_and_wrapped_error_classification(self):
        api=AppAPI();api._diagnostics_token=self.current_token;api._logs=self.store
        with patch.object(api,'_run_search',return_value={'cancelled':True,'files':[]}):
            api.run_search([],['PRIVATE_QUERY'])
        self.assertEqual(json.loads(self.rows()[0][1])['status'],'cancelled')
        try:
            try:
                raise PermissionError('PRIVATE_PATH')
            except PermissionError as exc:
                raise ValueError('wrapper PRIVATE_PATH') from exc
        except ValueError as exc:
            issue=safe_error(exc,'extraction','pdf')
            self.assertEqual(issue['code'],'PERMISSION_DENIED')
            self.assertEqual(issue['exception'],'PermissionError')

    def test_outbox_initialization_failure_does_not_break_the_search(self):
        api=AppAPI();api._diagnostics_token=self.current_token
        with patch.object(api,'_log_store',side_effect=OSError('PRIVATE_STORAGE_PATH')), patch.object(api,'_run_search',return_value={'files':[]}):
            result=api.run_search([],['PRIVATE_QUERY'])
        self.assertEqual(result['files'],[])
        self.assertIn('diagnostics_warning',result)
        self.assertNotIn('PRIVATE',result['diagnostics_warning'])

    def test_disk_failure_retains_memory_and_flushes_after_recovery(self):
        with patch.object(self.store,'_connect',side_effect=sqlite3.OperationalError('private path')):
            self.event()
            self.assertEqual(self.store.last_error,'LOCAL_STORAGE_UNAVAILABLE')
            self.assertEqual(len(self.store._memory),1)
        self.store._flush_memory()
        self.assertEqual(len(self.rows()),1)
        self.assertFalse(self.store._memory)

    def test_keyword_counts_do_not_include_text_or_paths(self):
        config=configuration({'exclude_keywords':['SECRET_EXCLUDE', '', '  ']}, ['.pdf'], ['SECRET_QUERY', 'phrase two', '  '])
        self.assertEqual(config['keywordCount'],2)
        self.assertEqual(config['excludedKeywordCount'],1)
        self.assertNotIn('SECRET',json.dumps(config))
        self.assertEqual(configuration({},[], 'single phrase')['keywordCount'],1)
        self.assertEqual(configuration({},[], None)['keywordCount'],0)

    def test_private_values_never_reach_closed_diagnostics(self):
        options={'keywords':['SECRET_QUERY'],'exclude_keywords':['SECRET_EXCLUDE'],'target_paths':['C:/SECRET_FOLDER/SECRET_FILE.pdf'],
                 'search_type':'fuzzy','search_scope':'name','case_sensitive':True,'unknown':'SECRET_METADATA'}
        config=configuration(options,['.pdf','.SECRET_EXTENSION'])
        error=safe_error(PermissionError('C:/SECRET_FOLDER/SECRET_FILE.pdf SECRET_SNIPPET'),'extraction','pdf')
        event=self.store.begin('1'*24,config=config)
        self.store.finish('1'*24,event,'failed',10,errors=[error])
        raw=self.rows()[0][1]
        self.assertNotIn('SECRET',raw)
        self.assertNotIn('C:/',raw)
        self.assertNotIn('test.',raw)
        self.assertEqual(error['code'],'PERMISSION_DENIED')

    def test_bridge_modes_zero_matches_errors_and_operations(self):
        api=AppAPI()
        api._diagnostics_token=self.current_token
        api._logs=self.store
        original=search._global_executor
        original_workers=search._max_workers
        search._max_workers=2
        search._global_executor=concurrent.futures.ProcessPoolExecutor(max_workers=2,initializer=worker.initialize_worker,initargs=(search._cancel_event,))
        try:
            file=self.directory/'SECRET_FILENAME.txt'
            file.write_text('SECRET_QUERY document search',encoding='utf-8')
            for options,keywords in [({},['SECRET_QUERY']), ({},['NOT_FOUND']), ({'search_type':'fuzzy'},['documant']), ({'search_scope':'name'},['SECRET_FILENAME'])]:
                response=api.run_search([str(file)],keywords,options=options)
                self.assertIn('diagnostic_event_id',response)
                self.assertEqual(response['diagnostics']['metrics']['filesProcessed'],1)
                stored=json.loads(self.rows()[-1][1])
                self.assertEqual(stored['config']['keywordCount'],1)
                self.assertEqual(stored['config']['excludedKeywordCount'],0)
            missing=self.directory/'MISSING_PRIVATE.txt'
            response=api.run_search([str(file),str(missing)],['SECRET_QUERY'])
            self.assertEqual(response['diagnostics']['metrics']['filesFailed'],1)
            self.assertEqual(response['diagnostics']['metrics']['filesProcessed'],2)
            event=json.loads(self.rows()[-1][1])
            self.assertEqual(event['status'],'partial_failure')
            self.assertEqual(event['errors'][0]['code'],'FILE_MISSING')
            api.get_document_preview(str(missing))
            preview=json.loads(self.rows()[-1][1])
            self.assertEqual(preview['kind'],'preview')
            self.assertEqual(preview['searchId'],response['diagnostic_event_id'])
            self.assertEqual(preview['status'],'failed')
            api.generate_excel('',[])
            self.assertEqual(json.loads(self.rows()[-1][1])['kind'],'export')
            for _,raw,_ in self.rows():
                self.assertNotIn('SECRET',raw)
                self.assertNotIn('MISSING_PRIVATE',raw)
                self.assertNotIn(str(self.directory),raw)
        finally:
            search._global_executor.shutdown(wait=True,cancel_futures=True)
            search._global_executor=original
            search._max_workers=original_workers

    def test_engine_counts_skipped_and_unsupported_without_extra_walk(self):
        file=self.directory/'sample.txt';file.write_text('alpha')
        (self.directory/'not-supported.bin').write_bytes(b'private')
        original=search._global_executor
        search._global_executor=concurrent.futures.ProcessPoolExecutor(max_workers=2,initializer=worker.initialize_worker,initargs=(search._cancel_event,))
        try:
            result=search.search_keywords_in_files([str(file),str(self.directory/'not-supported.bin')],['alpha'],options={'size_filter':'huge'})
            counts=result['diagnostics']['metrics']
            self.assertEqual(counts['filesDiscovered'],2)
            self.assertEqual(counts['filesEligible'],1)
            self.assertEqual(counts['filesSkipped'],2)
            self.assertEqual(counts['filesProcessed'],0)
            self.assertEqual(counts['filesFailed'],0)
        finally:
            search._global_executor.shutdown()
            search._global_executor=original
