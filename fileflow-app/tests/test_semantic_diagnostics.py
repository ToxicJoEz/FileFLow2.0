"""Semantic searches send the same kind of technical record as other searches."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import semantic_client as client
from engine.admin_logs import AdminLogOutbox
from engine.log_contract import configuration, safe_error, semantic_runtime

PRIVATE = ('quarterly secret plan', 'private-folder', 'confidential.txt', 'hidden passage text')


class SemanticDiagnosticsTests(unittest.TestCase):
    def run_search(self, directory, cancel=lambda: False):
        root = Path(directory)
        component = root / 'component'; component.mkdir(exist_ok=True)
        (component / 'manifest.json').write_text(json.dumps({'modelFiles': {'onnx/model.onnx': 'c' * 64}}))
        folder = root / 'private-folder'
        if not folder.exists():
            folder.mkdir()
            (folder / 'confidential.txt').write_text('hidden passage text\nsecond line')
            (folder / 'notes.md').write_text('more hidden passage text')

        def fake_request(payload, cancel, *_):
            if payload['op'] == 'query':
                return {'vectors': [[1., 0.]], 'reference': [0., 0.]}
            return {'texts': [b['text'] for b in payload['blocks']], 'locations': [b['location'] for b in payload['blocks']],
                    'vectors': [[1., 0.] for _ in payload['blocks']]}
        worker = {'backend': 'onnx', 'device': 'cpu', 'model': 'onnx/model_qint8.onnx', 'fallback': None}
        with patch.dict(os.environ, {'LOCALAPPDATA': directory, 'FILEFLOW_SEMANTIC_PATH': str(component)}), \
                patch.object(client, 'request', side_effect=fake_request), patch.dict(client._worker, worker, clear=True), \
                patch.object(client, 'model_id', return_value='c' * 16):
            return client.search([str(folder)], ['quarterly secret plan'], None, {'semantic_limit': 5}, lambda *a, **k: None, cancel, 'diag')

    def test_semantic_metrics_and_runtime_are_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            first = self.run_search(directory)['diagnostics']
            second = self.run_search(directory)['diagnostics']
        metrics = first['metrics']
        self.assertEqual(metrics['filesDiscovered'], 2)
        self.assertEqual(metrics['filesProcessed'], 2)
        self.assertEqual(metrics['cacheMisses'], 2)
        self.assertGreaterEqual(metrics['passagesPrepared'], 2)
        self.assertEqual(metrics['passagesScored'], metrics['passagesPrepared'])
        for key in ('engineMs', 'discoveryMs', 'modelLoadMs', 'prepareMs', 'scoringMs', 'processingMs', 'firstResultMs'):
            self.assertIsInstance(metrics[key], (int, float), key)
        self.assertIn('warmStart', metrics)
        self.assertEqual(second['metrics']['cacheHits'], 2)
        self.assertEqual(second['metrics']['passagesPrepared'], 0)
        self.assertEqual(first['config'], {'semanticBackend': 'onnx-int8', 'semanticDevice': 'cpu', 'semanticFallback': False})
        self.assertEqual(sorted(f['format'] for f in first['formats']), ['md', 'txt'])
        self.assertTrue(all('processingMs' in f for f in first['formats']))
        self.assertTrue(all(word not in json.dumps(first) for word in PRIVATE))

    def test_cancelled_semantic_search_still_reports_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_search(directory, cancel=lambda: True)
        self.assertTrue(result['cancelled'])
        self.assertIn('engineMs', result['diagnostics']['metrics'])

    def test_semantic_configuration_and_failures_use_closed_values(self):
        config = configuration({'search_type': 'semantic', 'semantic_limit': 40}, ['.pdf', '.doc', '.secret'], ['quarterly secret plan'])
        self.assertEqual(config['mode'], 'semantic')
        self.assertEqual(config['resultLimit'], 40)
        self.assertEqual(config['formats'], ['doc', 'pdf'])
        self.assertNotIn('resultLimit', configuration({'search_type': 'standard'}, [], ['x']))
        self.assertEqual(semantic_runtime({'backend': 'something-new', 'device': 'npu'}),
                         {'semanticBackend': 'other', 'semanticDevice': 'cpu', 'semanticFallback': False})
        cases = {'Semantic search is not installed. The optional component must be prepared first.': 'SEMANTIC_NOT_INSTALLED',
                 'Semantic component timed out.': 'SEMANTIC_TIMEOUT',
                 'Semantic component stopped unexpectedly.': 'SEMANTIC_WORKER_FAILED',
                 'Enter a description to search for.': 'INVALID_INPUT'}
        for message, code in cases.items():
            self.assertEqual(safe_error(RuntimeError(message), 'search')['code'], code)

    def test_outbox_event_merges_engine_runtime_and_matches_backend_fixture(self):
        with tempfile.TemporaryDirectory() as directory:
            diagnostics = self.run_search(directory)['diagnostics']
            outbox = AdminLogOutbox(lambda: None, directory=Path(directory) / 'outbox', start_worker=False)
            config = configuration({'search_type': 'semantic', 'semantic_limit': 5}, [], ['quarterly secret plan'])
            event = outbox.begin('a' * 24, config=config)
            event = outbox.finish('a' * 24, event, 'success', 12.5, diagnostics)
            outbox.close()
        self.assertEqual(event['config']['semanticBackend'], 'onnx-int8')
        self.assertEqual(event['config']['mode'], 'semantic')
        self.assertTrue(all(word not in json.dumps(event) for word in PRIVATE))
        # The backend test suite validates this exact payload against its schema.
        fixture = Path(__file__).resolve().parents[2] / 'fileflow-backend' / 'tests' / 'fixtures' / 'python-semantic-event.json'
        if fixture.parent.is_dir() and os.environ.get('FILEFLOW_WRITE_FIXTURES'):
            fixture.write_text(json.dumps({'events': [event]}, indent=2))


if __name__ == '__main__':
    unittest.main()
