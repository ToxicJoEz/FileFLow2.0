"""Semantic client behaviour around the worker: streaming, model keys, settings, background prepare."""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import semantic_client as client

COMPONENT = Path(__file__).resolve().parents[2] / 'fileflow-semantic'


def component(root, files=None):
    path = Path(root) / 'component'; path.mkdir()
    (path / 'manifest.json').write_text(json.dumps({'modelFiles': files or {'model.safetensors': 'a' * 64, 'onnx/model_qint8.onnx': 'b' * 64}}))
    return path


def fake_worker(calls=None, vector=(1., 0.)):
    def fake_request(payload, cancel, *_, **__):
        if calls is not None: calls.append(payload)
        if payload['op'] == 'ping': return {'ok': True}
        if payload['op'] == 'query': return {'vectors': [list(vector)], 'reference': [0., 0.]}
        return {'texts': [b['text'] for b in payload['blocks']], 'locations': [b['location'] for b in payload['blocks']],
                'vectors': [[1., 0.] for _ in payload['blocks']]}
    return fake_request


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.component = component(self.root)
        self.env = patch.dict(os.environ, {'LOCALAPPDATA': str(self.root), 'FILEFLOW_SEMANTIC_PATH': str(self.component)})
        self.env.start()
        client._worker.clear()

    def tearDown(self):
        client._worker.clear(); self.env.stop(); self.temp.cleanup()

    def docs(self, count):
        folder = self.root / 'docs'; folder.mkdir(exist_ok=True)
        for i in range(count): (folder / f'{i:02}.txt').write_text(f'document number {i}')
        return folder

    def test_model_key_follows_the_running_workers_model(self):
        client._worker.update(model='onnx/model_qint8.onnx')
        self.assertEqual(client.model_id(), 'b' * 16)
        client._worker.update(model='model.safetensors')
        self.assertEqual(client.model_id(), 'a' * 16)
        client._worker.update(model='onnx/unknown.onnx')
        with self.assertRaises(RuntimeError): client.model_id()

    def test_onnx_and_torch_vectors_use_separate_caches(self):
        folder = self.docs(1)
        with patch.object(client, 'request', side_effect=fake_worker()):
            client._worker.update(model='model.safetensors')
            first = client.search([str(folder)], ['doc'], None, {}, lambda *a, **k: None, lambda: False, 'acct')
            client._worker.update(model='onnx/model_qint8.onnx')
            second = client.search([str(folder)], ['doc'], None, {}, lambda *a, **k: None, lambda: False, 'acct')
            third = client.search([str(folder)], ['doc'], None, {}, lambda *a, **k: None, lambda: False, 'acct')
        self.assertEqual([r['diagnostics']['metrics']['cacheMisses'] for r in (first, second, third)], [1, 1, 0])

    def test_partial_results_stream_while_files_are_prepared(self):
        folder = self.docs(6); snapshots = []; clock = [0.0]
        def progress(percent, snapshot=None):
            if snapshot is not None: snapshots.append(snapshot)
        def tick():
            clock[0] += 1.0; return clock[0]
        with patch.object(client, 'request', side_effect=fake_worker()), patch.object(client.time, 'monotonic', side_effect=tick):
            result = client.search([str(folder)], ['doc'], None, {'semantic_limit': 3}, progress, lambda: False, 'acct')
        self.assertTrue(snapshots, 'partial results should be sent before the search ends')
        for snapshot in snapshots:
            self.assertLessEqual(sum(len(f['matches']) for f in snapshot), 3)
            self.assertTrue(all('_format' not in f and f['matches'][0]['context'].startswith('document number') for f in snapshot))
        self.assertEqual(sum(len(f['matches']) for f in result['files']), 3)

    def test_oversized_file_is_still_searchable_from_memory(self):
        folder = self.docs(1)
        with patch.object(client, 'request', side_effect=fake_worker()), patch('engine.semantic_cache.MAX_BYTES', 1):
            from engine import semantic_cache
            with patch.object(semantic_cache, 'put', lambda *a, **k: None):
                result = client.search([str(folder)], ['doc'], None, {}, lambda *a, **k: None, lambda: False, 'acct')
        self.assertEqual(result['files'][0]['matches'][0]['context'], 'document number 0')
        self.assertEqual(result['diagnostics']['metrics']['filesFailed'], 0)

    def test_background_prepare_fills_the_cache_for_later_searches(self):
        folder = self.docs(3); calls = []; seen = []
        with patch.object(client, 'request', side_effect=fake_worker(calls)):
            counts = client.prepare([str(folder)], 'acct', lambda: False, lambda done, total: seen.append((done, total)))
            again = client.prepare([str(folder)], 'acct', lambda: False)
            result = client.search([str(folder)], ['doc'], None, {}, lambda *a, **k: None, lambda: False, 'acct')
        self.assertEqual({k: counts[k] for k in ('files', 'prepared', 'cached', 'failed', 'cancelled')}, {'files': 3, 'prepared': 3, 'cached': 0, 'failed': 0, 'cancelled': False})
        self.assertEqual((again['prepared'], again['cached']), (0, 3))
        self.assertEqual(seen[-1], (3, 3))
        self.assertEqual(result['diagnostics']['metrics']['cacheHits'], 3)
        self.assertEqual(calls[0], {'op': 'ping'})

    def test_background_prepare_stops_when_cancelled(self):
        folder = self.docs(5); state = {'n': 0}
        def cancel():
            state['n'] += 1; return state['n'] > 3
        with patch.object(client, 'request', side_effect=fake_worker()):
            counts = client.prepare([str(folder)], 'acct', cancel)
        self.assertTrue(counts['cancelled']); self.assertLess(counts['prepared'], 5)

    def test_read_ahead_reads_only_files_that_need_preparing(self):
        files = [Path(f'/x/{i}.txt') for i in range(5)]
        read = []
        def fake_read(path):
            read.append(path.name)
            if path.name == '3.txt': raise ValueError('broken file')
            return [{'location': None, 'text': path.name}]
        with patch.object(client, '_read_blocks', side_effect=fake_read):
            ahead = client._ReadAhead(files, lambda p: p.name != '2.txt', ahead=3)
            try:
                ahead.advance(0)
                self.assertEqual(ahead.blocks(files[1]), [{'location': None, 'text': '1.txt'}])
                ahead.advance(1)
                with self.assertRaises(ValueError): ahead.blocks(files[3])
                # A file that was not read ahead is read on demand.
                self.assertEqual(ahead.blocks(files[0]), [{'location': None, 'text': '0.txt'}])
            finally:
                ahead.close()
        self.assertNotIn('2.txt', read, 'cached files are not re-read')

    def test_search_results_match_with_and_without_read_ahead(self):
        folder = self.docs(6)
        with patch.object(client, 'request', side_effect=fake_worker()), patch.object(client, '_worker', {'model': 'model.safetensors'}), \
             patch('engine.semantic_relevance.MIN_SIMILARITY', -1.0), patch('engine.semantic_relevance.MIN_QUERY_MARGIN', -2.0):
            first = client.search([str(folder)], ['document'], None, {}, lambda *a, **k: None, lambda: False, 'acct')
            again = client.search([str(folder)], ['document'], None, {}, lambda *a, **k: None, lambda: False, 'acct')
        self.assertEqual(first['diagnostics']['metrics']['cacheMisses'], 6)
        self.assertEqual(again['diagnostics']['metrics']['cacheHits'], 6)
        self.assertEqual(sorted(f['file'] for f in first['files']), sorted(f['file'] for f in again['files']))

    def test_configure_restarts_worker_only_on_change(self):
        with patch.object(client, 'stop') as stop:
            client._config['device'] = 'cpu'
            client.configure('cpu'); stop.assert_not_called()
            client.configure('gpu'); stop.assert_called_once()
            client.configure('anything-else'); self.assertEqual(client._config['device'], 'auto')
        client._config['device'] = 'cpu'

    def test_status_accepts_onnx_only_component(self):
        runtime = self.component / 'runtime'; runtime.mkdir(); (runtime / 'python.exe').write_text('')
        (self.component / 'worker.py').write_text('')
        model = self.component / 'model'; (model / 'onnx').mkdir(parents=True)
        self.assertFalse(client.status()['installed'])
        (model / 'onnx' / 'model.onnx').write_text(''); (model / 'tokenizer.json').write_text('{}')
        self.assertTrue(client.status()['installed'])


class ReadResponseTests(unittest.TestCase):
    def test_gentle_cancel_waits_for_the_in_flight_reply(self):
        import queue
        responses = queue.Queue(); responses.put({'vectors': []})
        class Alive:
            def poll(self): return None
        with patch.object(client, '_responses', responses), patch.object(client, '_process', Alive()), patch.object(client, 'stop') as stop:
            with self.assertRaises(client.Cancelled):
                client.read_response(lambda: True, kill_on_cancel=False)
            stop.assert_not_called()
            with self.assertRaises(client.Cancelled):
                client.read_response(lambda: True, kill_on_cancel=True)
            stop.assert_called_once()


@unittest.skipUnless(importlib.util.find_spec('onnxruntime') and importlib.util.find_spec('tokenizers') and importlib.util.find_spec('onnx') and COMPONENT.is_dir(),
                     'needs onnxruntime, onnx and tokenizers in this Python')
class RealWorkerTests(unittest.TestCase):
    """Runs the real worker.py with a tiny ONNX model through the real client."""

    def test_end_to_end_search_with_onnx_worker(self):
        sys.path.insert(0, str(COMPONENT / 'tests'))
        from fixtures import build_model_dir
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); comp = root / 'component'; comp.mkdir()
            for name in ('worker.py', 'embedder.py', 'passage_utils.py'): shutil.copy(COMPONENT / name, comp / name)
            build_model_dir(comp / 'model')
            import hashlib
            digest = hashlib.sha256((comp / 'model/onnx/model.onnx').read_bytes()).hexdigest()
            (comp / 'manifest.json').write_text(json.dumps({'modelFiles': {'onnx/model.onnx': digest}}))
            (comp / 'runtime').mkdir()
            try: os.symlink(sys.executable, comp / 'runtime' / 'python.exe')
            except OSError: self.skipTest('cannot link the Python runtime here')
            docs = root / 'docs'; docs.mkdir()
            (docs / 'a.txt').write_text('tax fraud\n\nalpha beta')
            (docs / 'b.csv').write_text('game,replay\nalpha,beta\n')
            with patch.dict(os.environ, {'LOCALAPPDATA': temp, 'FILEFLOW_SEMANTIC_PATH': str(comp), 'FILEFLOW_SEMANTIC_THREADS': '1'}):
                try:
                    with patch('engine.semantic_relevance.MIN_SIMILARITY', -1.0), patch('engine.semantic_relevance.MIN_QUERY_MARGIN', -2.0), patch('engine.semantic_relevance.MIN_SHORT_QUERY_MARGIN', -2.0):
                        result = client.search([str(docs)], ['tax fraud'], None, {}, lambda *a, **k: None, lambda: False, 'acct')
                    info = client.worker_info()
                    prepared = client.prepare([str(docs)], 'acct', lambda: False)
                finally:
                    client.stop()
            self.assertEqual((info['backend'], info['device'], info['model']), ('onnx', 'cpu', 'onnx/model.onnx'))
            self.assertEqual(result['diagnostics']['metrics']['filesFailed'], 0)
            self.assertEqual(result['diagnostics']['metrics']['cacheMisses'], 2)
            # The toy model's vectors are random, so check content and locations rather than ranking.
            contexts = {Path(f['file']).name: [m['context'] for m in f['matches']] for f in result['files']}
            self.assertEqual(set(contexts), {'a.txt', 'b.csv'})
            self.assertIn('tax fraud', contexts['a.txt'][0])
            # The toy word-level tokenizer drops words outside its vocabulary when decoding.
            self.assertIn('game replay alpha beta', contexts['b.csv'][0])
            self.assertEqual(prepared['cached'], 2)


if __name__ == '__main__':
    unittest.main()
