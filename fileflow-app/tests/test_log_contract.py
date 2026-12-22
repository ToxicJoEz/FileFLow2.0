"""The desktop's diagnostic payload must stay inside what the backend accepts.

One unknown key makes the server reject the whole batch of ten, and the outbox
would retry it forever, so these checks guard the contract from both sides.
"""
import re
import tempfile
import unittest
from pathlib import Path

from engine.admin_logs import AdminLogOutbox
from engine.log_contract import CODES, EDIT_TYPES, FORMATS, KINDS, METRIC_KEYS, RULE_TYPES, STAGES, STEP_TYPES
from engine.search import search_keywords_in_files

BACKEND = Path(__file__).resolve().parents[2] / 'fileflow-backend' / 'src' / 'validations' / 'adminLog.validation.js'


class LogContractTests(unittest.TestCase):
    def test_standard_search_with_skipped_junk_folder_only_sends_known_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'node_modules').mkdir()
            (root / 'node_modules' / 'ignored.txt').write_text('needle')
            (root / '.git').mkdir()
            (root / 'note.txt').write_text('a needle in text')
            result = search_keywords_in_files([str(root)], ['needle'], options={'skip_junk': True})
        metrics = result['diagnostics']['metrics']
        self.assertEqual(metrics.get('foldersSkipped'), 2)
        self.assertLessEqual(set(metrics), METRIC_KEYS, set(metrics) - METRIC_KEYS)

    def test_outbox_drops_metrics_the_server_does_not_know(self):
        with tempfile.TemporaryDirectory() as directory:
            outbox = AdminLogOutbox(lambda: None, directory=directory, start_worker=False)
            event = outbox.begin('a' * 24, config={'mode': 'standard', 'scope': 'content'})
            event = outbox.finish('a' * 24, event, 'success', 5, {'metrics': {'filesProcessed': 2, 'someNewCounter': 7}})
            outbox.close()
        self.assertEqual(event['metrics'], {'filesProcessed': 2, 'durationMs': 5})

    @unittest.skipUnless(BACKEND.is_file(), 'backend source is not next to the app')
    def test_lists_match_backend_validation(self):
        source = BACKEND.read_text(encoding='utf-8')
        block = source[source.index('const metrics = z.strictObject({'):source.index('});', source.index('const metrics'))]
        block = re.sub(r'//[^\n]*', '', block)
        backend_metrics = set(re.findall(r'(\w+)\s*:', block)) - {'z'}
        self.assertEqual(backend_metrics, set(METRIC_KEYS))
        backend_formats = set(re.search(r"export const formats = '([^']+)'", source).group(1).split())
        self.assertEqual(backend_formats, set(FORMATS))
        backend_codes = set(re.search(r"export const codes = '([^']+)'", source).group(1).split())
        self.assertEqual(backend_codes, set(CODES))
        lists = {'stages': STAGES, 'editTypes': EDIT_TYPES, 'ruleTypes': RULE_TYPES, 'stepTypes': STEP_TYPES}
        for name, values in lists.items():
            found = set(re.search(r"export const %s = '([^']+)'" % name, source).group(1).split())
            self.assertEqual(found, set(values), name)
        backend_kinds = set(re.findall(r"'(\w+)'", re.search(r"export const kinds = \[([^\]]+)\]", source).group(1)))
        self.assertEqual(backend_kinds, set(KINDS))


if __name__ == '__main__':
    unittest.main()
