import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from engine import semantic_client as client
from engine.log_contract import configuration
from engine.semantic_passages import MAX_CHARS

class SemanticTests(unittest.TestCase):
    def test_optional_component_absence_and_safe_log_mode(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ,{'FILEFLOW_SEMANTIC_PATH':directory}):
            self.assertFalse(client.status()['installed'])
        config=configuration({'search_type':'semantic'},['.pdf'],['private description'])
        self.assertEqual(config['mode'],'semantic')
        self.assertNotIn('private',json.dumps(config))

    def test_cache_change_scope_and_account_isolation(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);component=root/'component';component.mkdir()
            (component/'manifest.json').write_text(json.dumps({'modelFiles':{'model.safetensors':'a'*64}}))
            document=root/'document.txt';document.write_text('original content')
            def fake_request(payload,cancel,*_):
                if cancel():raise client.Cancelled()
                if payload['op']=='query':return {'vectors':[[1.,0.]],'reference':[0.,0.]}
                return {'texts':[b['text'] for b in payload['blocks']], 'locations':[b['location'] for b in payload['blocks']], 'vectors':[[1.,0.] for b in payload['blocks']]}
            with patch.dict(os.environ,{'LOCALAPPDATA':directory,'FILEFLOW_SEMANTIC_PATH':str(component)}),patch.object(client,'request',side_effect=fake_request):
                def search(owner='a',paths=None,cancel=lambda:False):
                    return client.search(paths or [str(document)],['description'],None,{},lambda *args,**kwargs:None,cancel,owner)
                first=search();self.assertEqual(first['diagnostics']['metrics']['cacheMisses'],1)
                second=search();self.assertEqual(second['diagnostics']['metrics']['cacheHits'],1)
                self.assertEqual(first['files'][0]['matches'][0]['location'],'Line 1')
                document.write_text('changed document text')
                self.assertEqual(search()['diagnostics']['metrics']['cacheMisses'],1)
                self.assertEqual(search('another-account')['diagnostics']['metrics']['cacheMisses'],1)
                self.assertTrue(search(cancel=lambda:True)['cancelled'])
                document.unlink()
                result=search();self.assertEqual(result['diagnostics']['metrics']['filesFailed'],1)
                self.assertFalse(any(file.get('matches') for file in result['files']))

    def test_preparation_batches_blocks_and_preserves_locations(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);component=root/'component';component.mkdir()
            (component/'manifest.json').write_text(json.dumps({'modelFiles':{'model.safetensors':'b'*64}}))
            document=root/'document.txt';document.write_text('fixture')
            calls=[];observed=[]
            # Distinct pages are not merged, so batching across worker requests is visible.
            blocks=[(i+1,f'Document passage {i}') for i in range(18)]
            def fake_request(payload,cancel,*_):
                if payload['op']=='query':return {'vectors':[[1.,0.]],'reference':[0.,0.]}
                calls.append(payload['blocks'])
                return {'texts':[b['text'] for b in payload['blocks']], 'locations':[b['location'] for b in payload['blocks']], 'vectors':[[1.,0.] for b in payload['blocks']]}
            with patch.dict(os.environ,{'LOCALAPPDATA':directory,'FILEFLOW_SEMANTIC_PATH':str(component)}),patch.object(client,'request',side_effect=fake_request),patch('engine.search.extractors.extract_text_from_file',return_value=iter(blocks)),patch.object(client,'REQUEST_BLOCKS',8):
                result=client.search([str(document)],['description'],None,{},lambda *args,**kwargs:observed.append(client.progress_status()),lambda:False,'batch-test')
            self.assertEqual([len(batch) for batch in calls],[8,8,2])
            self.assertGreaterEqual(client.REQUEST_BLOCKS,32,'the worker needs large requests to sort and batch passages')
            self.assertEqual({m['location'] for m in result['files'][0]['matches']},{loc for loc,_ in blocks})
            self.assertEqual(observed[0]['filesDone'],1)
            self.assertEqual(observed[0]['passages'],18)
            self.assertEqual(client.progress_status()['stage'],'idle')

    def test_line_files_are_grouped_before_embedding(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);component=root/'component';component.mkdir()
            (component/'manifest.json').write_text(json.dumps({'modelFiles':{'model.safetensors':'c'*64}}))
            document=root/'notes.txt';document.write_text('\n'.join(f'Short note number {i}.' for i in range(1,41)))
            calls=[]
            def fake_request(payload,cancel,*_):
                if payload['op']=='query':return {'vectors':[[1.,0.]],'reference':[0.,0.]}
                calls.extend(payload['blocks'])
                return {'texts':[b['text'] for b in payload['blocks']], 'locations':[b['location'] for b in payload['blocks']], 'vectors':[[1.,0.] for b in payload['blocks']]}
            with patch.dict(os.environ,{'LOCALAPPDATA':directory,'FILEFLOW_SEMANTIC_PATH':str(component)}),patch.object(client,'request',side_effect=fake_request):
                result=client.search([str(document)],['notes'],None,{},lambda *args,**kwargs:None,lambda:False,'group-test')
                cached=client.search([str(document)],['notes'],None,{},lambda *args,**kwargs:None,lambda:False,'group-test')
            # Later requests with numbered sentences pick the sentence to highlight.
            grouped=[b for b in calls if isinstance(b['location'],str)]
            self.assertLess(len(grouped),8)
            self.assertTrue(all(b['location'].startswith('Lines ') and len(b['text'])<=MAX_CHARS for b in grouped))
            self.assertEqual(grouped[0]['location'],result['files'][0]['matches'][0]['location'])
            self.assertIn('Short note number 2.',result['files'][0]['matches'][0]['context'])
            self.assertEqual(cached['diagnostics']['metrics']['cacheHits'],1)
            self.assertEqual(cached['files'][0]['matches'][0]['context'],result['files'][0]['matches'][0]['context'])
